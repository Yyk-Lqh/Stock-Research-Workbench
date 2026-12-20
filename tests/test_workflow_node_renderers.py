"""Professional prediction renderers on a local console with synthetic data and file transport."""
import json
import unittest
import uuid
from copy import deepcopy
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from html import escape
from pathlib import Path
from unittest.mock import patch

import test_prediction_review as reviews
import test_workflow_extended_nodes as extended
import test_workflow_node_prediction_chain as prediction
from stock_predict_mailer.agent_service.agent_review import INSUFFICIENT_NOTE, RISK_TEXT
from stock_predict_mailer.agent_service.contracts import ServiceError, instant
from stock_predict_mailer.agent_service.mail import MailService
from stock_predict_mailer.agent_service.png import chart_png
from stock_predict_mailer.control import workflow_runtime
from stock_predict_mailer.core import digest
from stock_predict_mailer.plugins import registry
from test_forecast_tasks import completed
from test_prediction_review import ADDRESS
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import node
from test_workflow_prediction_paths import path

VARIANTS = (
    ("report_html", "chart_line", "预测分析报告"),
    ("report_dashboard", "chart_bar", "分析概览"),
    ("report_evidence", "chart_line", "来源核对"),
)


class PredictionRendererTests(unittest.TestCase):
    setUp = prediction.PredictionChainTests.setUp
    tearDown = prediction.PredictionChainTests.tearDown
    access = prediction.PredictionChainTests.access
    save = prediction.PredictionChainTests.save
    submit = prediction.PredictionChainTests.submit
    terminal = prediction.PredictionChainTests.terminal
    run_flow = prediction.PredictionChainTests.run_flow
    events = prediction.PredictionChainTests.events
    system_submit = prediction.PredictionChainTests.system_submit
    system_request = prediction.PredictionChainTests.system_request
    await_review = reviews.PredictionReviewTests.await_review
    respond = reviews.PredictionReviewTests.respond
    review = reviews.PredictionReviewTests.review
    outbox = reviews.PredictionReviewTests.outbox
    waiting = extended.ExtendedWorkflowTests.waiting

    def read(self, url):
        return self.client.get(url, headers=MODE).raise_for_status()

    def check_artifacts(self, result, events, report, chart, title, series):
        analysis, receipt = result["analysis"], result["mail"]
        folder = Path(result["report_path"]).parent
        self.assertTrue(folder.resolve().is_relative_to((self.store.root / "analysis" / analysis["analysis_id"]).resolve()))
        original = (folder / "report.html").read_bytes()
        self.assertEqual(result["report_sha256"], digest(original))
        self.assertEqual(json.loads((folder / "analysis.json").read_bytes()), analysis)
        plugins = json.loads((folder / "renderers.json").read_bytes())["renderers"]
        self.assertIn({"format": "html", **registry.identity(report)}, plugins)
        page = original.decode()
        self.assertIn(f"<title>{title}</title>", page)
        self.assertEqual(analysis["facts"], self.context["facts"])
        self.assertEqual(analysis["inferences"][0]["evidence_ids"], ["prediction:" + self.p["prediction_id"]])
        self.assertIn("未提供置信度", " ".join(analysis["limitations"]))
        self.assertEqual((receipt["status"], receipt["attempts"]), ("simulated", 1))
        message = (self.store.root / "sent" / (receipt["id"] + ".eml")).read_bytes()
        mail = BytesParser(policy=policy.default).parsebytes(message)
        self.assertIn("[MOCK]", mail["Subject"])
        self.assertEqual(str(mail["To"]), ADDRESS)
        body = mail.get_body(preferencelist=("html",)).get_content()
        fact = self.context["facts"][0]
        for text in (page, body):
            for marker in ("Agent 推断", "风险提示", "不确定性与限制", "[" + fact["id"] + "]", fact["source"],
                           fact["observed_at"], "prediction:" + self.p["prediction_id"],
                           *analysis["risks"], *analysis["limitations"], *analysis["recommendations"]):
                self.assertIn(escape(marker), text)
            self.assertNotIn(fact["source"], text)
            self.assertIn("上游预测区间", text)
        charts = analysis["charts"]
        self.assertEqual(charts[0]["series"], {kind: series[kind] for kind in ("observed", "forecast")})
        self.assertEqual(charts[1]["series"]["backtest"], series["backtest"])
        self.assertIn("平均绝对误差 0.05 CNY", charts[1]["caption"])
        images = {part["Content-ID"].strip("<>"): part.get_payload(decode=True)
                  for part in mail.walk() if part.get_content_type() == "image/png"}
        self.assertEqual(len(images), 2)
        previews = [e for e in events if e["kind"] == "chart"]
        receipt, = [e["summary"] for e in events if e["kind"] == "node_result" and e["step"] == "publish"]
        self.assertEqual((receipt["report_bytes"], receipt["report_sha256"]), (len(original), digest(original)))
        self.assertEqual(receipt["sections"], {k: len(analysis[k]) for k in
                                              ("facts", "inferences", "risks", "limitations", "recommendations", "charts")})
        self.assertNotIn("report_path", receipt)
        self.assertEqual([(e["step"], e["tool"]) for e in events if e["kind"] == "plugin" and e["status"] == "completed"],
                         [("plot", chart), ("plot", chart), ("publish", report)])
        for index, (figure, event) in enumerate(zip(charts, previews, strict=True)):
            self.assertEqual((figure["renderer"], figure["unit"], event["step"]), (chart, "CNY", "plot"))
            self.assertEqual(event["caption"], figure["caption"])
            self.assertEqual((event["figure"]["renderer"], event["figure"]["unit"]), (chart, "CNY"))
            self.assertEqual(event["figure"]["series"], {
                kind: {"source": row["source"], "points": len(row["points"]),
                       "first_at": row["points"][0]["at"], "last_at": row["points"][-1]["at"]}
                for kind, row in figure["series"].items()})
            self.assertIn(event["svg"], page)
            self.assertIn(figure["caption"], body)
            cid = f"chart-{index}@stock-predict-mailer.local"
            self.assertIn(f'cid:{cid}', body)
            self.assertTrue(images[cid] == chart_png(figure), "邮件图片与同一份图表数据不符")
        return original, message

    def test_report_revisions_reopen_original_artifacts_without_rerunning_plugins_or_mail(self):
        chart_data = self.context.pop("chart_data")
        self.context["facts"][0]["source"] = "本地<行情>&合成"
        series = chart_data["series"]
        series["forecast"]["points"][0].update(lower=100, upper=120)
        submitted = deepcopy(chart_data)
        submitted["series"]["observed"]["points"].reverse()
        target = submitted["series"]["forecast"]["points"][0]
        target["at"] = instant(target["at"]).astimezone(self.local.tzinfo).isoformat()
        params = {"prediction": self.p, "context": self.context, "chart_data": submitted,
                  "notify": True, "recipients": [ADDRESS]}
        inputs = {name: name == "prediction" for name in params}
        versions, flow = [], None
        with (
            patch.object(self.engine.models, "generate", wraps=self.engine.models.generate) as model,
            patch.object(workflow_runtime, "save_report", wraps=workflow_runtime.save_report) as save_report,
            patch.object(self.engine, "notify_many", wraps=self.engine.notify_many) as delivery,
        ):
            for report, chart, title in VARIANTS:
                graph = path(node("writer", "analysis"), node("plot", "chart", renderer=chart),
                             node("publish", "report", renderer=report), node("post", "delivery"))
                if flow is None:
                    flow = self.save("合成报告回放", graph, inputs=inputs)
                else:
                    body = {"name": flow["name"], "base_revision": flow["revision"], "graph": graph, "inputs": inputs}
                    flow = self.client.put(f"{BASE}/{flow['id']}", headers=MODE, json=body).raise_for_status().json()
                payload = {"revision": flow["revision"], "key": uuid.uuid4().hex,
                           "message": "核对原件及图表", "parameters": params}
                task = self.terminal(self.submit(flow, payload))
                result, events = completed(task), self.events(task)
                self.assertEqual(self.submit(flow, payload), task["id"])
                original, message = self.check_artifacts(result, events, report, chart, title, series)
                versions.append((flow["revision"], task, events, original, message))
            self.assertEqual(len({record[0] for record in versions}), 3)
            for revision, task, events, original, message in versions:
                result = completed(task)
                tid, report = task["id"], result["analysis"]["report_renderer"]
                base = f"{BASE}/{flow['id']}"
                url = f"/api/tasks/{tid}"
                with self.subTest(renderer=report):
                    history = self.read(f"{base}/runs/{tid}").json()
                    self.assertEqual((history["version"], completed(history["task"])), (revision, result))
                    trace = self.read(f"{base}/revisions/{revision}/runs/{tid}").json()["trace"]
                    self.assertEqual({e["id"]: e["calls"] for e in trace if e["id"] in ("plot", "publish", "post")},
                                     {"plot": 2, "publish": 1, "post": 1})
                    self.assertEqual(self.read(url + "/analysis").json(), result["analysis"])
                    self.assertEqual(self.read(url + "/mail").json(), result["mail"])
                    renderer = registry.resolve(report, "report_renderer")
                    with patch.object(renderer, "render", return_value=b"new renderer") as changed:
                        download = self.read(url + "/report")
                        self.assertEqual(download.headers["X-Report-Source"], "original")
                        self.assertEqual(download.content, original)
                    changed.assert_not_called()
                    self.assertEqual(self.events(task), events)
                    self.assertEqual((self.store.root / "sent" / (result["mail"]["id"] + ".eml")).read_bytes(), message)
        self.assertEqual((model.await_count, save_report.call_count, delivery.await_count), (3, 3, 3))
        self.assertEqual(len(list((self.store.root / "sent").glob("*.eml"))), 3)

    def test_role_review_keeps_disagreement_failed_evidence_and_uncertainty_out_of_facts(self):
        self.context.pop("chart_data")
        reference = "prediction:" + self.p["prediction_id"]
        fact_id = self.context["facts"][0]["id"]
        generate, peers = self.engine.models.generate, []

        async def opinions(mid, role, data, settings, budget):
            raw = await generate(mid, role, data, settings, budget)
            if role == "prediction":
                raw["conclusion_codes"] = ["MODEL_DOWN"]
            elif role == "risk":
                raw["evidence_ids"] = ["unverified-fact"]
            elif role == "advice":
                raw["conclusion_codes"] = ["INSUFFICIENT"]
            elif "peer_results" in data:
                peers.append(deepcopy(data["peer_results"]))
                raw.update(conclusion_codes=["MODEL_UP", "MARKET_RISK"], evidence_ids=[reference, fact_id])
            return raw

        for complexity, calls in (("simple", 1), ("complex", 5)):
            payload = {"workflow": {"mode": "system", "key": uuid.uuid4().hex}, "prediction": self.p,
                       "context": self.context, "complexity": complexity, "reasoning_effort": "extreme"}
            with patch.object(self.engine.models, "generate", side_effect=opinions) as model:
                task = self.terminal(self.system_submit(payload))
            self.assertEqual(model.await_count, calls)
            result = completed(task)
            analysis = result["analysis"]
            report = self.read(f"/api/tasks/{task['id']}/report").text
            self.assertEqual(analysis["facts"], self.context["facts"])
            self.assertEqual([(row["code"], row["evidence_ids"]) for row in analysis["inferences"]], [("MODEL_UP", [reference])])
            self.assertNotIn("unverified-fact", report)
            self.assertNotIn("unverified-fact", str(analysis))
            if complexity == "simple":
                self.assertEqual((result["children"], result["conflicts"], peers, analysis["status"]), ([], [], [], "ok"))
                self.assertNotIn("agent_review", analysis)
                self.assertNotIn("RESULT_CONFLICT", report)
                self.assertNotIn("角色复核与取舍", report)
                continue
            self.assertEqual(analysis["status"], "degraded")
            self.assertEqual(len(peers), 1)
            self.assertCountEqual([item["role"] for item in peers[0]], ["main", "prediction", "advice"])
            review = analysis["agent_review"]
            entries = {row["step"]: row for row in review["entries"]}
            self.assertEqual(entries["risk"], {"step": "risk", "status": "degraded", "error": "INVALID_AGENT_RESULT"})
            checks = {row["code"]: row for row in review["checks"]}
            self.assertEqual(checks["MODEL_UP"]["shared_evidence_ids"], [reference])
            self.assertEqual(checks["MODEL_DOWN"]["reason"], "direction_conflict")
            self.assertEqual(checks["INSUFFICIENT"]["status"], "limited")
            self.assertEqual(checks["MARKET_RISK"]["steps"], ["merge"])
            self.assertIn(RISK_TEXT["MARKET_RISK"], analysis["risks"])
            self.assertIn(INSUFFICIENT_NOTE, analysis["limitations"])
            conflicts = [e["step"] for e in self.events(task)
                         if e["kind"] == "adjustment" and "RESULT_CONFLICT" in e["label"]]
            self.assertEqual(conflicts, ["merge"])
            for marker in ("角色复核与取舍", "风险复核", "INVALID_AGENT_RESULT", "预测复核 · MODEL_DOWN", "排除，与上游方向冲突",
                           "建议复核 · INSUFFICIENT", "资料不足，列入限制", "汇总 · MARKET_RISK", "重复引用 " + reference,
                           fact_id, "RESULT_CONFLICT", RISK_TEXT["MARKET_RISK"], INSUFFICIENT_NOTE):
                self.assertIn(marker, report)

    def test_custom_merge_attributes_its_conflict_to_the_actual_node(self):
        flow = self.save("汇总取舍", path(node("writer", "analysis"), node("combine", "merge"), node("publish", "report")))
        generate, sources = self.engine.models.generate, []
        conflicting_step = "combine"

        async def contrary(mid, role, data, settings, budget):
            raw = await generate(mid, role, data, settings, budget)
            if "peer_results" in data:
                sources.extend(deepcopy(data["peer_results"]))
            step = "combine" if "peer_results" in data else "writer"
            if step == conflicting_step:
                raw["conclusion_codes"] = ["MODEL_DOWN"]
            return raw

        with patch.object(self.engine.models, "generate", side_effect=contrary):
            task = self.run_flow(flow, "复核主分析", prediction=self.p)
        result = completed(task)
        self.assertEqual([(item["role"], item["conclusions"]) for item in sources], [("main", ["MODEL_UP"])])
        self.assertEqual(result["children"], [])
        self.assertEqual([item["code"] for item in result["conflicts"]], ["MODEL_DOWN"])
        analysis = result["analysis"]
        self.assertEqual(analysis["status"], "degraded")
        self.assertEqual(analysis["facts"], [])
        self.assertEqual(analysis["inferences"][0]["code"], "MODEL_UP")
        self.assertIn("RESULT_CONFLICT", self.read(f"/api/tasks/{task['id']}/report").text)
        events = self.events(task)
        self.assertEqual([e["step"] for e in events if e["kind"] == "adjustment" and "RESULT_CONFLICT" in e["label"]], ["combine"])
        states = {e["step"]: e["status"] for e in events if e["kind"] == "node_result"}
        self.assertEqual((states["writer"], states["combine"], states["publish"]), ("completed", "degraded", "completed"))

        conflicting_step = "writer"
        sources.clear()
        with patch.object(self.engine.models, "generate", side_effect=contrary):
            upstream = self.run_flow(flow, "复核上游已排除的判断", prediction=self.p)
        result = completed(upstream)
        self.assertEqual([item["conclusions"] for item in sources], [["MODEL_DOWN"]])
        self.assertEqual(result["analysis"]["inferences"][0]["code"], "MODEL_UP")
        self.assertEqual([item["code"] for item in result["conflicts"]], ["MODEL_DOWN"])
        self.assertEqual(sum("RESULT_CONFLICT" in item for item in result["analysis"]["limitations"]), 1)
        self.assertEqual(self.read(f"/api/tasks/{upstream['id']}/report").text.count("RESULT_CONFLICT"), 1)

    def test_identical_peer_opinions_retain_their_nodes_and_share_one_source(self):
        graph = path(node("writer", "analysis"), node("left", "merge"), node("combine", "merge"), node("publish", "report"))
        graph["nodes"].append(node("right", "merge"))
        graph["edges"].extend([{"source": "writer", "target": "right"}, {"source": "right", "target": "combine"}])
        flow = self.save("相同观点来自不同节点", graph)
        generate, peers = self.engine.models.generate, []

        async def same(mid, role, data, settings, budget):
            if "peer_results" in data:
                peers.append(deepcopy(data["peer_results"]))
            return await generate(mid, role, data, settings, budget)

        with patch.object(self.engine.models, "generate", side_effect=same):
            task = self.run_flow(flow, "汇合共享祖先", prediction=self.p)
        self.assertEqual(completed(task)["analysis"]["facts"], [])
        self.assertEqual([len(group) for group in peers], [1, 1, 3])
        receipts = {e["step"]: e for e in self.events(task) if e["kind"] == "workflow_merge"}
        self.assertEqual(set(receipts), {"left", "right", "combine"})
        review = receipts["combine"]
        self.assertEqual([item["step"] for item in review["entries"]], ["writer", "left", "right", "combine"])
        check, = review["checks"]
        self.assertEqual((check["status"], check["steps"]), ("included", ["writer", "left", "right", "combine"]))
        reference = ["prediction:" + self.p["prediction_id"]]
        self.assertEqual((check["evidence_ids"], check["shared_evidence_ids"]), (reference, reference))
        self.assertNotIn("model_binding", str(review))

    def test_custom_merge_requires_prediction_evidence_and_marks_incomplete_inputs(self):
        graph = path(node("writer", "analysis"), node("final", "merge"), node("publish", "report"))
        graph["nodes"][2]["data"]["failurePolicy"] = "degrade"
        flow = self.save("资料不足和错误引证", graph, inputs={"prediction": True, "context": True})
        self.context.pop("chart_data")
        fact = self.context["facts"][0]
        generate = self.engine.models.generate

        async def insufficient(mid, role, data, settings, budget):
            if "peer_results" not in data:
                raise ServiceError("CALL_TIMEOUT", "private-timeout-detail")
            raw = await generate(mid, role, data, settings, budget)
            raw.update(conclusion_codes=["MODEL_UP", "INSUFFICIENT"], evidence_ids=[fact["id"]])
            return raw

        with patch.object(self.engine.models, "generate", side_effect=insufficient):
            task = self.run_flow(flow, "仅引用行情事实", prediction=self.p, context=self.context)
        result = completed(task)
        self.assertEqual(result["analysis"]["facts"], [fact])
        conflict, = result["conflicts"]
        self.assertEqual((conflict["step"], conflict["role"], conflict["reason"]), ("final", "main", "未引用上游预测"))
        self.assertIn(INSUFFICIENT_NOTE, result["analysis"]["limitations"])
        rows = self.events(task)
        review, = [row for row in rows if row["kind"] == "workflow_merge"]
        self.assertEqual(review["entries"][0], {"step": "writer", "status": "degraded", "error": "CALL_TIMEOUT"})
        self.assertEqual([(row["status"], row["reason"]) for row in review["checks"]],
                         [("excluded", "missing_prediction"), ("limited", "insufficient_evidence")])
        self.assertNotIn("private-timeout-detail", str(review))
        self.assertEqual(next(e["status"] for e in rows if e["kind"] == "node_result" and e["step"] == "final"), "degraded")

    def test_charts_describe_only_present_series_and_never_invent_missing_points(self):
        flow = self.save("核实序列", path(node("writer", "analysis"), node("plot", "chart", renderer="chart_bar"),
                                      node("publish", "report", renderer="report_evidence")))
        data = self.context["chart_data"]["series"]
        for kind, present, absent in (("observed", "观测", "预测"), ("forecast", "预测", "观测")):
            with self.subTest(series=kind):
                series = {kind: deepcopy(data[kind])}
                if kind == "forecast":
                    series[kind]["points"].insert(0, {"at": (self.cutoff + timedelta(minutes=30)).isoformat(), "value": 105})
                task = self.run_flow(flow, "只使用已有点", prediction=self.p, chart_data={"unit": "CNY", "series": series})
                figure, = completed(task)["analysis"]["charts"]
                self.assertEqual(figure["series"], series)
                preview, = [e for e in self.events(task) if e["kind"] == "chart"]
                self.assertIn(preview["svg"], self.read(f"/api/tasks/{task['id']}/report").text)
                self.assertIn(present, figure["title"])
                self.assertNotIn(absent, figure["title"])
                self.assertIn(present, preview["caption"])
                self.assertNotIn(absent, preview["caption"])
        single = {"unit": "CNY", "series": {"forecast": data["forecast"]}}
        for chart_data, reason in ((None, "缺少 chart_data"), (single, "至少需要两个")):
            with self.subTest(missing=reason):
                task = self.run_flow(flow, "不补造缺失点", prediction=self.p, chart_data=chart_data)
                result, events = completed(task), self.events(task)
                self.assertFalse(result["analysis"].get("charts"))
                self.assertFalse([e for e in events if e["kind"] == "chart" or e.get("transport") == "chart"])
                receipt = next(e for e in events if e["kind"] == "node_result" and e["step"] == "plot")
                self.assertEqual(receipt["summary"]["charts"], 0)
                self.assertIn("暂无可绘制", receipt["reason"])
                page = self.read(f"/api/tasks/{task['id']}/report").text
                self.assertIn(reason, page)
                self.assertNotIn("<figure>", page)
                self.assertNotIn("<svg", page)
                self.assertIn("没有可展示的客观事实", page)

    def test_invalid_time_unit_and_interval_are_rejected_before_model_or_mail(self):
        graph = path(node("writer", "analysis"), node("plot", "chart"), node("publish", "report"), node("post", "delivery"))
        flow = self.save("拒绝不合规图表", graph, inputs={"prediction": True, "chart_data": True, "notify": True, "recipients": True})
        with (
            patch.object(self.engine.models, "generate", side_effect=AssertionError) as model,
            patch.object(self.engine, "notify_many", side_effect=AssertionError) as delivery,
        ):
            for kind, updates in (("observed", {"at": self.definition["target_at"]}),
                                  ("forecast", {"at": self.p["generated_at"]}),
                                  ("forecast", {"lower": 120, "upper": 130}),
                                  ("backtest", {"issued_at": self.p["generated_at"]}),
                                  ("unit", {"unit": "USD"})):
                with self.subTest(kind=kind, field=next(iter(updates))):
                    data = deepcopy(self.context["chart_data"])
                    target = data if kind == "unit" else data["series"][kind]["points"][0]
                    target.update(updates)
                    payload = {"key": uuid.uuid4().hex, "revision": flow["revision"], "message": "核对异常输入",
                               "parameters": {"prediction": self.p, "chart_data": data, "notify": True, "recipients": [ADDRESS]}}
                    response = self.client.post(f"{BASE}/{flow['id']}/runs", headers=MODE, json=payload)
                    self.assertEqual(response.status_code, 400, response.text)
                    self.assertEqual(response.json()["error"]["code"], "INVALID_INPUT")
                    field = "chart_data.unit" if kind == "unit" else f"chart_data.series.{kind}.points.0.{next(iter(updates))}"
                    self.assertEqual(response.json()["error"]["field"], field)
            model.assert_not_called()
            delivery.assert_not_called()
        self.assertEqual(self.read(f"{BASE}/{flow['id']}/runs").json()["items"], [])
        self.assertFalse((self.store.root / "analysis").exists())

    def test_returned_points_distinguish_new_series_preserved_input_and_different_units(self):
        self.system_request()
        graph = path(node("collect", "retrieval", binding=self.binding), node("writer", "analysis"), node("plot", "chart"),
                     node("publish", "report"))
        flow = self.save("上下文合并", graph, inputs={"prediction": True, "chart_data": True})
        received = self.context["chart_data"]["series"]
        initial = deepcopy(received["observed"])
        initial["source"] = "本轮输入优先"
        initial["points"][0]["value"] = 0
        for unit in ("CNY", "USD"):
            with self.subTest(unit=unit), patch.object(self.engine.mcp, "call", return_value=deepcopy(self.context)):
                task = self.run_flow(flow, "核对已有序列", prediction=self.p,
                                     chart_data={"unit": unit, "series": {"observed": initial}})
                result = completed(task)
                event, = [e for e in self.events(task) if e["kind"] == "tool" and e["status"] == "completed"]
                self.assertEqual(event["series_use"], {
                    name: {"points": len(row["points"]), "status": "unit_mismatch" if unit == "USD" else
                           "kept_input" if name == "observed" else "added"} for name, row in received.items()})
                trend = result["analysis"]["charts"][0]
                self.assertEqual(trend["series"]["observed"], initial)
                self.assertEqual("forecast" in trend["series"], unit == "CNY")
                self.assertEqual(result["analysis"]["facts"], self.context["facts"])

    def test_context_timeout_retries_only_within_policy_and_never_invents_facts(self):
        self.system_request()
        for outcome in ("recover", "degrade", "stop"):
            with self.subTest(outcome=outcome):
                config = {} if outcome == "stop" else {"binding": self.binding}
                retrieve = node("collect", "retrieval", **config)
                retrieve["data"]["failurePolicy"] = "stop" if outcome == "stop" else "degrade"
                flow = self.save("上下文 " + outcome, path(retrieve, node("writer", "analysis"), node("plot", "chart"),
                                                         node("publish", "report")))
                attempts = []

                async def fetch(sid, name, arguments, *, before_call, history=attempts, mode=outcome, **kwargs):
                    before_call()
                    history.append((sid, name, arguments))
                    if mode == "recover" and len(history) == 2:
                        return self.context
                    raise ServiceError("CALL_TIMEOUT", "private-timeout-detail", retryable=True)

                with (
                    patch.object(self.engine.mcp, "call", side_effect=fetch),
                    patch.object(self.engine.models, "generate", wraps=self.engine.models.generate) as generate,
                ):
                    task = self.run_flow(flow, "补查数据", prediction=self.p)
                self.assertEqual(attempts, [(*self.binding.split(":"), {"subject": self.p["subject"]})] * 2)
                events = self.events(task)
                self.assertNotIn("private-timeout-detail", str(events))
                failures = [e["attempt"] for e in events if e["kind"] == "tool" and e.get("code") == "CALL_TIMEOUT"]
                self.assertEqual(failures, [1] if outcome == "recover" else [1, 2])
                if outcome == "stop":
                    generate.assert_not_called()
                    self.assertEqual(task["status"]["state"], "failed")
                    self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_MCP")
                    self.assertFalse(task["artifacts"])
                    continue
                generate.assert_awaited_once()
                summary = next(e for e in events if e["kind"] == "node_result" and e["step"] == "collect")
                self.assertEqual((summary["attempts"], summary["retries"]), (2, 1))
                analysis = completed(task)["analysis"]
                expected = self.context["facts"] if outcome == "recover" else []
                self.assertEqual(generate.await_args.args[2]["facts"], expected)
                self.assertEqual(analysis["facts"], expected)
                self.assertEqual(len(analysis.get("charts", [])), 2 if outcome == "recover" else 0)
                self.assertEqual((summary["status"], analysis["status"]),
                                 ("completed", "ok") if outcome == "recover" else ("degraded", "degraded"))
                page = self.read(f"/api/tasks/{task['id']}/report").text
                self.assertEqual("CALL_TIMEOUT" in page, outcome == "degrade")
                self.assertNotIn("private-timeout-detail", page)

    def test_download_ignores_path_overrides_and_only_reconstructs_legacy_reports(self):
        flow = self.save("核验原件", path(node("writer", "analysis"), node("publish", "report", renderer="report_dashboard")))
        task = self.run_flow(flow, "原件保护", prediction=self.p)
        tid = task["id"]
        url = f"/api/tasks/{tid}/report"
        saved = self.store.task(tid)
        result = completed(saved)
        artifact = Path(result["report_path"]).resolve()
        self.assertTrue(artifact.is_relative_to(self.store.root.resolve()))
        original = artifact.read_bytes()
        self.assertEqual(digest(original), result["report_sha256"])
        alternate = self.store.root / "unrelated.html"
        alternate.write_bytes(b"unrelated-file")
        result["report_path"] = str(alternate)
        self.store.task(tid, saved)
        events = self.events(task)
        renderer = registry.resolve("report_dashboard", "report_renderer")
        with (
            patch.object(self.engine.models, "generate", side_effect=AssertionError) as model,
            patch.object(self.engine, "notify_many", side_effect=AssertionError) as mail,
            patch.object(renderer, "render", wraps=renderer.render) as render,
        ):
            response = self.read(url)
            self.assertEqual((response.headers["X-Report-Source"], response.content), ("original", original))
            for state in ("altered", "missing"):
                with self.subTest(state=state):
                    if state == "altered":
                        artifact.write_bytes(b"modified-file")
                    else:
                        artifact.rename(artifact.with_suffix(".unavailable"))
                    response = self.client.get(url, headers=MODE)
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.json()["error"]["code"], "NOT_READY")
                    for marker in ("modified-file", "unrelated-file", str(self.store.root)):
                        self.assertNotIn(marker, response.text)
            render.assert_not_called()
            del result["report_sha256"]
            self.store.task(tid, saved)
            legacy = self.read(url)
            self.assertEqual(legacy.headers["X-Report-Source"], "reconstructed")
            self.assertIn("<title>分析概览</title>", legacy.text)
            self.assertNotIn("unrelated-file", legacy.text)
            self.assertFalse(artifact.exists())
            render.assert_called_once()
            model.assert_not_called()
            mail.assert_not_called()
        self.assertEqual(self.events(task), events)

    def reviewed_payload(self):
        graph = path(node("writer", "analysis"), node("plot", "chart", renderer="chart_bar"),
                     node("publish", "report", renderer="report_evidence"), node("mail", "delivery", review_seconds=900))
        series = self.context.pop("chart_data")
        params = {"prediction": self.p, "context": self.context, "chart_data": series, "notify": True, "recipients": [ADDRESS]}
        self.flow = self.save("保留待复核原件", graph, inputs={name: name == "prediction" for name in params})
        return {"revision": self.flow["revision"], "key": uuid.uuid4().hex, "message": "确认本次报告", "parameters": params}

    def test_review_and_simulated_delivery_keep_the_same_archived_report_and_charts(self):
        payload = self.reviewed_payload()
        with (
            patch.object(self.engine.models, "generate", wraps=self.engine.models.generate) as model,
            patch.object(self.engine, "notify_many", wraps=self.engine.notify_many) as delivery,
        ):
            self.await_review(payload)
            preview = self.review().raise_for_status().json()
            frozen = self.engine.pauses.checkpoint(self.pending)["runner"]["result"]
            original = Path(frozen["report_path"]).read_bytes()
            self.assertEqual(frozen["report_sha256"], digest(original))
            self.assertEqual(preview["analysis_id"], frozen["analysis"]["analysis_id"])
            self.assertEqual(len(preview["charts"]), 2)
            for chart in preview["charts"]:
                self.assertIn(chart["svg"].encode(), original)
                self.assertIn(chart["caption"], preview["report"])
            delivery.assert_not_called()
            self.assertEqual(self.respond("send").status_code, 202)
            task = self.terminal(self.tid)
            result = completed(task)
            self.assertEqual(result["analysis"], frozen["analysis"])
            self.assertEqual(result["report_sha256"], frozen["report_sha256"])
            self.assertEqual(result["mail"]["status"], "simulated")
            with patch.object(registry.resolve("report_evidence"), "render", return_value=b"changed") as render:
                export = self.read(self.path + "/report")
            self.assertEqual(export.headers["X-Report-Source"], "original")
            self.assertEqual(export.content, original)
            render.assert_not_called()
            model.assert_awaited_once()
            delivery.assert_awaited_once()
        self.assertEqual(len(list((self.store.root / "sent").glob("*.eml"))), 1)
        message = BytesParser(policy=policy.default).parsebytes(self.outbox()[0].read_bytes())
        plain = message.get_body(preferencelist=("plain",)).get_content().replace("\r\n", "\n")
        self.assertEqual(plain.rstrip("\n"), preview["report"].rstrip("\n"))

    def check_changed_render(self, replacement):
        self.await_review(self.reviewed_payload())
        preview = self.review().raise_for_status().json()
        with replacement:
            reopened = self.review().raise_for_status().json()
            self.assertEqual(self.respond("send").status_code, 202)
            task = self.terminal(self.tid)
        self.assertEqual(reopened, preview)
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "REPORT_CHANGED")
        self.assertNotIn("unreviewed", str(self.events(task)))
        self.assertEqual(self.outbox(), [])
        self.assertFalse(list((self.store.root / "sent").glob("*.eml")))

    def test_changed_text_does_not_replace_review_or_enter_outbox(self):
        self.check_changed_render(patch.object(registry.resolve("report_text"), "render", return_value=b"unreviewed text"))

    def test_changed_mail_html_cannot_enter_outbox_after_review(self):
        self.check_changed_render(patch.object(registry.resolve("report_html"), "render", return_value=b"unreviewed mail"))

    def test_changed_report_page_cannot_be_delivered_after_review(self):
        self.check_changed_render(patch.object(registry.resolve("report_evidence"), "render", return_value=b"unreviewed page"))

    def test_changed_svg_does_not_replace_review_or_enter_outbox(self):
        svg = "<svg><text>unreviewed chart</text></svg>"
        self.check_changed_render(patch.object(registry.resolve("chart_bar"), "render", return_value=svg))

    def test_changed_png_cannot_enter_outbox_after_review(self):
        def changed(figure):
            return chart_png({**figure, "renderer": "chart_line"})

        self.check_changed_render(patch("stock_predict_mailer.mail_core.service.chart_png", side_effect=changed))

    def test_pre_digest_review_checkpoint_can_be_read_and_kept_without_sending(self):
        park = self.engine.park_workflow

        def earlier(node_id, label, config, request, settings, runner, budget, progress):
            result = {key: runner["result"][key] for key in ("analysis", "report_path", "conflicts", "knowledge")}
            previous = {"node": runner["node"], "route": runner["route"], "result": result}
            return park(node_id, label, config, request, settings, previous, budget, progress)

        with patch.object(self.engine, "park_workflow", side_effect=earlier):
            self.await_review(self.reviewed_payload())
        preview = self.review().raise_for_status().json()
        self.assertIn(self.p["subject"], preview["report"])
        self.assertEqual(len(preview["charts"]), 2)
        with patch.object(self.engine, "notify_many", side_effect=AssertionError) as delivery:
            self.assertEqual(self.respond("skip").status_code, 202)
            result = completed(self.terminal(self.tid))
            self.assertIsNone(result["mail"])
            delivery.assert_not_called()
        self.assertEqual(result["analysis"]["analysis_id"], preview["analysis_id"])
        response = self.read(self.path + "/report")
        self.assertEqual(response.headers["X-Report-Source"], "reconstructed")
        self.assertIn("<title>来源核对</title>", response.text)
        self.assertFalse(self.outbox())

    def test_equal_analysis_ids_keep_both_original_reports_across_renderer_changes(self):
        flow = self.save("同一分析再次排版", path(node("writer", "analysis"), node("publish", "report", renderer="report_html")))
        first = self.run_flow(flow, "固定数据", prediction=self.p)
        one = completed(first)
        original = Path(one["report_path"]).read_bytes()
        self.assertIn(b"</body>", original)
        revised = original.replace(b"</body>", b"<p>new layout</p></body>")
        renderer = registry.resolve("report_html")
        with patch.object(renderer, "render", return_value=revised):
            second = self.run_flow(flow, "固定数据", prediction=self.p)
        two = completed(second)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(one["analysis"], two["analysis"])
        self.assertNotEqual(one["report_path"], two["report_path"])
        with patch.object(renderer, "render", return_value=b"unexpected re-render") as invoked:
            for task, result, expected in ((first, one, original), (second, two, revised)):
                self.assertEqual(result["report_sha256"], digest(expected))
                self.assertEqual(Path(result["report_path"]).read_bytes(), expected)
                response = self.read(f"/api/tasks/{task['id']}/report")
                self.assertEqual(response.headers["X-Report-Source"], "original")
                self.assertEqual(response.content, expected)
            invoked.assert_not_called()

    def test_approval_blocks_stale_pending_mail_without_overwriting_the_queue(self):
        service = MailService(self.store.root, self.store.settings()["mail"])
        payload = self.reviewed_payload()
        notices = {}
        for part, altered in (
            ("plain", patch.object(registry.resolve("report_text"), "render", return_value=b"old text")),
            ("html", patch.object(registry.resolve("report_html"), "render", return_value=b"old html")),
            ("image", patch("stock_predict_mailer.mail_core.service.chart_png",
                            side_effect=lambda chart: chart_png({**chart, "renderer": "chart_line"}))),
        ):
            with self.subTest(part=part):
                # Each pair has identical analysis, sender and recipient. Distinct pairs share the same outbox.
                params = {**payload["parameters"], "prediction": {**self.p, "prediction_id": "pending-" + part}}
                tid = self.submit(self.flow, {**payload, "key": uuid.uuid4().hex, "parameters": params})
                waiting = self.waiting(tid, "mail")
                pending = self.engine.pauses.get(tid)
                result = self.engine.pauses.checkpoint(pending)["runner"]["result"]
                with altered:
                    old = service.enqueue(result["analysis"], ADDRESS)
                self.assertEqual((old["status"], old["attempts"]), ("pending", 0))
                path = self.store.root / "agent-outbox" / (old["id"] + ".eml")
                notices[path] = path.read_bytes()
                self.assertEqual(self.read(f"/api/tasks/{tid}/delivery-review").json()["analysis_id"],
                                 result["analysis"]["analysis_id"])
                answer = {"request_id": waiting["request_id"], "node": "mail", "action": "send", "values": {}}
                response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json=answer)
                self.assertEqual(response.status_code, 202, response.text)
                task = self.terminal(tid)
                self.assertEqual(task["status"]["state"], "failed")
                self.assertEqual(task["metadata"]["error"]["code"], "REPORT_CHANGED")
                self.assertEqual(service.public(service.get(old["id"])), old)
                self.assertEqual({file: file.read_bytes() for file in self.outbox()}, notices)
                self.assertFalse(list((self.store.root / "sent").glob("*.eml")))

    def test_matching_pending_mail_is_delivered_once_with_its_original_identity(self):
        payload = self.reviewed_payload()
        self.await_review(payload)
        analysis = self.engine.pauses.checkpoint(self.pending)["runner"]["result"]["analysis"]
        service = MailService(self.store.root, self.store.settings()["mail"])
        queued = service.enqueue(analysis, ADDRESS)
        self.assertEqual((queued["status"], queued["attempts"]), ("pending", 0))
        pending, = self.outbox()
        content = pending.read_bytes()
        self.assertEqual(self.respond("send").status_code, 202)
        receipt = completed(self.terminal(self.tid))["mail"]
        self.assertEqual((receipt["id"], receipt["status"], receipt["attempts"]), (queued["id"], "simulated", 1))
        self.assertEqual(self.submit(self.flow, payload), self.tid)
        self.assertEqual(service.public(service.get(queued["id"])), receipt)
        delivered, = (self.store.root / "sent").glob("*.eml")
        self.assertEqual(delivered.name, pending.name)
        self.assertTrue(delivered.read_bytes() == content == pending.read_bytes())
