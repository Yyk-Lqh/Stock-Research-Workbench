"""Exercise built-ins, copies and human pause/resume via the professional workflow API."""
import unittest
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import test_workflow_extended_nodes as extended
import test_workflow_nodes as nodes
import test_workflow_research as research
from stock_predict_mailer.agent_service.adapters import MockContextAdapter, MockPredictionAdapter
from test_workflow_chat import BASE, MODE


class TemplateLibraryTests(unittest.TestCase):
    setUp = nodes.VariableWorkflowTests.setUp
    tearDown = nodes.VariableWorkflowTests.tearDown
    access = nodes.VariableWorkflowTests.access
    submit = nodes.VariableWorkflowTests.submit
    terminal = nodes.VariableWorkflowTests.terminal
    waiting = extended.ExtendedWorkflowTests.waiting
    result = nodes.VariableWorkflowTests.result
    events = nodes.VariableWorkflowTests.events

    def catalog(self):
        return {item["id"]: item for item in self.client.get(BASE, headers=MODE).json()["items"]}

    def start(self, flow, **parameters):
        self.assertTrue(flow.get("runnable", True), flow.get("reason"))
        return self.submit(flow, {"key": uuid.uuid4().hex, "revision": flow["revision"],
                                  "message": "核查样例", "parameters": parameters})

    def test_custom_templates_can_be_copied_without_starting_tasks(self):
        self.access()
        before = self.catalog()
        copies = []
        for flow in before.values():
            if not flow.get("builtin") or flow["mode"] != "custom":
                continue
            with self.subTest(template=flow["id"]):
                saved = nodes.VariableWorkflowTests.save(
                    self, flow["name"] + " 副本", flow["graph"], inputs=flow["inputs"], description=flow["description"])
                self.assertNotIn(saved["id"], before)
                copies.append(saved["id"])
                history = self.client.get(f"{BASE}/{saved['id']}/runs", headers=MODE)
                self.assertEqual(history.json()["items"], [])
        self.assertGreaterEqual(len(set(copies)), 7)
        after = self.catalog()
        for key, item in before.items():
            self.assertEqual(after[key]["revision"], item["revision"])
        self.access()
        self.assertTrue(set(copies).isdisjoint(self.catalog()))

    def test_daily_review_copy_coverage_and_replay(self):
        self.access()
        flow = self.catalog()["stock-daily-review"]
        response = self.client.post(BASE, headers=MODE, json={"name": "复盘样本", "graph": flow["graph"]})
        self.assertEqual(response.status_code, 201, response.text)
        saved = response.json()
        task = self.terminal(self.start(saved))
        result = self.result(task)
        data = result["breadth"]
        self.assertEqual(data["status"], "partial")
        self.assertEqual(data["counts"], {"up": 1, "flat": 1, "down": 1})
        self.assertEqual(data["missing"], ["000005.SZ"])
        self.assertEqual(data["excluded"][0]["reason"], "复权口径不同或未知")
        self.assertIn("有效 3 / 5", research.ResearchWorkflowTests.reply(task))
        self.assertFalse(any(e["kind"] in ("tool", "model", "mail") for e in self.events(task)))
        complete = self.result(self.terminal(self.start(saved, universe="600001.SH,000002.SZ,000003.SZ")))
        self.assertEqual(complete["breadth"]["status"], "complete")
        self.assertEqual(complete["breadth"]["outside_count"], 1)
        empty = self.result(self.terminal(self.start(saved, session="2025-11-27")))
        self.assertEqual(empty["breadth"]["status"], "unavailable")
        self.assertIsNone(empty["breadth"]["counts"])
        self.assertNotIn("上涨 0", empty["summary"])
        graph = saved["graph"]
        output = next(node for node in graph["nodes"] if node["id"] == "receipt")
        output["data"]["config"]["fields"].extend([
            {"name": port, "type": kind, "required": True, "source": "breadth." + port}
            for port, kind in (("status", "text"), ("valid_count", "number"), ("missing_count", "number"), ("excluded_count", "number"))
        ])
        edited = self.client.put(f"{BASE}/{saved['id']}", headers=MODE,
                                 json={"name": saved["name"], "base_revision": saved["revision"], "graph": graph})
        self.assertEqual(edited.status_code, 200, edited.text)
        revised = self.result(self.terminal(self.start(edited.json())))
        self.assertEqual([revised[k] for k in ("status", "valid_count", "missing_count", "excluded_count")],
                         ["partial", 3, 1, 1])
        url = f"{BASE}/{saved['id']}/runs/{task['id']}"
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            self.assertEqual(self.result(self.client.get(url, headers=MODE).json()["task"]), result)
        self.assertEqual(self.catalog()[flow["id"]]["revision"], flow["revision"])
        self.access()
        self.assertNotEqual(self.client.get(url, headers=MODE).status_code, 200)

    def test_daily_review_rejects_invalid_sheet_and_keeps_largest_sample(self):
        self.access()
        flow = self.catalog()["stock-daily-review"]
        broken = self.terminal(self.start(flow, quotes="证券代码,历史收盘"))
        self.assertEqual(broken["status"]["state"], "failed")
        self.assertIn("表头", str(broken["metadata"]))
        config = next(node for node in flow["graph"]["nodes"] if node["id"] == "request")["data"]["config"]
        header = next(field["default"] for field in config["fields"] if field["name"] == "quotes").splitlines()[0]
        members = [f"{600001+i}.SH" for i in range(16)]
        rows = [f"{code},2025-11-25,1,2025-11-26,1.01,不复权," + "甲" * 64 for code in members]
        task = self.terminal(self.start(flow, universe=",".join(members), quotes="\n".join([header, *rows])))
        data = self.result(task)["breadth"]
        self.assertEqual(data["valid_count"], 16)
        self.assertEqual(data["counts"], {"up": 16, "flat": 0, "down": 0})
        self.assertEqual(data["valid"][-1]["line"], 17)

    def test_industry_template_copy_receipt_and_history(self):
        self.access()
        flow = self.catalog()["stock-industry-review"]
        copy = self.client.post(BASE, headers=MODE, json={"name": "同业样本复核", "graph": flow["graph"]})
        self.assertEqual(copy.status_code, 201, copy.text)
        saved = copy.json()
        task = self.terminal(self.start(saved))
        result = self.result(task)
        data = result["comparison"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual((data["median_pct"], data["difference_pp"]), (4, 6))
        self.assertEqual([r["growth_pct"] for r in data["peers"]], [0, 8])
        self.assertEqual(data["excluded"][0]["reason"], "行业不同")
        self.assertIn("合成公告 B", result["summary"])
        self.assertIn("6 个百分点", research.ResearchWorkflowTests.reply(task))
        self.assertFalse(any(e["kind"] in ("tool", "model", "mail") for e in self.events(task)))
        missing = self.result(self.terminal(self.start(saved, target="000009.SZ")))
        self.assertEqual(missing["comparison"]["status"], "unavailable")
        self.assertNotIn("个百分点", missing["summary"])
        self.assertIn("找不到", missing["summary"])
        graph = saved["graph"]
        next(field for field in graph["nodes"][0]["data"]["config"]["fields"] if field["name"] == "target")["default"] = "000002.SZ"
        edited = self.client.put(f"{BASE}/{saved['id']}", headers=MODE,
                                 json={"name": saved["name"], "base_revision": saved["revision"], "graph": graph})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertNotEqual(edited.json()["revision"], saved["revision"])
        revised = self.result(self.terminal(self.start(edited.json())))
        self.assertEqual(revised["comparison"]["difference_pp"], -9)
        receipt = self.client.get(f"{BASE}/{saved['id']}/runs/{task['id']}", headers=MODE).json()
        self.assertEqual(self.result(receipt["task"]), result)
        self.assertEqual(self.catalog()[flow["id"]]["revision"], flow["revision"])
        self.access()
        self.assertNotEqual(self.client.get(f"{BASE}/{saved['id']}/runs/{task['id']}", headers=MODE).status_code, 200)

    def test_industry_input_errors_point_to_the_field_or_row(self):
        self.access()
        flow = self.catalog()["stock-industry-review"]
        broken = self.terminal(self.start(flow, samples="代码,行业\n600001.SH,设备"))
        self.assertEqual(broken["status"]["state"], "failed")
        self.assertIn("表头", str(broken["metadata"]))
        self.assertFalse(any(e["kind"] in ("tool", "model", "mail") for e in self.events(broken)))
        graph = flow["graph"]
        compare = next(n for n in graph["nodes"] if n["id"] == "compare")
        compare["data"]["config"]["samples"] = "request.removed"
        response = self.client.post(BASE, headers=MODE, json={"name": "引用缺失", "graph": graph})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["issues"][0]["field"], "samples")

    def test_review_without_model_and_copy(self):
        self.access()
        flow = self.catalog()["stock-forecast-review"]
        self.assertTrue(flow["runnable"], flow.get("issues"))
        copy = self.client.post(BASE, headers=MODE, json={"name": "样例复盘", "graph": flow["graph"]})
        self.assertEqual(copy.status_code, 201, copy.text)
        saved = copy.json()
        self.assertNotEqual(saved["id"], flow["id"])
        self.assertEqual(self.catalog()[flow["id"]]["revision"], flow["revision"])
        for expected, actual, difference, direction in ((2.5, -1.2, -3.7, "不一致"), (0, 0, 0, "一致"),
                                                        (-2, -1.4, 0.6, "一致"), (0, 3, 3, "不一致")):
            tid = self.start(saved, symbol="FIXTURE.SZ", forecast=expected, observed=actual, period="样例区间", evidence="合成数据")
            task = self.terminal(tid)
            result = self.result(task)
            self.assertEqual(result["actual_minus_forecast_pp"], difference)
            self.assertEqual(result["absolute_error_pp"], abs(difference))
            self.assertEqual(result["direction"], direction)
            self.assertEqual(result["evidence"], "合成数据")
            self.assertIn("个百分点", research.ResearchWorkflowTests.reply(task))
            self.assertFalse(any(e["kind"] in ("tool", "model") for e in self.events(task)))

    def test_close_alert_uses_unrounded_move_and_never_claims_missing_data_is_safe(self):
        self.access()
        flow = self.catalog()["stock-close-alert"]
        for value, expected in ((95, "达到阈值"), (95.001, "未达到阈值"), (105, "达到阈值"), (None, "无法判断")):
            with self.subTest(value=value):
                bars = {**research.BARS, "closes": [("2025-11-25", 100), ("2025-11-26", value)]}
                if value is None:
                    bars = {"status": "unavailable", "reason": "合成样本不足"}
                with patch("stock_predict_mailer.control.workflow_stock.daily_bars", return_value=bars):
                    task = self.terminal(self.start(flow, symbol="600519.SH", threshold="5"))
                output = self.result(task)
                self.assertEqual(output["status"], expected)
                self.assertIn(expected, research.ResearchWorkflowTests.reply(task))
                self.assertFalse(any(e["kind"] in ("mail", "model") for e in self.events(task)))
                if value is None:
                    self.assertIn("合成样本不足", research.ResearchWorkflowTests.reply(task))
                else:
                    self.assertEqual(output["observation"]["as_of"], "2025-11-26")
                    self.assertEqual(output["observation"]["source"], "样例市场")

    def test_watchlist_comparison_requires_three_distinct_aligned_series(self):
        self.access()
        flow = self.catalog()["stock-watchlist"]
        base = {**research.BARS, "basis": "不复权", "unit": "CNY", "synthetic": True}
        symbols = ["600519.SH", "000001.SZ", "600000.SH"]
        left, mid, right = [{**base, "symbol": symbol} for symbol in symbols]
        for last, expected in (
            (right, "上涨 3 只"),
            (left, "存在重复证券"),
            ({**right, "closes": [("2025-11-21", 1400), ("2025-11-26", 1410)]}, "日期不一致"),
            ({**right, "basis": "前复权"}, "复权口径"),
            (research.BARS | {"symbol": symbols[2]}, "复权口径"),
            ({"status": "unavailable", "reason": "样本缺失"}, "样本缺失"),
        ):
            with self.subTest(expected=expected):
                data = {"sh600519": left, "sz000001": mid, "sh600000": last}
                with patch("stock_predict_mailer.control.workflow_stock.daily_bars",
                           side_effect=lambda root, symbol, timeout, data=data: data[symbol]) as bars:
                    task = self.terminal(self.start(flow, first=symbols[0], second=symbols[1], third=symbols[2]))
                reply = research.ResearchWorkflowTests.reply(task)
                self.assertIn(expected, reply)
                self.assertEqual("上涨 3 只" in reply, last == right)
                self.assertIn("样例市场", reply)
                self.assertEqual(bars.call_count, 3)
                self.assertEqual(self.result(task)["second"]["symbol"], symbols[1])
                self.assertFalse(any(e["kind"] in ("mail", "model") for e in self.events(task)))

    def test_watchlist_split_counts_up_down_and_unchanged(self):
        self.access()
        flow = self.catalog()["stock-watchlist"]
        symbols = ["600519.SH", "000001.SZ", "600000.SH"]
        examples = [{**research.BARS, "symbol": name, "basis": "前复权", "unit": "CNY", "synthetic": True,
                     "closes": [("2025-11-25", 10), ("2025-11-26", value)]}
                    for name, value in zip(symbols, [9, 10, 11], strict=True)]
        with patch("stock_predict_mailer.control.workflow_stock.daily_bars", side_effect=examples):
            task = self.terminal(self.start(flow, first=symbols[0], second=symbols[1], third=symbols[2]))
        self.assertIn("上涨 1 只 · 下跌 1 只 · 持平 1 只", self.result(task)["summary"])

    def test_recovery_with_quote(self):
        self.access()
        flow = self.catalog()["stock-market-recovery"]
        with patch("stock_predict_mailer.control.workflow_stock.daily_bars", return_value=research.BARS):
            task = self.terminal(self.start(flow, symbol="600519.SH"))
        self.assertEqual(self.result(task)["quote"]["source"], "样例市场")
        self.assertIn("1490.0", research.ResearchWorkflowTests.reply(task))
        self.assertFalse(any(e.get("status") == "needs_input" for e in self.events(task)))

    def test_recovery_empty_and_invalid_symbol_require_manual_input(self):
        self.access()
        flow = self.catalog()["stock-market-recovery"]
        with patch("stock_predict_mailer.control.workflow_stock.daily_bars", return_value={"status": "unavailable"}) as bars:
            for symbol, code in (("600519.SH", "MARKET_UNAVAILABLE"), ("INVALID", "INVALID_SYMBOL")):
                tid = self.start(flow, symbol=symbol)
                waiting = self.waiting(tid, "review")
                response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
                    "node": "review", "action": "confirm", "request_id": waiting["request_id"], "values": {"note": "资料不足，待核对"}})
                self.assertEqual(response.status_code, 202, response.text)
                task = self.terminal(tid)
                data = self.result(task)
                self.assertEqual(data["issue"]["code"], code)
                self.assertEqual(data["manual_note"], "资料不足，待核对")
                self.assertNotIn("quote", data)
                self.assertIn("人工复核意见", research.ResearchWorkflowTests.reply(task))
            bars.assert_called_once()

    def test_review_timeout_does_not_invent_a_note(self):
        self.access()
        tid = self.start(self.catalog()["stock-market-recovery"], symbol="INVALID")
        waiting = self.waiting(tid, "review")
        self.assertIn("INVALID_SYMBOL", waiting["prompt"])
        self.assertEqual(self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
            "node": "review", "action": "confirm", "request_id": waiting["request_id"], "values": {}}).status_code, 400)
        with patch("stock_predict_mailer.control.orchestrator.utcnow",
                   return_value=datetime.fromtimestamp(waiting["expires_at"], UTC)):
            self.server.engine.expire_workflow_inputs()
        task = self.terminal(tid)
        data = self.result(task)
        self.assertEqual(data["action"], "timeout")
        self.assertNotIn("manual_note", data)
        self.assertIn("超时", research.ResearchWorkflowTests.reply(task))

    def test_prediction_report_copy_requires_explicit_delivery(self):
        self.access()
        settings = self.server.store.settings()
        settings["mail"].update(transport="file", recipient_allowlist=["qa@example.invalid"], allow_synthetic=True)
        self.server.store.save_settings(settings)
        system = self.catalog()["system"]
        graph = system["graph"]
        # Same explicit conversion as customCopy in the canvas.
        for node in graph["nodes"]:
            data = node["data"]
            data.pop("actualKey", None)
            data.pop("detail", None)
            if data["type"] == "chart":
                data["config"]["renderer"] = "chart_bar"
            if data["type"] == "report":
                data["config"]["renderer"] = "report_dashboard"
            if data["type"] == "merge":
                data["enabled"] = False
            if data["type"] == "analysis":
                data["failurePolicy"] = "degrade"
        flow = nodes.VariableWorkflowTests.save(self, "预测报告与模拟投递", graph, inputs={
            **system["inputs"], "notify": False, "recipients": False})
        context = MockContextAdapter().fetch()
        charts = context.pop("chart_data")
        prediction = MockPredictionAdapter().fetch()
        for notify in (False, True):
            task = self.terminal(self.start(flow, prediction=prediction, context=context,
                                            chart_data=charts, recipients=["qa@example.invalid"], notify=notify))
            self.assertEqual(task["status"]["state"], "completed", task.get("metadata", {}).get("error"))
            result = task["artifacts"][0]["parts"][0]["data"]
            self.assertTrue(result["analysis"]["charts"])
            self.assertTrue(all(item["renderer"] == "chart_bar" for item in result["analysis"]["charts"]))
            self.assertEqual(result["analysis"]["report_renderer"], "report_dashboard")
            self.assertTrue(any(item["kind"] == "chart" for item in self.events(task)))
            if notify:
                self.assertEqual(result["mail"]["status"], "simulated")
                self.assertTrue((self.f.root / "sent" / (result["mail"]["id"] + ".eml")).is_file())
            else:
                self.assertIsNone(result["mail"])

    def test_preflight_is_local_and_catalog_scoped(self):
        self.access()
        with patch("stock_predict_mailer.control.workflow_stock.daily_bars", side_effect=AssertionError):
            catalog = self.catalog()
            for key in ("stock-market-snapshot", "stock-research", "stock-forecast-review", "stock-market-recovery"):
                flow = catalog[key]
                self.assertTrue(flow["builtin"])
                response = self.client.post("/api/workflows/validate", headers=MODE, json={
                    "workflow": {"mode": "custom", "key": "template", "graph": flow["graph"]}, "include_dependencies": True})
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                if key != "stock-research":
                    self.assertTrue(data["runnable"], data["issues"])
                if key != "stock-forecast-review":
                    self.assertTrue(any(item["kind"] == "market" for item in data["dependencies"]))
        self.assertEqual(self.client.get(BASE, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
