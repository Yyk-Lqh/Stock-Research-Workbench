"""Full professional prediction runs on a local console with synthetic data only."""
import json
import sqlite3
import unittest
import uuid
from contextlib import closing
from copy import deepcopy
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import model_service_fixture as models
import test_finance_tools as finance
import test_workflow_nodes as fixture
from mock_tool_review import review_context
from stock_predict_mailer.agent_service.adapters import MockContextAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError, instant
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive
from stock_predict_mailer.agent_service.forecast_contracts import forecast_id
from stock_predict_mailer.agent_service.reporting import render
from stock_predict_mailer.control import orchestrator, prediction_catalog
from test_forecast_tasks import completed, inputs
from test_prediction_review import ADDRESS
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import chain
from test_workflow_nodes import node
from test_workflow_prediction_paths import path

TOOLS = ("prediction_check", "facts_audit", "series_audit", "forecast_history", "forecast_performance", "mail_check")


class PredictionChainTests(unittest.TestCase):
    tearDown = fixture.VariableWorkflowTests.tearDown
    access = fixture.VariableWorkflowTests.access
    save = fixture.VariableWorkflowTests.save
    submit = fixture.VariableWorkflowTests.submit
    terminal = fixture.VariableWorkflowTests.terminal
    run_flow = fixture.VariableWorkflowTests.run_flow
    result = fixture.VariableWorkflowTests.result
    events = fixture.VariableWorkflowTests.events
    put_task = finance.FinanceToolTests.put_task
    archived = finance.FinanceToolTests.archived

    def setUp(self):
        fixture.VariableWorkflowTests.setUp(self)
        self.store = self.server.store
        self.engine = self.server.engine
        self.owner = self.engine.memory.owner(self.access())
        self.p, self.definition = inputs()
        self.cutoff = instant(self.p["generated_at"])
        self.local = self.cutoff.astimezone(ZoneInfo(self.definition["timezone"]))
        self.context = MockContextAdapter().fetch()
        self.context["facts"][0].update(observed_at=self.p["generated_at"], available_at=self.p["generated_at"])
        series = self.context["chart_data"]["series"]
        series["forecast"]["points"] = [{"at": self.definition["target_at"], "value": self.p["value"]}]
        settings = self.store.settings()
        settings["mail"].update(transport="file", recipient_allowlist=[ADDRESS], allow_synthetic=True)
        self.store.save_settings(settings)

    def system_request(self):
        service = self.f.mcp()
        review_context(self.store, service)
        settings = self.store.settings()
        self.binding = service["id"] + ":get_context"
        settings["agents"]["main"]["tools"] = [self.binding]
        self.store.save_settings(settings)
        cid = self.client.post("/api/conversations", headers=MODE, json={}).raise_for_status().json()["id"]
        return {"workflow": {"mode": "system", "key": uuid.uuid4().hex}, "conversation_id": cid,
                "prediction": self.p, "evaluation_definition": self.definition, "tools": [self.binding],
                "complexity": "complex", "reasoning_effort": "extreme", "notify": True, "recipients": [ADDRESS]}

    def system_submit(self, payload):
        response = self.client.post("/api/tasks", headers=MODE, json=payload)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()["id"]

    async def read_context(self, sid, name, arguments, *, before_call, **kwargs):
        before_call()
        return self.context

    def disclosures(self):
        for name, metadata in (
            ("published", {"published_at": self.local.isoformat(), "available_at": self.cutoff.isoformat()}),
            ("future", {"published_at": self.local.isoformat(),
                        "available_at": (self.cutoff + timedelta(microseconds=1)).isoformat()}),
            ("undated", {"available_date": self.local.date().isoformat()}),
        ):
            item = self.engine.knowledge.upload(self.owner, name + ".txt", f"DemoClause {name}".encode(), metadata)
            self.assertEqual(self.engine.knowledge.process_one(target=(self.owner, item["id"]))["status"], "ready")

    def test_invalid_prediction_inputs_report_safe_exact_paths_before_submission(self):
        payload = self.system_request()
        payload["context"] = {"schema_version": "1", "context_id": "demo", "subject": self.p["subject"],
                              "facts": self.context["facts"]}
        payload["chart_data"] = self.context["chart_data"]
        payload["chart_data"]["series"]["forecast"]["points"].append(
            {"at": (self.cutoff + timedelta(minutes=10)).isoformat(), "value": 109})
        with self.store.db() as con:
            before = con.execute("SELECT COUNT(*) FROM tasks").fetchone()
        for location, invalid in (
            ("prediction.synthetic", "false"), ("prediction.generated_at", "2026-02-30"),
            ("prediction.confidence", 1.1), ("prediction.value", False), ("prediction.value_unit", ""),
            ("prediction.metrics", {"private-bad-field": "invalid"}), ("context", []),
            ("context.facts.0.source", ""), ("context.facts.0.available_at", "not-a-time"),
            ("context.facts.0.value", False), ("chart_data.series.observed.source", None),
            ("chart_data.series.forecast.points.1.at", self.definition["target_at"]),
            ("chart_data.series.forecast.points.0.value", 0), ("chart_data.unit", "USD"),
            ("chart_data.series", {"private-bad-field": {}}),
        ):
            with self.subTest(path=location):
                request = deepcopy(payload)
                target = request
                *parts, key = location.split(".")
                for part in parts:
                    target = target[int(part)] if isinstance(target, list) else target[part]
                target[key] = invalid
                response = self.client.post("/api/tasks", headers=MODE, json=request)
                self.assertEqual(response.status_code, 400, response.text)
                error = response.json()["error"]
                self.assertEqual(error["code"], "INVALID_INPUT")
                self.assertEqual(error.get("field"), location, error)
                self.assertNotIn("private-bad-field", response.text)
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM tasks").fetchone(), before)

    def test_material_preflight_checks_the_cutoff_without_running_or_returning_values(self):
        url = "/api/workflows/predictions/validate"
        chart = self.context.pop("chart_data")
        fact = self.context["facts"][0]
        fact["value"] = "nonpublic-evidence"
        body = {"prediction": self.p, "evaluation_definition": self.definition, "context": self.context, "chart_data": chart}
        with (
            patch.object(ForecastArchive, "register", side_effect=AssertionError),
            patch.object(self.engine.models, "generate", side_effect=AssertionError),
            patch.object(self.engine.mcp, "call", side_effect=AssertionError),
            patch.object(self.engine, "notify_many", side_effect=AssertionError),
        ):
            accepted = self.client.post(url, headers=MODE, json=body).raise_for_status().json()
            data = accepted["material"]
            self.assertTrue(accepted["valid"] and data["has_definition"])
            self.assertEqual((data["facts"], data["sources"], data["latest_available_at"]), (1, 1, self.p["generated_at"]))
            self.assertEqual(data["series"], {"observed": 8, "backtest": 4, "forecast": 1})
            self.assertNotIn(fact["value"], str(data))
            fact["available_at"] = (self.cutoff + timedelta(microseconds=1)).isoformat()
            for request in (body, {**body, "evaluation_definition": None, "historical": True}):
                error = self.client.post(url, headers=MODE, json=request).json()["error"]
                self.assertEqual((error["code"], error["field"]), ("FORECAST_FUTURE_DATA", "context.facts.0.available_at"))
            body["evaluation_definition"] = None
            self.assertTrue(self.client.post(url, headers=MODE, json=body).json()["valid"])
            for forbidden in ({"notify": False}, {"tools": []}, {"historical": "false"}):
                self.assertEqual(self.client.post(url, headers=MODE, json={**body, **forbidden}).status_code, 400)
            self.assertEqual(self.client.post(url, headers={**MODE, "X-Memory-Key": "invalid"}, json=body).status_code, 403)
            self.assertEqual(self.client.post(url, headers={"X-Analysis-Mode": "standard"}, json=body).status_code, 403)
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM tasks").fetchone(), (0,))
        self.assertFalse((self.store.root / "analysis").exists())

    def test_system_prediction_replays_one_archive_one_report_and_one_simulated_delivery(self):
        self.disclosures()
        payload = dict(self.system_request(), knowledge_query="DemoClause", knowledge_to_model=True)
        generate = self.engine.models.generate
        requests = []

        async def roles(mid, role, data, settings, budget):
            if role == "main":
                requests.append(deepcopy(data))
            result = await generate(mid, role, data, settings, budget)
            if role == "main":
                result["evidence_ids"].append(data["source_material"]["results"][0]["citation_id"])
            if role == "prediction":
                result["conclusion_codes"] = ["MODEL_DOWN"]
            return result

        with (
            patch.object(self.engine.knowledge, "answer", wraps=self.engine.knowledge.answer) as knowledge,
            patch.object(self.engine.models, "generate", side_effect=roles) as model,
            patch.object(self.engine.mcp, "call", side_effect=self.read_context) as tool,
            patch.object(self.engine, "notify_many", wraps=self.engine.notify_many) as delivery,
            patch.object(orchestrator, "register_forecast", wraps=orchestrator.register_forecast) as register,
        ):
            tid = self.system_submit(payload)
            task = self.terminal(tid)
            self.assertEqual(task["status"]["state"], "completed", task["metadata"].get("error"))
            result = completed(task)
            analysis = result["analysis"]
            events = self.events(task)
            history = self.client.get(f"{BASE}/system/runs/{tid}", headers=MODE).raise_for_status().json()
            self.assertEqual(self.system_submit(payload), tid)
            report = self.client.get(f"/api/tasks/{tid}/report", headers=MODE).raise_for_status().text
            receipt = self.client.get(f"/api/tasks/{tid}/mail", headers=MODE).raise_for_status().json()
            self.assertEqual(self.events(task), events)
        register.assert_called_once()
        knowledge.assert_called_once()
        tool.assert_awaited_once()
        delivery.assert_awaited_once()
        self.assertEqual(tool.await_args.args, (*self.binding.split(":"), {"subject": self.p["subject"]}))
        self.assertCountEqual([call.args[1] for call in model.await_args_list], ["main", "prediction", "risk", "advice", "main"])
        self.assertEqual(history["report"], "analysis")
        self.assertEqual(completed(history["task"]), result)
        graph = task["metadata"]["workflow"]["graph"]
        steps = {n["data"]["actualKey"]: n["data"]["type"] for n in graph["nodes"]}
        self.assertEqual([steps[e["step"]] for e in events
                          if e["kind"] == "step" and e["status"] == "completed" and e["step"] in steps],
                         ["input", "validation", "forecast", "knowledge", "retrieval",
                          "analysis", "merge", "chart", "report", "delivery"])
        self.assertEqual([e["status"] for e in events if e["kind"] == "mail"], ["simulated"])
        delivery, = [e for e in events if e["kind"] == "node_result" and e["step"] == "mail"]
        self.assertEqual((delivery["status"], delivery["summary"]),
                         ("completed", {"mail_status": "simulated", "delivery_counts": {"simulated": 1}}))
        self.assertEqual([e["tool_counts"] for e in events if e["kind"] == "tool" and e["status"] == "completed"],
                         [{"argument_count": 1, "fact_count": 1, "point_count": 13}])
        archive = ForecastArchive(self.store.root)
        record = archive.show(forecast_id(self.p))["record"]
        self.assertEqual(archive.listing()["total"], 1)
        self.assertEqual({**analysis["forecast_evidence"], "prediction": analysis["prediction"]}, record)
        self.assertEqual(record["definition"]["target_at"], self.definition["target_at"])
        self.assertEqual([(e["created"], e["forecast_id"], e["forecast_record_id"]) for e in events if e["kind"] == "forecast"],
                         [(True, record["forecast_id"], record["integrity_id"])])
        materials = [e["summary"]["material"] for e in events if "material" in (e.get("summary") or {})]
        self.assertEqual(len(materials), 2)
        self.assertEqual(materials[0], materials[1])
        self.assertEqual((materials[0]["facts"], materials[0]["series"]), (0, {}))
        archived = next(e for e in events if e["kind"] == "forecast")
        self.assertEqual(archived["registered_at"], record["registered_at"])
        self.assertEqual(archived["generated_at"], self.p["generated_at"])
        self.assertEqual(archived["reference_available_at"], self.definition["reference"]["available_at"])
        for field in ("target_at", "timezone", "metric", "unit"):
            self.assertEqual(archived[field], self.definition[field])
        self.assertEqual(analysis["facts"], self.context["facts"])
        self.assertEqual(analysis["prediction"]["direction"], "up")
        self.assertEqual([(c["role"], c["code"]) for c in result["conflicts"]], [("prediction", "MODEL_DOWN")])
        self.assertEqual(analysis["status"], "degraded")
        evidence = analysis["knowledge_evidence"]
        citation = evidence["results"][0]["citation_id"]
        self.assertEqual(evidence["used_ids"], [citation])
        self.assertCountEqual([row["role"] for row in requests[1]["peer_results"]], ["main", "prediction", "risk", "advice"])
        for source in [result["knowledge"], evidence, *(request["source_material"] for request in requests)]:
            self.assertEqual((source["cutoff_at"], source["prior_day_only"]), (self.local.isoformat(), True))
            self.assertEqual([(hit["filename"], hit["citation_id"]) for hit in source["results"]], [("published.txt", citation)])
        original = Path(result["report_path"])
        self.assertEqual(original.read_text(encoding="utf8"), report)
        self.assertEqual(json.loads(original.with_name("analysis.json").read_text(encoding="utf8")), analysis)
        for marker in (citation, record["forecast_id"], self.local.isoformat(), "published.txt", "RESULT_CONFLICT"):
            self.assertIn(marker, report)
        for excluded in ("future.txt", "undated.txt"):
            self.assertNotIn(excluded, report)
        self.assertEqual(len(analysis["charts"]), 2)
        charts = [e["svg"] for e in events if e["kind"] == "chart"]
        self.assertEqual(len(charts), 2)
        self.assertTrue(all(chart in report for chart in charts))
        self.assertEqual(receipt, result["mail"])
        self.assertEqual((receipt["status"], receipt["attempts"]), ("simulated", 1))
        files = list((self.store.root / "sent").glob("*.eml"))
        self.assertEqual(len(files), 1)
        mail = BytesParser(policy=policy.default).parsebytes(files[0].read_bytes())
        self.assertEqual(str(mail["To"]), ADDRESS)
        self.assertIn("[MOCK]", mail["Subject"])
        html = mail.get_body(preferencelist=("html",)).get_content().replace("\r\n", "\n").strip()
        self.assertEqual(html, render(analysis, charts="cid")[1].strip())
        images = [part for part in mail.walk() if part.get_content_type() == "image/png"]
        self.assertEqual(len(images), 2)
        for image in images:
            self.assertIn("cid:" + image["Content-ID"].strip("<>"), html)

    def test_cutoff_annotation_alone_keeps_successful_retrieval_and_analysis_healthy(self):
        self.disclosures()
        payload = dict(self.system_request(), knowledge_query="DemoClause", knowledge_to_model=True)
        with patch.object(self.engine.mcp, "call", side_effect=self.read_context):
            task = self.terminal(self.system_submit(payload))
        analysis = completed(task)["analysis"]
        events = self.events(task)
        read = next(e for e in events if e.get("step") == "tools" and e["kind"] == "node_result")
        self.assertIn(self.local.isoformat(), " ".join(analysis["limitations"]))
        with self.subTest(receipt="retrieval"):
            self.assertEqual(read["status"], "completed")
        with self.subTest(receipt="report"):
            self.assertEqual(analysis["status"], "ok")
        with self.subTest(receipt="chart"):
            self.assertEqual([e.get("step") for e in events if e["kind"] == "chart"], ["charts", "charts"])

    def test_custom_knowledge_cutoff_is_information_but_missing_knowledge_degrades(self):
        self.disclosures()
        graph = path(node("fix", "forecast"), node("sources", "knowledge"),
                     node("writer", "analysis"), node("report", "report"))
        params = {"prediction": self.p, "evaluation_definition": self.definition, "knowledge_query": "DemoClause",
                  "knowledge_to_model": True}
        flow = self.save("核查可用时点", graph, inputs=dict.fromkeys(params, True))
        result = completed(self.run_flow(flow, "仅使用当时已公开的资料", **params))
        analysis = result["analysis"]
        self.assertIn(self.local.isoformat(), " ".join(analysis["limitations"]))
        self.assertEqual(analysis["status"], "ok")
        self.assertEqual([row["filename"] for row in analysis["knowledge_evidence"]["results"]], ["published.txt"])
        with patch.object(self.engine.knowledge, "answer", side_effect=ServiceError("NOT_FOUND", "模拟资料不可用")):
            degraded = completed(self.run_flow(flow, "复核资料状态", **params))
        self.assertEqual(degraded["analysis"]["status"], "degraded")
        self.assertIn("KNOWLEDGE_UNAVAILABLE", " ".join(degraded["analysis"]["limitations"]))
        self.assertNotIn("knowledge_evidence", degraded["analysis"])

    def test_six_registered_tools_read_only_authorized_evidence_and_replay_their_results(self):
        self.p["confidence"] = 0
        archive = ForecastArchive(self.store.root)
        earlier = self.archived(self.p, self.definition, 113, archive, suffix="earlier")
        self.put_task(self.owner, "owned", earlier, mode="professional")
        for tid, changes in (
            ("later", {"when": self.cutoff + timedelta(microseconds=1)}),
            ("foreign", {"owner": self.engine.memory.create_owner()["owner"]}),
            ("other-mode", {"mode": "standard"}),
        ):
            key = self.archived(self.p, self.definition, 112, archive, suffix=tid)
            self.put_task(tid=tid, key=key, **{"owner": self.owner, "mode": "professional", **changes})
        graph = path(*(node(name, "tool", tool=name, required=True) for name in TOOLS),
                     node("count", "database", query="archived", scope="subject", limit=1, include_fact=False),
                     node("main", "analysis"), node("report", "report"))
        saved = self.save("逐项复核预测证据", graph, inputs={"prediction": True, "context": False, "chart_data": False,
                                                    "notify": False, "recipients": False, "evaluation_definition": False})
        flow = self.client.get(f"{BASE}/{saved['id']}", headers=MODE).raise_for_status().json()
        self.assertEqual(flow["revision"], saved["revision"])
        series = self.context.pop("chart_data")
        payload = {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "复核已有事实与归档",
                   "parameters": {"prediction": self.p, "evaluation_definition": self.definition, "context": self.context,
                                  "chart_data": series, "notify": True, "recipients": [ADDRESS]}}
        with (
            patch.object(self.engine.models, "generate", wraps=self.engine.models.generate) as model,
            patch.object(self.engine, "notify_many", side_effect=AssertionError) as delivery,
        ):
            task = self.terminal(self.submit(flow, payload))
            self.assertEqual(task["status"]["state"], "completed", task["metadata"].get("error"))
            result = completed(task)
            events = self.events(task)
            summaries = {event["step"]: event["summary"] for event in events if event["kind"] == "node_result"}
            self.assertEqual(self.submit(flow, payload), task["id"])
            endpoint = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs/{task['id']}"
            trace = self.client.get(endpoint, headers=MODE).raise_for_status().json()["trace"]
            self.assertEqual(events, self.events(task))
        self.assertEqual([(row["id"], row["state"], row["calls"]) for row in trace if row["id"] in TOOLS],
                         [(name, "completed", 1) for name in TOOLS])
        for name in TOOLS:
            with self.subTest(tool=name):
                cfg = next(n["data"]["config"] for n in flow["graph"]["nodes"] if n["id"] == name)
                self.assertEqual(cfg, {"tool": name, "required": True})
                summary = summaries[name]
                self.assertEqual((summary["tool"], summary["ready"], summary["reason"]), (name, True, None))
        check = summaries["prediction_check"]
        for key in ("confidence", "model_version", "generated_at", "valid_until", "horizon", "synthetic"):
            self.assertEqual(check[key], self.p[key])
        facts = summaries["facts_audit"]
        self.assertEqual((facts["count"], facts["sources"], facts["latest_observation"]), (1, ["mock"], self.p["generated_at"]))
        audit = summaries["series_audit"]
        self.assertEqual(audit["unit"], series["unit"])
        self.assertEqual({row["kind"]: (row["source"], row["points"], row["first_at"], row["last_at"]) for row in audit["series"]},
                         {kind: (item["source"], len(item["points"]), item["points"][0]["at"], item["points"][-1]["at"])
                          for kind, item in series["series"].items()})
        history = summaries["forecast_history"]
        self.assertEqual([(row["task_id"], row["forecast_id"]) for row in history["rows"]], [("owned", earlier)])
        self.assertFalse(history["has_more"])
        performance = summaries["forecast_performance"]
        self.assertEqual((performance["archive_count"], performance["paired_count"], performance["as_of"]),
                         (1, 4, self.p["generated_at"]))
        self.assertEqual([row["forecast_id"] for row in performance["archives"]], [earlier])
        values = {row["id"].split(":")[-1]: row["value"] for row in performance["facts"]}
        self.assertEqual((values["mae"], values["baseline_mae"], values["paired_mae"]), (3, 13, .05))
        expected = self.context["facts"] + performance["facts"]
        model.assert_awaited_once()
        self.assertEqual(model.await_args.args[2]["facts"], expected)
        self.assertEqual(result["analysis"]["facts"], expected)
        self.assertEqual((summaries["count"]["row_count"], summaries["count"]["has_more"]), (1, True))
        self.assertEqual([row["task_id"] for row in summaries["count"]["rows"]], ["later"])
        mail = summaries["mail_check"]
        self.assertEqual((mail["transport"], mail["recipients"], mail["authorized"], mail["synthetic_allowed"]),
                         ("file", 1, 1, True))
        self.assertNotIn(ADDRESS, str(mail))
        delivery.assert_not_called()
        self.assertIsNone(result["mail"])
        self.assertFalse((self.store.root / "sent").exists())

    def test_required_tools_identify_missing_business_inputs_before_analysis(self):
        with patch.object(self.engine.models, "generate", side_effect=AssertionError) as model:
            for name in TOOLS:
                with self.subTest(tool=name):
                    graph = path(node("inspect", "tool", tool=name, required=True),
                                 node("main", "analysis"), node("report", "report"))
                    flow = self.save("缺少资料 " + name, graph)
                    task = self.run_flow(flow, "检查必要资料", prediction=self.p)
                    self.assertEqual(task["status"]["state"], "failed")
                    self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_TOOL_NOT_READY")
                    events = self.events(task)
                    self.assertEqual([row["step"] for row in events if row["kind"] == "step" and row["status"] == "failed"],
                                     ["inspect"])
                    self.assertFalse(task["artifacts"])
        model.assert_not_called()
        self.assertFalse((self.store.root / "analysis").exists())
        self.assertFalse((self.store.root / "sent").exists())

    def test_late_retrieval_preserves_the_archive_and_stops_before_analysis_or_mail(self):
        self.context["facts"][0].update(available_at=(self.cutoff + timedelta(microseconds=1)).isoformat(),
                                        value="future-observation-omitted")
        payload = self.system_request()
        with (
            patch.object(self.engine.mcp, "call", side_effect=self.read_context) as tool,
            patch.object(self.engine.models, "generate", side_effect=AssertionError) as model,
            patch.object(self.engine, "notify_many", side_effect=AssertionError) as delivery,
        ):
            task = self.terminal(self.system_submit(payload))
            self.assertEqual(self.system_submit(payload), task["id"])
        tool.assert_awaited_once()
        model.assert_not_called()
        delivery.assert_not_called()
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "FORECAST_FUTURE_DATA")
        self.assertEqual(task["metadata"]["error"]["field"], "context.facts.0.available_at")
        events = self.events(task)
        self.assertEqual([event["step"] for event in events if event["kind"] == "step" and event["status"] == "failed"],
                         ["tools"])
        self.assertEqual([e["forecast_id"] for e in events if e["kind"] == "forecast"], [forecast_id(self.p)])
        self.assertNotIn("future-observation-omitted", str(events))
        self.assertFalse(task["artifacts"])
        self.assertFalse((self.store.root / "sent").exists())
        self.assertFalse((self.store.root / "analysis").exists())

    def test_local_database_counts_empty_and_limited_rows_without_exporting_records(self):
        database = self.store.root / "example.sqlite"
        with closing(sqlite3.connect(database)) as con:
            con.execute("CREATE TABLE price(symbol TEXT, private TEXT)")
            con.executemany("INSERT INTO price VALUES (?, ?)", [("demo.sz", "omitted-row-content")] * 2)
            con.commit()
        original = database.read_bytes()
        config = {"source": "sqlite", "path": str(database), "table": "price", "symbol_column": "symbol",
                  "limit": 1, "include_fact": True}
        graph = path(node("lookup", "database", **config), node("main", "analysis"), node("report", "report"))
        flow = self.save("核查行情库", graph)
        for symbol, expected in (("EMPTY.SZ", 0), ("DEMO.SZ", 1)):
            with self.subTest(symbol=symbol):
                task = self.run_flow(flow, "核查记录", prediction={**self.p, "subject": symbol})
                analysis = completed(task)["analysis"]
                self.assertNotIn(database.name, str(task))
                self.assertIn(database.name, str(self.store.task(task["id"])["metadata"]["workflow"]))
                self.assertNotIn(database.name, self.client.get("/api/tasks", headers=MODE).raise_for_status().text)
                row = next(e["summary"] for e in self.events(task) if e["kind"] == "node_result" and e["step"] == "lookup")
                self.assertEqual((row["row_count"], row["has_more"]), (expected, bool(expected)))
                self.assertEqual([f["value"] for f in analysis["facts"]], [expected])
                for marker in (database.name, "omitted-row-content"):
                    self.assertNotIn(marker, str(row))
                    self.assertNotIn(marker, str(analysis))
        graph["nodes"][2]["data"]["config"]["query"] = "SELECT private FROM price"
        spec = {"mode": "custom", "graph": graph, "key": uuid.uuid4().hex}
        denied = self.client.post("/api/tasks", headers=MODE, json={"workflow": spec, "prediction": self.p})
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()["error"]["code"], "INVALID_WORKFLOW")
        self.assertEqual(denied.json()["error"]["issues"][0]["field"], "source")
        self.assertEqual(database.read_bytes(), original)

    @unittest.skipIf(prediction_catalog.dependencies(), "需要本地训练依赖")
    def test_disabled_training_version_blocks_new_runs_and_keeps_original_score(self):
        config = models.train_fixture(self.store.root)
        models.grant_fixture_snapshot(self.store.root, self.owner, config["snapshot"])
        prediction_catalog.enable(self.store, self.owner, config["version"], {"enabled": True})
        version = next(item for item in prediction_catalog.entries(self.store, self.owner)["items"]
                       if item["version"] == config["version"])
        self.assertTrue(version["available"])
        self.assertEqual(version["horizon"], config["horizon"])
        self.assertIn(config["subject"], version["universe"])
        self.assertTrue(version["features"])
        self.assertTrue(version["timezone"])
        self.assertLess(version["train_label_end"], config["cutoff"])
        graph = chain(node("start", "input", fields=[]), node("score", "trained_prediction", **config),
                      node("out", "output", format="json", source="score.score"))
        flow = self.save("本地评分", graph)
        task = self.run_flow(flow, "")
        score = self.result(task)
        source = next(row for row in self.events(task) if row["kind"] == "trained_prediction")
        self.assertIsInstance(score, float)
        self.assertTrue(source["synthetic"])
        self.assertFalse(source["training_performed"])
        self.assertEqual((source["snapshot"], source["model_version"], source["data_date"]),
                         (config["snapshot"], config["version"], config["cutoff"]))
        with patch.object(prediction_catalog, "run", side_effect=AssertionError) as predict:
            for field, value, code in (
                ("cutoff", "2099-12-31", "INVALID_INPUT"), ("subject", "NOT_IN_UNIVERSE", "INVALID_INPUT"),
                ("horizon", 999, "INVALID_INPUT"), ("snapshot", "a" * 64, "FORBIDDEN"),
            ):
                with self.subTest(field=field):
                    graph["nodes"][1]["data"]["config"] = {**config, field: value}
                    spec = {"mode": "custom", "graph": graph, "key": uuid.uuid4().hex}
                    reply = self.client.post("/api/tasks", headers=MODE, json={"workflow": spec, "message": "", "parameters": {}})
                    self.assertEqual(reply.status_code, 403 if code == "FORBIDDEN" else 400)
                    issue = reply.json()["error"]["issues"][0]
                    self.assertEqual((issue["code"], issue["node"], issue["field"]), (code, "score", field))
            prediction_catalog.enable(self.store, self.owner, config["version"], {"enabled": False})
            base = f"{BASE}/{flow['id']}/runs"
            retry = {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": {}}
            denied = self.client.post(base, headers=MODE, json=retry)
            self.assertEqual(denied.status_code, 400)
            issue = denied.json()["error"]["issues"][0]
            self.assertEqual((issue["code"], issue["node"], issue["field"]), ("MODEL_NOT_READY", "score", "version"))
            receipt = self.client.get(f"{base}/{task['id']}", headers=MODE).raise_for_status().json()
            self.assertEqual(self.result(receipt["task"]), score)
        predict.assert_not_called()
