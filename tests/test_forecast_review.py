"""Personal review is a private projection of existing, immutable forecast receipts."""
import json
import math
import stat
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_mode_isolation as modes
from stock_predict_mailer.agent_service.contracts import ServiceError, instant, utcnow
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive, check_entry, seal
from stock_predict_mailer.control import forecast_review, forecast_views
from stock_predict_mailer.control.orchestrator import a2a_task
from test_forecast_tasks import inputs
from test_observation_preview import actual

PATH = "/api/forecasts"


class ForecastReviewTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner

    def read(self, review="1", **params):
        response = self.client.get(PATH, params={"review": review, **params}, headers=modes.STANDARD)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def link(self, owner, tid, key, *, mode="standard", state="completed", context=None, debug=None):
        data = {"analysis": {"forecast_evidence": {"forecast_id": key}}}
        task = a2a_task(tid, state, mode=mode, result=data if state == "completed" else None)
        if context:
            task["contextId"] = context
        if debug:
            task["metadata"]["workflow"] = {"debug": debug}
        self.f.store.task(tid, task)
        self.f.store.append_event(tid, {"kind": "forecast", "forecast_id": key})
        if owner:
            with self.f.store.db() as con:
                con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (tid, owner, "fixture"))

    def seed(self, owner, tid, *, generated=None, subject="600519.SH", value=None, hours=1, synthetic=True, unit="CNY",
             metric="close_unadjusted", tolerance=.1, kind="both", **options):
        p, d = inputs()
        generated = generated or utcnow() - timedelta(hours=4)
        p.update(subject=subject, prediction_id=tid, generated_at=generated.isoformat(), valid_until=(generated+timedelta(minutes=30)).isoformat(),
                 synthetic=synthetic, value_unit=unit, horizon={"value": hours, "unit": "hours"})
        if kind == "numeric":
            del p["direction"]
        elif kind == "direction":
            del p["value"], p["value_unit"]
        d.update(target_at=(generated + timedelta(hours=hours)).isoformat(), unit=unit, metric=metric, flat_tolerance=tolerance)
        d["reference"].update(observed_at=p["generated_at"], available_at=p["generated_at"], synthetic=synthetic)
        archive = ForecastArchive(self.f.root)
        record = archive.register(p, d, now=generated+timedelta(seconds=10))["record"]
        self.link(owner, tid, record["forecast_id"], **options)
        if value is not None:
            archive.evaluate(record["forecast_id"], actual(record, value=value))
        return record

    def test_explicit_private_standard_scope_before_file_access(self):
        other, owner = self.owner(), self.owner()
        self.seed(other, "other")
        self.seed(None, "public")
        self.seed(owner, "professional", mode="professional")
        self.seed(owner, "legacy", mode="legacy")
        self.seed(owner, "child", context="main")
        self.seed(owner, "debug", debug="step")
        with patch.object(ForecastArchive, "show", side_effect=AssertionError("out of scope archive opened")):
            self.assertEqual(self.read()["items"], [])
            self.assertEqual(self.read("stats")["total"], 0)
            self.assertEqual(sum(self.read("summary")["counts"].values()), 0)
        for headers in ({}, modes.PROFESSIONAL, modes.LEGACY, {**modes.STANDARD, "X-Memory-Key": ""}):
            self.assertEqual(self.client.get(PATH+"?review=1", headers=headers).status_code, 403)

    def test_invalid_scope_and_filters(self):
        self.owner()
        for query in ("review=2", "review=1&review=stats", "review=1&owner=x", "review=1&limit=51", "review=1&limit=0",
                      "review=1&before=-1", "review=1&before=9223372036854775808", "review=1&before=a", "review=1&state=ready",
                      "review=1&start=2026-02-29", "review=1&end=20261201", "review=1&start=2026-01-02&end=2026-01-01",
                      "review=1&subject=a%0Ab", "review=1&subject="+"a"*201, "review=summary&limit=2", "review=stats&state=pending"):
            with self.subTest(query=query):
                response = self.client.get(PATH+"?"+query, headers=modes.STANDARD)
                self.assertEqual(response.status_code, 400, response.text)

    def test_group_before_pagination_event_fallback_and_status(self):
        owner = self.owner()
        old = self.seed(owner, "first")
        self.seed(owner, "failed", state="failed")
        self.seed(owner, "canceled", state="canceled")
        self.link(owner, "duplicate", old["forecast_id"])
        self.seed(owner, "evaluated", value=110)
        self.seed(owner, "pending", hours=6)
        self.seed(owner, "different", subject="000001.SZ")
        for i in range(26):
            self.f.store.task(str(i), a2a_task(str(i), "failed", mode="standard"))
            with self.f.store.db() as con:
                con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (str(i), owner, "fixture"))
        first = self.read(state="due", subject="sh600519", limit=2)
        self.assertEqual(first["total"], 3)
        self.assertEqual([item["task_id"] for item in first["items"]], ["duplicate", "canceled"])
        last = self.read(state="due", subject="0519", limit=2, before=first["next_before"])
        self.assertEqual([item["task_id"] for item in last["items"]], ["failed"])
        self.assertIsNone(last["next_before"])
        self.assertEqual(last["total"], 3)
        self.assertEqual(self.read("summary")["counts"], {"pending": 1, "due": 4, "evaluated": 1})
        self.assertEqual(self.read()["items"][0]["horizon"], {"unit": "hours", "value": 1})
        self.assertEqual(self.read(state="evaluated")["items"][0]["latest_metrics"]["absolute_error"], 0)

    def test_shanghai_generation_day_alias_and_literal_search(self):
        owner = self.owner()
        for name, stamp in (("outside", "2023-11-01T15:59:59.999999Z"), ("first", "2023-11-01T16:00:00Z"),
                            ("last", "2023-11-02T23:59:59.999999+08:00"), ("after", "2023-11-02T16:00:00Z")):
            self.seed(owner, name, generated=instant(stamp), subject="SH600519", value=90)
        self.seed(owner, "literal", subject="DEMO_%")
        day = {"start": "2023-11-02", "end": "2023-11-02", "subject": "600519.sh"}
        self.assertEqual([row["task_id"] for row in self.read(**day)["items"]], ["last", "first"])
        self.assertEqual(self.read("stats", **day)["groups"][0]["count"], 2)
        self.assertEqual(self.read(subject="_%")["total"], 1)

    def test_cache_tracks_maturity_external_revision_and_deletion(self):
        owner = self.owner()
        record = self.seed(owner, "pending", hours=5)
        self.assertEqual(self.read()["items"][0]["state"], "pending")
        future = instant(record["definition"]["target_at"]) + timedelta(hours=1)
        with patch.object(forecast_views, "utcnow", return_value=future):
            self.assertEqual(self.read()["items"][0]["state"], "due")
            archive = ForecastArchive(self.f.root)
            archive.evaluate(record["forecast_id"], actual(record), now=future-timedelta(minutes=1))
            self.assertEqual(self.read("stats")["groups"][0]["mae"], 2)
            archive.evaluate(record["forecast_id"], actual(record, value=116), now=future)
            self.assertEqual(self.read("stats")["groups"][0]["mae"], 6)
            self.assertEqual(self.read()["items"][0]["evaluation_count"], 2)
        self.assertEqual(self.read("stats")["groups"], [])
        self.assertEqual(self.read("summary")["counts"]["pending"], 1)
        with patch.object(forecast_views, "utcnow", return_value=future):
            self.assertEqual(self.read("stats")["groups"][0]["mae"], 6)
        self.server.engine.memory.delete_task("pending")
        self.assertEqual(self.read()["total"], 0)

    def test_home_cold_scope_requires_sync_and_warm_read_skips_archive_bodies(self):
        owner = self.owner()
        for i in range(21):
            self.seed(owner, str(i))
        with patch.object(ForecastArchive, "show", side_effect=AssertionError("unbounded startup")):
            cold = self.read("summary")
            self.assertTrue(cold["needs_sync"])
            self.assertNotIn("counts", cold)
        self.assertEqual(self.read(limit=1)["total"], 21)
        with patch.object(ForecastArchive, "show", side_effect=AssertionError("unnecessary reread")):
            self.assertEqual(self.read("summary")["counts"]["due"], 21)
            self.assertEqual(self.read(limit=1)["total"], 21)

    def test_disjoint_groups_and_direction_only(self):
        owner = self.owner()
        self.seed(owner, "first", kind="direction", value=100)
        for index, option in enumerate(({"synthetic": False}, {"hours": 2}, {"tolerance": 1}, {"metric": "open"},
                                        {"unit": "USD"}, {"subject": "000001.SZ"})):
            self.seed(owner, "case"+str(index), kind="numeric", value=101, **option)
        first = self.read("stats", limit=6)
        self.assertEqual(first["total"], 7)
        self.assertEqual(len(first["groups"]), 6)
        for row in first["groups"]:
            self.assertEqual((row["direction_count"], row["numeric_count"]), (0, 1))
        last = self.read("stats", limit=6, before=first["next_before"])
        group, = last["groups"]
        self.assertEqual((group["direction_count"], group["numeric_count"]), (1, 0))
        self.assertIsNone(group["mae"])
        self.assertIsNone(group["baseline_rmse"])
        self.assertIsNone(last["next_before"])

    def test_last_twelve_months_full_coverage_and_large_values(self):
        owner = self.owner()
        for index in range(13):
            generated = instant(f"{2022+index//12:04d}-{index%12+1:02d}-01T00:00:00Z")
            self.seed(owner, str(index), generated=generated, value=1e308)
        group, = self.read("stats")["groups"]
        self.assertEqual(group["count"], 13)
        self.assertTrue(math.isfinite(group["rmse"]))
        self.assertEqual((group["start"], group["end"]), ("2022-01-01", "2023-01-01"))
        self.assertEqual(len(group["trend"]), 12)
        self.assertEqual(group["trend"][0]["month"], "2022-02")
        self.assertEqual(group["trend"][-1]["month"], "2023-01")

    def test_changed_receipt_and_read_budget_fail_closed(self):
        owner = self.owner()
        record = self.seed(owner, "first", value=110)
        for field in ("MAX_RESPONSE", "MAX_READ"):
            with patch.object(forecast_views, field, 1):
                response = self.client.get(PATH+"?review=1", headers=modes.STANDARD)
                self.assertEqual(response.json()["error"]["code"], "FORECAST_LIMIT")
        self.read()
        folder = self.f.root / "forecasts" / "evaluations" / record["forecast_id"]
        next(folder.glob("*.json")).write_text("{}", encoding="utf-8")
        response = self.client.get(PATH+"?review=summary", headers=modes.STANDARD)
        self.assertEqual(response.json()["error"]["code"], "FORECAST_CORRUPT")
        self.assertNotIn("counts", response.json())


    def test_late_registration_is_available_after_many_progress_events(self):
        owner = self.owner()
        with self.f.store.db() as con:
            con.executemany("INSERT INTO task_events(task_id,body) VALUES (?,?)", [("late", '{"kind":"progress"}')]*120)
        record = self.seed(owner, "late", state="canceled")
        self.f.store.append_event("late", {"kind": "forecast", "forecast_id": "b"*64})
        row, = self.read()["items"]
        detail = self.client.get("/api/tasks/late/forecast", headers=modes.STANDARD).raise_for_status().json()
        self.assertEqual(detail["record"], record)
        self.assertEqual(row["forecast_id"], record["forecast_id"])

    def test_both_cached_and_new_snapshots_must_match_report_and_event_links(self):
        owner = self.owner()
        record = self.seed(owner, "complete")
        task = self.f.store.task("complete")
        evidence = task["artifacts"][0]["parts"][0]["data"]["analysis"]["forecast_evidence"]
        evidence["integrity_id"] = record["integrity_id"]
        self.f.store.task("complete", task)
        # Even a newer event-only alias must preserve the original binding.
        self.link(owner, "alias", record["forecast_id"], state="failed")
        self.assertEqual(self.read()["items"][0]["task_id"], "alias")
        evidence["integrity_id"] = "f"*64
        self.f.store.task("complete", task)
        response = self.client.get(PATH+"?review=summary", headers=modes.STANDARD)
        self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")
        evidence["integrity_id"] = record["integrity_id"]
        self.f.store.task("complete", task)
        replacement = {k: v for k, v in record.items() if k != "integrity_id"}
        replacement["registered_at"] = (instant(record["registered_at"])+timedelta(seconds=1)).isoformat()
        path = self.f.root / "forecasts" / "records" / (record["forecast_id"]+".json")
        path.write_text(json.dumps(seal(replacement)), encoding="utf-8")
        self.assertEqual(ForecastArchive(self.f.root).show(record["forecast_id"])["record"], seal(replacement))
        response = self.client.get(PATH+"?review=stats", headers=modes.STANDARD)
        self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")
        self.assertNotIn("groups", response.json())

    def test_cold_list_limits_files_per_request_even_for_small_records(self):
        owner = self.owner()
        for i in range(7):
            self.seed(owner, str(i))
        with patch.object(forecast_review, "COLD_RECORDS", 3):
            for count in (3, 6):
                page = self.read("stats")
                self.assertEqual(set(page), {"as_of", "needs_sync", "synced", "total_records"})
                self.assertEqual((page["synced"], page["total_records"]), (count, 7))
            self.assertEqual(self.read()["total"], 7)
            self.assertEqual(self.read("summary")["counts"]["due"], 7)

    def test_progress_reads_only_the_next_batch_and_revalidates_before_publication(self):
        owner = self.owner()
        records = [self.seed(owner, str(i), value=112) for i in range(7)]
        touched = []
        signatures = forecast_review._signatures

        def measure(reader, keys):
            touched.append(set(keys))
            return signatures(reader, keys)

        with patch.object(forecast_review, "COLD_RECORDS", 3), patch.object(forecast_review, "_signatures", measure):
            for batch, count in ((records[4:], 3), (records[1:4], 6)):
                touched.clear()
                result = self.read("stats")
                self.assertEqual(set(result), {"as_of", "needs_sync", "synced", "total_records"})
                self.assertEqual(result["synced"], count)
                self.assertEqual(set.union(*touched), {record["forecast_id"] for record in batch})
            # An old file can change between batches. No scores may escape
            # until even the earliest batch has passed a complete check.
            receipt, = (self.f.root / "forecasts" / "evaluations" / records[-1]["forecast_id"]).glob("*.json")
            receipt.write_text("{}", encoding="utf-8")
            result = self.client.get(PATH+"?review=stats", headers=modes.STANDARD).json()
            self.assertEqual(result["error"]["code"], "FORECAST_CORRUPT")
            self.assertNotIn("groups", result)

    def test_warm_receipt_changed_during_final_hydration_is_never_published_stale(self):
        owner = self.owner()
        old = self.seed(owner, "old")
        self.assertEqual(self.read()["items"][0]["state"], "due")
        self.seed(owner, "new")
        hydrate = forecast_review._hydrate

        def concurrent_evaluation(reader, keys):
            result = hydrate(reader, keys)
            ForecastArchive(self.f.root).evaluate(old["forecast_id"], actual(old))
            return result

        with patch.object(forecast_review, "_hydrate", concurrent_evaluation):
            reply = self.client.get(PATH+"?review=1", headers=modes.STANDARD).json()
        self.assertEqual(reply.get("error", {}).get("code"), "FORECAST_BUSY", reply.keys())
        self.assertNotIn("items", reply)
        self.assertEqual(self.read("summary")["counts"]["evaluated"], 1)

    def test_budget_exposes_only_progress_and_expires_at_future_receipt(self):
        owner = self.owner()
        self.seed(owner, "first")
        record = self.seed(owner, "future")
        future = utcnow() + timedelta(days=1)
        archive = ForecastArchive(self.f.root)
        archive.evaluate(record["forecast_id"], actual(record), now=future)
        future_record = self.f.root / "forecasts" / "records" / (record["forecast_id"]+".json")
        receipt, = (self.f.root / "forecasts" / "evaluations" / record["forecast_id"]).glob("*.json")
        limit = future_record.stat().st_size + receipt.stat().st_size + 200
        with patch.object(forecast_views, "MAX_READ", limit):
            page = self.read()
            self.assertEqual(set(page), {"as_of", "needs_sync", "synced", "total_records"})
            self.assertTrue(page["needs_sync"])
            self.assertEqual((page["synced"], page["total_records"]), (1, 2))
            full = self.read()
            self.assertEqual(full["total"], 2)
            self.assertEqual(full["items"][0]["state"], "due")
            self.assertIsNone(full["items"][0]["latest_metrics"])
            self.assertNotIn(future.isoformat(), str(full))
        with patch.object(forecast_views, "utcnow", return_value=future):
            self.assertEqual(self.read("stats")["groups"][0]["numeric_count"], 1)
        self.assertEqual(self.read("summary")["counts"]["evaluated"], 0)

    def test_worker_aggregate_budget_and_corruption_never_yield_partial_scores(self):
        owner = self.owner()
        for i in range(9):
            self.seed(owner, str(i), value=112)
        files = list((self.f.root / "forecasts").rglob("*.json"))
        budget = sum(path.stat().st_size for path in files)
        with patch.object(forecast_views, "MAX_READ", budget):
            page = self.read("stats")
            self.assertEqual((page["synced"], page["total_records"]), (8, 9))
            self.assertNotIn("groups", page)
            self.assertEqual(self.read("stats")["groups"][0]["count"], 9)
        self.server.store.forecast_cache.clear()
        files[0].write_text("{}", encoding="utf-8")
        result = self.client.get(PATH+"?review=1", headers=modes.STANDARD).json()
        self.assertEqual(result["error"]["code"], "FORECAST_CORRUPT")
        self.assertNotIn("items", result)
        self.assertFalse(self.server.store.forecast_cache)


