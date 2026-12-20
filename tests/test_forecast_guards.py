"""复盘确认只接受当前归属、原始预览和可见的历史回执。"""
import json
import sqlite3
import unittest
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

import test_finance_tools as finance
import test_forecast_review as review
import test_mode_isolation as modes
from stock_predict_mailer.agent_service.contracts import ServiceError, instant, utcnow
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive, seal
from stock_predict_mailer.agent_service.input_evidence import canonical
from stock_predict_mailer.control import finance_tools, forecast_preview
from test_forecast_tasks import inputs
from test_observation_preview import actual


class ForecastGuardTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    seed = review.ForecastReviewTests.seed
    link = review.ForecastReviewTests.link

    def post(self, tid, operation, data):
        return self.client.post(f"/api/tasks/{tid}/forecast/{operation}", headers=modes.STANDARD, json=data)

    def prepare(self, tid, record, value=112):
        payload = {"observation": actual(record, value=value)}
        ready = self.post(tid, "preview", payload).raise_for_status().json()
        self.assertEqual(ready["state"], "ready")
        return {"preview": {**payload, "as_of": ready["as_of"]},
                **{field: ready[field] for field in ("forecast_record_id", "observation_id", "preview_id")}}

    def detail(self, tid):
        return self.client.get(f"/api/tasks/{tid}/forecast", headers=modes.STANDARD)

    def test_bad_task_never_contributes_to_review_or_authorizes_a_save(self):
        owner = self.owner()
        record = self.seed(owner, "123")
        payload = self.prepare("123", record)
        with self.f.store.db() as con:
            raw = con.execute("SELECT body FROM tasks WHERE id='123'").fetchone()[0]
        # The first request warms the review cache. The report, event and
        # archive remain intact while the task changes underneath the preview.
        def page(kind):
            return self.client.get("/api/forecasts?review=" + kind, headers=modes.STANDARD).raise_for_status().json()

        self.assertEqual(len(page("1")["items"]), 1)
        for path, value in (("$.id", "someone-else"), ("$.id", 123), ("$.status.state", None),
                            ("$.metadata.request", 123), ("$.metadata.workflow", False), ("$.contextId", 123)):
            with self.subTest(path=path, value=value):
                with self.f.store.db() as con:
                    con.execute("UPDATE tasks SET body=json_set(?,?,?) WHERE id='123'", (raw, path, value))
                self.assertEqual(page("1")["items"], [])
                self.assertEqual(sum(page("summary")["counts"].values()), 0)
                self.assertEqual(page("stats")["total"], 0)
                for response in (self.detail("123"), self.client.get("/api/tasks/123/forecast"),
                                 self.post("123", "preview", payload["preview"]), self.post("123", "evaluate", payload)):
                    self.assertIn(response.status_code, (400, 403, 404), response.text)
                    self.assertNotIn(record["forecast_id"], response.text)
        with self.f.store.db() as con:
            con.execute("UPDATE tasks SET body=? WHERE id='123'", (raw,))
        self.assertEqual(self.detail("123").raise_for_status().json()["evaluations"], [])
        self.assertEqual(len(page("1")["items"]), 1)

    def test_event_fallback_cannot_resurrect_a_mismatched_task(self):
        owner = self.owner()
        self.seed(owner, "failed", state="failed")
        self.assertEqual(len(review.ForecastReviewTests.read(self)["items"]), 1)
        with self.f.store.db() as con:
            con.execute("UPDATE tasks SET body=json_set(body,'$.id','foreign') WHERE id='failed'")
        self.assertEqual(review.ForecastReviewTests.read(self)["items"], [])

    def test_cutoff_input_and_task_pin_survive_valid_recalculation(self):
        owner = self.owner()
        record = self.seed(owner, "target")
        self.link(owner, "alias", record["forecast_id"])
        body = self.prepare("target", record)
        self.assertIsInstance(body.get("preview_id"), str)
        changed = {**body["preview"], "as_of": record["definition"]["target_at"]}
        # Same canonical observation, but a different input since preview.
        imported = {"format": "json", "content": json.dumps(body["preview"]["observation"]), "as_of": body["preview"]["as_of"]}
        for tid, invalid in (("target", {**body, "preview": changed}), ("target", {**body, "preview": imported}),
                             ("alias", body), ("target", {**body, "preview_id": None})):
            with self.subTest(tid=tid, changed=invalid["preview"].keys()):
                response = self.post(tid, "evaluate", invalid)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")
                self.assertEqual(self.detail("target").json()["evaluations"], [])

    def test_stale_parallel_preview_requires_review_but_retry_is_idempotent(self):
        record = self.seed(self.owner(), "race")
        first, second = [self.prepare("race", record, value) for value in (112, 113)]
        original = self.post("race", "evaluate", first).raise_for_status().json()["evaluation"]
        stale = self.post("race", "evaluate", second)
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(stale.json()["error"]["code"], "FORECAST_CONFLICT")
        self.assertEqual(self.detail("race").json()["evaluations"], [original])
        revised = self.post("race", "evaluate", self.prepare("race", record, 113)).raise_for_status().json()["evaluation"]
        self.assertNotEqual(original["evaluation_id"], revised["evaluation_id"])
        self.assertEqual(self.post("race", "evaluate", first).raise_for_status().json()["evaluation"], original)
        self.assertCountEqual(self.detail("race").json()["evaluations"], [original, revised])

    def test_reassigned_task_after_http_guard_is_not_opened(self):
        other, owner = self.owner(), self.owner()
        record = self.seed(owner, "private")
        body = self.prepare("private", record)
        handler = self.server.RequestHandlerClass
        original = handler.body

        def change(server):
            payload = original(server)
            with self.f.store.db() as con:
                con.execute("UPDATE memory_tasks SET owner=? WHERE task='private'", (other,))
            return payload

        for operation, payload in (("preview", body["preview"]), ("evaluate", body)):
            with self.f.store.db() as con:
                con.execute("UPDATE memory_tasks SET owner=? WHERE task='private'", (owner,))
            with self.subTest(operation=operation), patch.object(handler, "body", change), \
                    patch.object(ForecastArchive, "show", side_effect=AssertionError("不能打开已转移的私有归档")):
                self.assertEqual(self.post("private", operation, payload).status_code, 403)
        self.assertFalse((self.f.root / "forecasts/evaluations").exists())

    def test_mode_change_during_body_upload_invalidates_the_save(self):
        record = self.seed(self.owner(), "changed-mode")
        body = self.prepare("changed-mode", record)
        handler = self.server.RequestHandlerClass
        original = handler.body

        def change(server):
            payload = original(server)
            task = self.f.store.task("changed-mode")
            task["metadata"]["mode"] = "professional"
            self.f.store.task("changed-mode", task)
            return payload

        with patch.object(handler, "body", change):
            self.assertEqual(self.post("changed-mode", "evaluate", body).status_code, 403)
        self.assertFalse((self.f.root / "forecasts/evaluations").exists())

    def test_deleted_during_recalculation_does_not_publish(self):
        record = self.seed(self.owner(), "removed")
        body = self.prepare("removed", record)
        preview = forecast_preview.preview

        def remove(*args, **kwargs):
            checked = preview(*args, **kwargs)
            self.server.engine.memory.delete_task("removed")
            return checked

        with patch.object(forecast_preview, "preview", remove):
            response = self.post("removed", "evaluate", body)
        self.assertEqual(response.status_code, 404)
        self.assertFalse((self.f.root / "forecasts/evaluations").exists())

    def test_revision_arriving_after_recalculation_cannot_be_superseded(self):
        record = self.seed(self.owner(), "interleaved")
        body = self.prepare("interleaved", record)
        preview = forecast_preview.preview
        archive = ForecastArchive(self.f.root)
        other = []

        def save_elsewhere(*args, **kwargs):
            checked = preview(*args, **kwargs)
            other.append(archive.evaluate(record["forecast_id"], actual(record, value=114))["evaluation"])
            return checked

        with patch.object(forecast_preview, "preview", save_elsewhere):
            response = self.post("interleaved", "evaluate", body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")
        self.assertEqual(self.detail("interleaved").json()["evaluations"], other)

    def test_database_owner_binding_is_serialized_until_file_publish(self):
        record = self.seed(self.owner(), "locked")
        body = self.prepare("locked", record)
        publish = ForecastArchive._publish
        blocked = []

        def attempt_delete(archive, path, value):
            connection = sqlite3.connect(self.f.store.db_path, timeout=0)
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.rollback()
            except sqlite3.OperationalError as exc:
                blocked.append(exc.sqlite_errorcode)
            finally:
                connection.close()
            publish(archive, path, value)

        with patch.object(ForecastArchive, "_publish", attempt_delete):
            self.post("locked", "evaluate", body).raise_for_status()
        self.assertEqual(blocked, [sqlite3.SQLITE_BUSY])

    def test_lock_timeout_preserves_confirmation_for_safe_retry(self):
        record = self.seed(self.owner(), "contention")
        body = self.prepare("contention", record)
        db = self.server.store.db

        @contextmanager
        def short_test_timeout():
            with db() as con:
                con.execute("PRAGMA busy_timeout=5")
                yield con

        other = sqlite3.connect(self.f.store.db_path)
        try:
            other.execute("BEGIN IMMEDIATE")
            with patch.object(self.server.store, "db", short_test_timeout):
                result = self.post("contention", "evaluate", body)
            self.assertEqual(result.status_code, 400)
            self.assertEqual(result.json()["error"]["code"], "FORECAST_BUSY")
            self.assertTrue(result.json()["error"]["retryable"])
            self.assertFalse((self.f.root / "forecasts/evaluations").exists())
        finally:
            other.close()
        saved = self.post("contention", "evaluate", body).raise_for_status().json()
        self.assertEqual(self.detail("contention").json()["evaluations"], [saved["evaluation"]])

    def test_explicit_legacy_alias_does_not_inherit_abandoned_receipts(self):
        owner = self.owner()
        record = self.seed(owner, "original", value=112)
        self.link(owner, "reuse", record["forecast_id"])
        with self.f.store.db() as con:
            for tid, created in (("original", True), ("reuse", False)):
                event = {"kind": "forecast", "forecast_id": record["forecast_id"], "created": created}
                con.execute("UPDATE task_events SET body=? WHERE task_id=?", (json.dumps(event), tid))
        self.assertEqual(self.detail("reuse").json()["state"], "evaluated")
        self.server.engine.memory.delete_task("original")
        for path in ("/api/tasks/reuse/forecast", "/api/forecasts", "/api/forecasts?review=1"):
            with self.subTest(path=path):
                rejected = self.client.get(path, headers=modes.STANDARD)
                self.assertEqual(rejected.status_code, 403)
                self.assertNotIn(record["forecast_id"], rejected.text)

    def test_legacy_artifact_without_creation_metadata_remains_readable(self):
        record = self.seed(self.owner(), "legacy", value=112)
        with self.f.store.db() as con:
            con.execute("DELETE FROM task_events WHERE task_id='legacy'")
        self.assertEqual(self.detail("legacy").json()["record"], record)
        self.assertEqual(self.client.get("/api/forecasts?review=1", headers=modes.STANDARD).json()["total"], 1)

    def test_conflicting_report_and_event_are_rejected_before_opening_archive(self):
        record = self.seed(self.owner(), "mismatch")
        task = self.f.store.task("mismatch")
        task["artifacts"][0]["parts"][0]["data"]["analysis"]["forecast_evidence"]["integrity_id"] = record["integrity_id"]
        self.f.store.task("mismatch", task)
        for key, snapshot in (("a"*64, record["integrity_id"]), (record["forecast_id"], "b"*64)):
            event = {"kind": "forecast", "forecast_id": key, "forecast_record_id": snapshot}
            with self.f.store.db() as con:
                con.execute("UPDATE task_events SET body=? WHERE task_id='mismatch'", (json.dumps(event),))
            with self.subTest(key=key):
                response = self.detail("mismatch")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")

    def test_only_verified_issuance_facts_are_projected(self):
        record = self.seed(self.owner(), "evidence")
        task = self.f.store.task("evidence")
        analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        issued = record["prediction"]["generated_at"]
        later = (instant(issued) + timedelta(microseconds=1)).isoformat()
        fact = {"name": "收盘价", "value": 100, "unit": "CNY", "source": "合成观测", "observed_at": issued, "available_at": issued}
        analysis["facts"] = [fact, {**fact, "source": "迟到的事实", "available_at": later}]
        self.f.store.task("evidence", task)
        result = self.detail("evidence").raise_for_status().json()
        self.assertEqual(result["basis"]["facts"], [fact])
        self.assertEqual(result["basis"]["fact_count"], 1)
        self.assertNotIn("迟到的事实", str(result))
        analysis["facts"] = [None]
        self.f.store.task("evidence", task)
        self.assertEqual(self.detail("evidence").json()["error"]["code"], "FORECAST_CORRUPT")
        analysis["facts"] = [fact]
        analysis["prediction"] = {**record["prediction"], "subject": "OTHER.SZ"}
        self.f.store.task("evidence", task)
        self.assertEqual(self.detail("evidence").json()["error"]["code"], "FORECAST_CONFLICT")

    def test_future_duplicate_cannot_reveal_a_receipt_before_it_exists(self):
        record = self.seed(self.owner(), "future")
        archive = ForecastArchive(self.f.root)
        future = utcnow() + timedelta(hours=2)
        saved = archive.evaluate(record["forecast_id"], actual(record), now=future)["evaluation"]
        self.assertEqual(self.detail("future").json()["evaluations"], [])
        body = self.prepare("future", record)
        # Also protect old clients without preview_id.
        body.pop("preview_id", None)
        response = self.post("future", "evaluate", body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")
        self.assertNotIn(saved["evaluation_id"], response.text)
        self.assertEqual(archive.show(record["forecast_id"], now=future)["evaluations"], [saved])

    def test_resealed_boolean_error_and_numeric_hit_are_not_valid_metrics(self):
        record = self.seed(self.owner(), "shape", value=111)
        folder = self.f.root / "forecasts/evaluations" / record["forecast_id"]
        path, = folder.glob("*.json")
        original = json.loads(path.read_bytes())
        del original["integrity_id"]
        for field, value in (("direction_correct", 1), ("absolute_error", True)):
            with self.subTest(field=field):
                path.write_bytes(canonical(seal({**original, "metrics": {**original["metrics"], field: value}})))
                response = self.detail("shape")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "FORECAST_CORRUPT")

    def test_historical_tool_rechecks_query_owner_before_archive_read(self):
        other, owner = self.owner(), self.owner()
        record = self.seed(owner, "history", value=111)
        task = self.f.store.task("history")
        prediction = record["prediction"]
        task["metadata"]["request"] = {"subject": prediction["subject"], "synthetic": True}
        self.f.store.task("history", task)
        request = {"prediction": prediction, "_owner": owner, "_mode": "standard"}
        cutoff = instant(task["status"]["timestamp"])
        query = finance_tools.query

        def reassign(*args, **kwargs):
            result = query(*args, **kwargs)
            self.assertEqual(result["row_count"], 1)
            with self.f.store.db() as con:
                con.execute("UPDATE memory_tasks SET owner=? WHERE task='history'", (other,))
            return result

        with patch.object(finance_tools, "query", reassign), \
                patch.object(ForecastArchive, "show", side_effect=AssertionError("不能打开已转移的私有归档")), \
                self.assertRaises(ServiceError) as caught:
            finance_tools.archive_views(self.f.store, request, cutoff)
        self.assertEqual(caught.exception.code, "FORBIDDEN")


class DirectionComparabilityTests(unittest.TestCase):
    setUp = finance.FinanceToolTests.setUp
    archived = finance.FinanceToolTests.archived
    put_task = finance.FinanceToolTests.put_task

    def test_numeric_selection_honors_timezone_and_preserves_threshold_independent_baseline(self):
        p, d = inputs()
        archive = ForecastArchive(self.fixture.root)
        for name, definition, truth, saved in (
            ("one", d, 112, None), ("two", {**d, "flat_tolerance": 20}, 106, None),
            ("other", {**d, "timezone": "UTC"}, 150, self.cutoff - timedelta(minutes=1)),
        ):
            key = self.archived(p, definition, truth, archive, suffix=name, evaluated_at=saved)
            self.put_task(self.owner, name, key)
        request = {**self.request, "prediction": p, "evaluation_definition": d}
        views = finance_tools.archive_views(self.store, request, self.cutoff)
        rows, _, source = finance_tools.numeric_errors(views, request, "合成归档", compare=True)
        checked = {key: value for key, _, value, _ in rows}
        self.assertEqual((checked["sample"], checked["mae"], checked["baseline_mae"]), (2, 3, 9))
        self.assertEqual(checked["direction_sample"], 1)
        self.assertIn("排除 1 条", source)
        rows, _, source = finance_tools.numeric_errors(views, {**request, "evaluation_definition": None}, "合成归档")
        recent = {key: value for key, _, value, _ in rows}
        self.assertEqual((recent["sample"], recent["mae"]), (1, 40))
        self.assertIn("UTC", source)

    def test_direction_samples_exclude_other_models_horizons_targets_units_and_thresholds(self):
        p, d = inputs()
        archive = ForecastArchive(self.fixture.root)
        numeric = {k: v for k, v in p.items() if k != "direction"}
        for name, model, definition, truth, saved in (
            ("up", p, d, 112, None), ("down", p, d, 98, None),
            ("cycle", {**p, "horizon": {"unit": "hours", "value": 2}}, d, 112, None),
            ("other-model", {**p, "model_version": "version2"}, d, 112, None),
            ("currency", {**p, "value_unit": "USD"}, {**d, "unit": "USD"}, 112, None),
            ("threshold", p, {**d, "flat_tolerance": 20}, 112, None),
            ("timezone", p, {**d, "timezone": "UTC"}, 112, None),
            ("adjusted", p, {**d, "metric": "close_adjusted"}, 98, self.cutoff - timedelta(minutes=2)),
            ("numeric", numeric, d, 112, self.cutoff - timedelta(minutes=1)),
        ):
            key = self.archived(model, definition, truth, archive, suffix=name, evaluated_at=saved)
            self.put_task(self.owner, name, key)

        def evaluate(definition):
            request = {**self.request, "prediction": {**p, "generated_at": self.cutoff.isoformat()}, "evaluation_definition": definition}
            result = finance_tools.observations(self.store, request, finance_tools.EVALUATIONS, None)
            return {f["id"].split(":")[-1]: f["value"] for f in result["data"]["facts"]}, result["source"]

        exact, _ = evaluate(d)
        self.assertEqual((exact["evaluated"], exact["sample"], exact["hit"]), (9, 2, 50))
        self.assertEqual(exact["excluded"], 7)
        missing, _ = evaluate({**d, "metric": "volume"})
        self.assertEqual((missing["sample"], missing["excluded"]), (0, 9))
        self.assertNotIn("hit", missing)
        fallback, source = evaluate(None)
        self.assertEqual((fallback["sample"], fallback["hit"], fallback["excluded"]), (1, 0, 8))
        self.assertIn("最近", source)
        self.assertEqual(fallback["metric"], "close_adjusted")
        self.assertEqual(fallback["flat_tolerance"], d["flat_tolerance"])
