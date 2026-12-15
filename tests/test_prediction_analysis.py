"""在隔离的专业工作区内执行完整预测分析、复核、模拟交付和历史回放。"""
import unittest
from datetime import timedelta
from math import sqrt
from pathlib import Path
from unittest.mock import patch

import test_finance_tools as finance
import test_prediction_review as reviews
import test_workflow_chat as chat
from stock_predict_mailer.agent_service.adapters import MockContextAdapter
from stock_predict_mailer.agent_service.contracts import instant
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive
from stock_predict_mailer.control import workflow_tools
from test_forecast_tasks import inputs
from test_prediction_review import ADDRESS
from test_workflow_chat import BASE, MODE


class PredictionAnalysisTests(unittest.TestCase):
    tearDown = chat.WorkflowChatTests.tearDown
    access = chat.WorkflowChatTests.access
    payload = chat.WorkflowChatTests.payload
    save = chat.WorkflowChatTests.save
    submit = chat.WorkflowChatTests.submit
    terminal = chat.WorkflowChatTests.terminal
    policy = reviews.PredictionReviewTests.policy
    await_review = reviews.PredictionReviewTests.await_review
    restart_console = reviews.PredictionReviewTests.restart_console
    review = reviews.PredictionReviewTests.review
    respond = reviews.PredictionReviewTests.respond
    outbox = reviews.PredictionReviewTests.outbox
    completed = reviews.PredictionReviewTests.completed
    put_task = finance.FinanceToolTests.put_task
    archived = finance.FinanceToolTests.archived

    def setUp(self):
        chat.WorkflowChatTests.setUp(self)
        self.key = self.access()
        self.store = self.server.store
        self.policy(transport="file", recipient_allowlist=[ADDRESS], allow_synthetic=True)
        self.flow = self.client.get(BASE + "/stock-prediction-analysis", headers=MODE).json()

    def test_copy_review_restart_and_history_keep_paired_sample_and_one_delivery(self):
        base = self.flow
        self.flow = self.save("完整预测分析与报告 副本", base["graph"], inputs=base["inputs"])
        self.assertNotEqual(self.flow["id"], base["id"])
        context = MockContextAdapter().fetch()
        p, definition = inputs()
        self.cutoff = instant(p["generated_at"])
        owner = self.server.engine.memory.owner(self.key)
        key = self.archived(p, definition, 113, ForecastArchive(self.f.root), suffix="history")
        self.put_task(owner, "history", key, mode="professional")
        context["facts"][0].update(observed_at=p["generated_at"], available_at=p["generated_at"])
        series = context.pop("chart_data")
        series["series"]["forecast"]["points"] = [{"at": definition["target_at"], "value": p["value"]}]
        payload = self.payload(self.flow, notify=True, recipients=[ADDRESS], context=context, chart_data=series,
                               prediction=p, evaluation_definition=definition)
        with patch.object(self.server.engine.models, "generate", wraps=self.server.engine.models.generate) as model:
            self.await_review(payload)
            facts = model.call_args.args[2]["facts"]
            self.assertEqual(model.call_count, 1)
        self.assertEqual(self.submit(self.flow, payload), self.tid)
        preview = self.review().json()
        self.assertIn("输入序列平均绝对误差", preview["report"])
        self.assertEqual(len(preview["charts"]), 2)
        self.assertTrue(preview["synthetic"])
        self.restart_console(self.key)
        self.assertEqual(self.review().json(), preview)
        self.policy(recipient_allowlist=[])
        self.assertEqual(self.respond("send").status_code, 403)
        self.assertFalse(self.outbox())
        self.policy(recipient_allowlist=[ADDRESS])
        self.assertEqual(self.respond("send").status_code, 202)
        self.assertEqual(self.respond("send").json()["error"]["code"], "WORKFLOW_CONFLICT")
        result = self.completed()
        self.assertEqual(result["mail"]["status"], "simulated")
        analysis = result["analysis"]
        self.assertEqual(analysis["facts"], facts)
        values = {item["id"]: item["value"] for item in facts}
        self.assertEqual(values["forecast_performance:mae"], 3)
        self.assertEqual(values["forecast_performance:sample"], 1)
        self.assertAlmostEqual(values["forecast_performance:paired_mae"], .05)
        self.assertAlmostEqual(values["forecast_performance:paired_rmse"], .05)
        self.assertEqual(values["forecast_performance:baseline_mae"], 13)
        self.assertIn("历史均方根误差", preview["report"])
        self.assertEqual(values["forecast_performance:pairs"], 4)
        self.assertIn("平均绝对误差 0.05", analysis["charts"][1]["caption"])
        self.assertEqual(analysis["analysis_id"], preview["analysis_id"])
        report = Path(result["report_path"])
        self.assertIn("输入序列平均绝对误差", report.read_text(encoding="utf8"))
        self.assertTrue((report.parent / "renderers.json").is_file())
        receipt = self.client.get(f"{BASE}/{self.flow['id']}/runs/{self.tid}", headers=MODE).json()
        self.assertEqual(receipt["version"], self.flow["revision"])
        self.assertEqual(receipt["task"]["artifacts"][0]["parts"][0]["data"], result)
        self.assertEqual(len(self.outbox()), 1)

    def test_archive_summary_uses_only_visible_comparable_observations(self):
        p, definition = inputs()
        self.cutoff = instant(p["generated_at"])
        owner = self.server.engine.memory.owner(self.key)
        archive = ForecastArchive(self.f.root)
        owned = self.archived(p, definition, 113, archive, suffix="own")
        self.put_task(owner, "completed", owned, mode="professional")
        self.put_task(owner, "twice", owned, mode="professional")
        for label, kwargs in (("ordinary", {"mode": "standard"}), ("future", {"when": self.cutoff + timedelta(seconds=1)}),
                              ("other", {"owner": self.server.engine.memory.create_owner()["owner"]})):
            key = self.archived(p, definition, 90, archive, suffix=label)
            self.put_task(tid=label, key=key, **{"owner": owner, "mode": "professional", **kwargs})
        payload = self.payload(self.flow, prediction=p, evaluation_definition=definition)
        self.tid = self.submit(self.flow, payload)
        result = self.completed()
        analysis = result["analysis"]
        self.assertEqual(analysis["forecast_evidence"]["definition"]["metric"], definition["metric"])
        facts = {item["id"]: item["value"] for item in analysis["facts"]}
        self.assertEqual(facts["forecast_performance:sample"], 1)
        self.assertEqual(facts["forecast_performance:mae"], 3)
        self.assertEqual(facts["forecast_performance:bias"], 3)
        event = next(e for e in self.store.events(self.tid) if e["kind"] == "node_result" and e["step"] == "history")
        self.assertEqual(event["summary"]["archive_count"], 1)
        self.assertEqual(event["summary"]["archives"][0]["forecast_id"], owned)
        self.assertFalse(self.outbox())

    def test_same_samples_compare_to_frozen_references_and_keep_direction_denominator(self):
        p, d = inputs()
        self.cutoff = instant(p["generated_at"])
        owner = self.server.engine.memory.owner(self.key)
        archive = ForecastArchive(self.f.root)
        for suffix, prediction, definition, actual in (
            ("above", p, d, 114), ("below", {**p, "direction": "down"}, d, 108),
            ("no-direction", {k: v for k, v in p.items() if k != "direction"}, d, 110),
            ("other-tolerance", p, {**d, "flat_tolerance": 20}, 110),
            ("other-basis", p, {**d, "metric": "close_adjusted"}, 500),
        ):
            key = self.archived(prediction, definition, actual, archive, suffix=suffix)
            self.put_task(owner, suffix, key, mode="professional")
        self.tid = self.submit(self.flow, self.payload(self.flow, prediction=p, evaluation_definition=d))
        analysis = self.completed()["analysis"]
        facts = {f["id"].split(":")[-1]: f["value"] for f in analysis["facts"]}
        self.assertEqual((facts["sample"], facts["mae"], facts["bias"]), (4, 1.5, .5))
        self.assertAlmostEqual(facts["rmse"], sqrt(5), places=5)
        self.assertEqual(facts["baseline_mae"], 10.5)
        self.assertAlmostEqual(facts["baseline_rmse"], sqrt(115), places=5)
        self.assertEqual((facts["direction_sample"], facts["direction_hit"], facts["flat_tolerance"]), (2, 50, .1))
        self.assertFalse(self.outbox())

    def test_future_fact_never_reaches_review_model_even_if_history_node_is_skippable(self):
        p, d = inputs()
        context = MockContextAdapter().fetch()
        del context["chart_data"]
        later = (instant(p["generated_at"]) + timedelta(microseconds=1)).isoformat()
        context["facts"][0].update(observed_at=p["generated_at"], available_at=later, value="私有事实")
        base = self.flow
        for custom in (False, True):
            with self.subTest(custom=custom):
                if custom:
                    next(n for n in base["graph"]["nodes"] if n["id"] == "history")["data"]["failurePolicy"] = "skip"
                    self.flow = self.save("允许跳过历史", base["graph"], inputs=base["inputs"])
                payload = self.payload(self.flow, prediction=p, context=context, **({} if custom else {"evaluation_definition": d}))
                models = self.server.engine.models
                with patch.object(models, "generate", wraps=models.generate) as model:
                    tid = self.submit(self.flow, payload)
                    task = self.terminal(tid)
                self.assertEqual(task["status"]["state"], "failed")
                self.assertEqual(task["metadata"]["error"]["code"], "FORECAST_FUTURE_DATA")
                self.assertNotIn("私有事实", str(task["metadata"]["error"]))
                model.assert_not_called()
                self.assertFalse(any(e["kind"] == "forecast" for e in self.store.events(tid)))
                self.assertFalse(task["artifacts"])
                self.assertFalse(self.outbox())

    def test_forecast_history_limits_to_owned_completed_analyses_at_exact_cutoff(self):
        p, _ = inputs()
        self.cutoff = instant(p["generated_at"]).replace(microsecond=0)
        p["generated_at"] = self.cutoff.isoformat()
        owner = self.server.engine.memory.owner(self.key)
        self.put_task(owner, "known", "a" * 64, mode="professional")
        for index in range(6):
            self.put_task(owner, f"late{index}", "b" * 64, mode="professional", when=self.cutoff + timedelta(microseconds=1))
        self.put_task(None, "legacy", "c" * 64, mode="professional")
        self.put_task(owner, "standard", "d" * 64)
        self.put_task(owner, "real", "e" * 64, mode="professional", synthetic=False)
        self.put_task(self.server.engine.memory.create_owner()["owner"], "other", "f" * 64, mode="professional")
        request = {"_mode": "professional", "_owner": owner, "prediction": p}
        config = {"tool": "forecast_history", "required": False}
        result = workflow_tools.call(self.server.engine, {"request": request}, config, "history")
        self.assertEqual([row["task_id"] for row in result["rows"]], ["known"])
        self.assertEqual((result["row_count"], result["has_more"]), (1, False))
        for missing in ("_mode", "_owner"):
            scoped = {k: v for k, v in request.items() if k != missing}
            self.assertFalse(workflow_tools.call(self.server.engine, {"request": scoped}, config, "history")["rows"])

    def test_mcp_synthetic_facts_and_chart_data_cannot_enter_a_non_synthetic_report(self):
        profile = self.f.mcp()
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = [profile["id"] + ":get_context"]
        self.store.save_settings(settings)
        for explicit in (True, False):
            with self.subTest(explicit=explicit):
                context = MockContextAdapter().fetch()
                if explicit:
                    context["synthetic"] = True
                    context["facts"][0]["source"] = "本地测试"
                    del context["chart_data"]
                else:
                    context["facts"] = []
                payload = self.payload(self.flow)
                payload["parameters"]["prediction"]["synthetic"] = False
                with patch.object(self.server.engine.mcp, "call", return_value=context), patch.object(self.server.engine.models, "generate") as model:
                    tid = self.submit(self.flow, payload)
                    task = self.terminal(tid)
                self.assertEqual(task["status"]["state"], "failed")
                self.assertIn("TOOL_SYNTHETIC_MISMATCH", [e.get("code") for e in self.store.events(tid) if e["kind"] == "tool"])
                model.assert_not_called()
                self.assertFalse(task["artifacts"])
                self.assertFalse(self.outbox())

    def test_basis_validation_is_private_read_only_and_matches_admission(self):
        p, d = inputs()
        url = "/api/workflows/predictions/validate"
        body = {"prediction": p, "evaluation_definition": d}
        with self.store.db() as con:
            before = con.execute("SELECT count(*) FROM tasks").fetchone()
        with patch.object(ForecastArchive, "register", side_effect=AssertionError):
            self.assertEqual(self.client.post(url, headers=MODE, json=body).json(), {"valid": True})
            self.assertEqual(self.client.post(url, headers=MODE, json={"prediction": p}).json(), {"valid": True})
        self.assertEqual(self.client.post(url, headers={"X-Analysis-Mode": "standard"}, json=body).status_code, 403)
        self.assertEqual(self.client.post(url, headers={**MODE, "X-Memory-Key": "invalid"}, json=body).status_code, 403)
        self.assertEqual(self.client.post(url, headers=MODE, json={**body, "notify": True}).status_code, 400)
        locked = {**p, "prediction_id": "registry-run:private"}
        self.assertEqual(self.client.post(url, headers=MODE, json={"prediction": locked}).status_code, 403)
        wrong = {**d, "unit": "private-unit"}
        preview = self.client.post(url, headers=MODE, json={**body, "evaluation_definition": wrong})
        self.assertEqual(preview.status_code, 400, preview.text)
        payload = self.payload(self.flow, prediction=p, evaluation_definition=wrong)
        actual = self.client.post(f"{BASE}/{self.flow['id']}/runs", headers=MODE, json=payload)
        self.assertEqual(actual.status_code, 400, actual.text)
        self.assertEqual(actual.json()["error"], preview.json()["error"])
        self.assertEqual(actual.json()["error"]["field"], "evaluation_definition.unit")
        self.assertNotIn("private-unit", preview.text)
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM tasks").fetchone(), before)
        self.assertFalse(self.outbox())

    def test_basis_time_boundaries_and_calendar_fields(self):
        p, d = inputs()
        generated = instant(p["generated_at"])
        tomorrow = generated + timedelta(days=1)
        url = "/api/workflows/predictions/validate"

        def check(predicted, basis, path=None):
            response = self.client.post(url, headers=MODE, json={"prediction": predicted, "evaluation_definition": basis})
            if path:
                self.assertEqual(response.status_code, 400, response.text)
                self.assertEqual(response.json()["error"]["field"], path, response.text)
            else:
                self.assertEqual(response.json(), {"valid": True})

        for key, value in [("value", 0), ("value", 366), ("value", True), ("unit", "weeks")]:
            check({**p, "horizon": {**p["horizon"], key: value}}, d, "prediction.horizon." + key)
        for key, value in [("target_at", p["generated_at"]), ("target_at", tomorrow.isoformat()),
                           ("target_at", "2031-02-30T00:00:00Z"), ("timezone", "invalid/zone"),
                           ("metric", " "), ("flat_tolerance", -1)]:
            check(p, {**d, key: value}, "evaluation_definition." + key)
        for key, value in [("value", False), ("source", " "), ("available_at", d["target_at"]),
                           ("observed_at", d["target_at"]), ("observed_at", "2026-04-01T02:00:00")]:
            check(p, {**d, "reference": {**d["reference"], key: value}}, "evaluation_definition.reference." + key)
        daily = {**p, "horizon": {"unit": "calendar_days", "value": 1}}
        basis = {**d, "timezone": "UTC", "target_at": tomorrow.isoformat()}
        check(daily, basis)
        check(daily, {**basis, "target_at": (tomorrow + timedelta(days=1)).isoformat()}, "evaluation_definition.target_at")
        trading = {**p, "horizon": {"unit": "trading_days", "value": 2}}
        days = [tomorrow.date().isoformat(), (tomorrow + timedelta(days=1)).date().isoformat()]
        calendar = {"source": "synthetic", "sessions": days}
        target = {**basis, "target_at": (tomorrow + timedelta(days=1)).isoformat(), "calendar": calendar}
        check(trading, target)
        for dates in [days[:1], days[::-1], [days[0]] * 2, ["2027-02-30", days[1]], [generated.date().isoformat(), days[1]]]:
            check(trading, {**target, "calendar": {**calendar, "sessions": dates}}, "evaluation_definition.calendar.sessions")
        check(trading, {**target, "target_at": tomorrow.isoformat()}, "evaluation_definition.target_at")
        check(trading, {**target, "calendar": {"sessions": days, "source": ""}}, "evaluation_definition.calendar.source")
        check(daily, {**basis, "calendar": calendar}, "prediction.horizon.unit")

    def test_empty_history_no_fabricated_values_and_invalid_basis_rejected(self):
        p, definition = inputs()
        payload = self.payload(self.flow, prediction=p, evaluation_definition={**definition, "unit": "USD"})
        response = self.client.post(f"{BASE}/{self.flow['id']}/runs", headers=MODE, json=payload)
        self.assertEqual(response.status_code, 400)
        self.tid = self.submit(self.flow, self.payload(self.flow, prediction=p))
        result = self.completed()
        self.assertFalse(result["analysis"]["facts"])
        self.assertTrue(any("未估算历史表现" in item for item in result["analysis"]["limitations"]))
        self.assertFalse(self.outbox())