class ArchiveEntryTests(unittest.TestCase):
    def test_reparse_symlink_and_wrong_file_type_are_rejected(self):
        for directory, kind, attributes in ((False, stat.S_IFLNK, 0), (True, stat.S_IFLNK, 0),
                                            (True, stat.S_IFDIR, 0x400), (False, stat.S_IFREG, 0x400),
                                            (True, stat.S_IFREG, 0), (False, stat.S_IFDIR, 0)):
            with self.subTest(directory=directory, kind=kind, attributes=attributes), self.assertRaises(ServiceError) as caught:
                check_entry(SimpleNamespace(st_mode=kind, st_file_attributes=attributes), directory=directory)
            self.assertEqual(caught.exception.code, "FORECAST_PATH")

    def test_regular_file_cannot_replace_directory_or_directory_replace_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "forecasts").write_text("marker", encoding="utf-8")
            archive = ForecastArchive(root)
            with self.assertRaises(ServiceError) as caught:
                archive.show("a"*64)
            self.assertEqual(caught.exception.code, "FORECAST_PATH")
            with self.assertRaises(ServiceError) as caught:
                archive._read(root)
            self.assertEqual(caught.exception.code, "FORECAST_PATH")
            self.assertEqual((root / "forecasts").read_text(encoding="utf-8"), "marker")
