"""Tool routing and retry invariants on a disposable workspace."""
import asyncio
import unittest
import uuid
from unittest.mock import patch

import test_workflow_extended_nodes as extended
import test_workflow_mapping as mapping
import test_workflow_nodes as fixtures
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_tool_recovery as recovery
from stock_predict_mailer.control import workflow_values
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import edge, node


class ToolRecoveryTests(unittest.TestCase):
    setUp = mapping.ToolMappingTests.setUp
    tearDown = mapping.ToolMappingTests.tearDown
    access = mapping.ToolMappingTests.access
    save = mapping.ToolMappingTests.save
    submit = mapping.ToolMappingTests.submit
    terminal = mapping.ToolMappingTests.terminal
    result = mapping.ToolMappingTests.result
    run_flow = mapping.ToolMappingTests.run_flow
    prepare = mapping.ToolMappingTests.prepare
    validate = mapping.ToolMappingTests.validate
    events = fixtures.VariableWorkflowTests.events
    waiting = extended.ExtendedWorkflowTests.waiting

    def routes(self):
        self.prepare()
        self.backup = self.f.mcp()["id"] + ":get_context"
        settings = self.store.settings()
        settings["agents"]["main"]["tools"].append(self.backup)
        self.store.save_settings(settings)
        self.cfg["recovery"] = {"empty": True, "error": True, "path": "facts", "retries": 1, "interval_ms": 0, "timeout": 10}
        self.graph["nodes"].extend([
            node("backup", "tool", binding=self.backup, bindings=[{"name": "subject", "source": "start.ticker"}]),
            node("other", "output", source="backup.value", format="json"),
            node("review", "human", prompt="请补充资料", fields=[extended.field("note", "text")], wait_seconds=120),
            node("done", "output", source="review.note", format="text")])
        self.graph["edges"].extend([edge("fetch", "backup", "error"), edge("backup", "other"),
                                    edge("fetch", "review", "empty"), edge("review", "done")])

    def timeline(self, flow, tid, index=0):
        params = {"step": "fetch", "task": tid}
        history = self.client.get("/api/memory/tools/history", params=params, headers=MODE).raise_for_status().json()
        selected = history["items"][index]["event_id"]
        path = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs/{tid}"
        response = self.client.get(path, headers=MODE, params={"call": selected}).raise_for_status()
        for private in ("private-example", "TEST.SZ", "补充来源", "隔离测试超时", "facts"):
            self.assertNotIn(private, response.text)
        data = response.json()
        self.assertEqual(data["call"]["event_id"], selected)
        timeline = data["timeline"]
        self.assertFalse(timeline["more_before"] or timeline["more_after"])
        self.assertEqual([item["event_id"] for item in timeline["items"]],
                         [item["event_id"] for item in reversed(history["items"])])
        return timeline["items"]

    def chain(self, flow, run, key="fetch"):
        tid = run["id"]
        path = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs/{tid}"
        with patch.object(self.server.engine.mcp, "call", side_effect=AssertionError):
            data = self.client.get(path, headers=MODE).raise_for_status().json()
            steps = {row["id"]: row for row in data["trace"]}
            event = steps[key]["call"]
            response = self.client.get(path, headers=MODE, params={"call": event}).raise_for_status()
        self.assertEqual(response.json()["call"]["step"], key)
        self.assertEqual(response.json()["trace"], data["trace"])
        for private in ("private-example", "TEST.SZ", "隔离测试超时", "facts"):
            self.assertNotIn(private, response.text)
        return steps

    def test_first_success_or_exhausted_backup_evidence(self):
        self.routes()
        flow = self.save("路径证据", self.graph)
        with patch.object(self.server.engine.mcp, "call", return_value={"facts": [1]}):
            run = self.run_flow(flow, "首次成功", ticker="TEST.SZ")
        steps = self.chain(flow, run)
        self.assertEqual(steps["fetch"]["calls"], 1)
        self.assertEqual(steps["backup"]["state"], "skipped")
        self.assertIsNone(steps["backup"]["call"])
        with patch.object(self.server.engine.mcp, "call", side_effect=ServiceError("CALL_TIMEOUT", "private-example")):
            run = self.run_flow(flow, "备用失败", ticker="TEST.SZ")
        steps = self.chain(flow, run, "backup")
        self.assertEqual(steps["backup"]["state"], "failed")
        self.assertEqual(steps["backup"]["parents"], ["fetch"])
        self.assertEqual(steps["fetch"]["calls"], 2)
        self.assertIsNone(steps["other"]["state"])

    def test_retry_success_does_not_invoke_backup(self):
        self.routes()
        flow = self.save("重试恢复", self.graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=[
                ServiceError("MCP_UNAVAILABLE", "private-example"), {"facts": [0]}]) as call:
            run = self.run_flow(flow, "重试", ticker="TEST.SZ")
        self.assertEqual(self.result(run), {"facts": [0]})
        first, last = self.timeline(flow, run["id"], -1)
        self.assertEqual((first["attempt"], first["status"], first["decision"], first["interval_ms"]),
                         (1, "failed", "retry", 0))
        self.assertEqual((last["attempt"], last["status"], last["decision"]), (2, "completed", "value"))
        self.assertEqual(last["retry_of"], first["event_id"])
        self.assertEqual([first, last], self.timeline(flow, run["id"]))
        self.assertEqual([c.args[0] for c in call.call_args_list], [self.service["id"]] * 2)
        events = self.events(run)
        self.assertNotIn("private-example", str(events))
        self.assertEqual([e["selected"] for e in events if e["kind"] == "workflow_tool_recovery"], ["retry", "value"])
        self.assertEqual([e["attempt"] for e in events if e["kind"] == "tool" and e["status"] == "running"], [1, 2])

    def test_exhausted_then_real_backup_only(self):
        self.routes()
        flow = self.save("切换备用", self.graph)
        original = self.server.engine.mcp.call

        async def invoke(sid, *args, **kwargs):
            if sid == self.service["id"]:
                raise ServiceError("CALL_TIMEOUT", "超时")
            return await original(sid, *args, **kwargs)

        with patch.object(self.server.engine.mcp, "call", side_effect=invoke) as call:
            run = self.run_flow(flow, "备用", ticker="TEST.SZ")
        self.assertEqual(self.result(run)["subject"], "TEST.SZ")
        first, last = self.timeline(flow, run["id"])
        self.assertEqual([first["decision"], last["decision"]], ["retry", "error"])
        self.assertEqual(last["status"], "failed")
        steps = self.chain(flow, run, "backup")
        self.assertEqual(steps["backup"]["parents"], ["fetch"])
        self.assertEqual(steps["other"]["parents"], ["backup"])
        self.assertEqual(steps["backup"]["calls"], 1)
        self.assertEqual(steps["fetch"]["state"], "degraded")
        self.assertEqual(steps["fetch"]["retries"], 1)
        self.assertEqual(call.await_count, 3)
        events = self.events(run)
        end = next(e for e in events if e["kind"] == "node_result" and e["step"] == "fetch")
        self.assertEqual(end["status"], "degraded")
        self.assertEqual(end["summary"], {"error": {"code": "CALL_TIMEOUT", "attempts": 2}})
        self.assertFalse(any(e["kind"] == "node_result" and e["step"] in ("out", "review") for e in events))

    def test_retry_then_backup_and_manual_supplement_once(self):
        self.routes()
        # A successful backup still requires a person to review the source.
        self.graph["nodes"] = [n for n in self.graph["nodes"] if n["id"] != "other"]
        self.graph["edges"] = [e for e in self.graph["edges"] if e["target"] not in ("other", "review")]
        self.cfg["recovery"].pop("path")
        self.cfg["recovery"]["empty"] = False
        self.graph["nodes"].extend([
            node("summary", "template", mode="jinja2", bindings=[{"name": "data", "source": "backup.value"}],
                 template="备用资料 · {{ data.subject }}{% for fact in data.facts %}\n"
                          "{{ fact.name }} {{ fact.value }} {{ fact.unit }} [{{ fact.id }} · {{ fact.source }}]"
                          "{% else %}\n无可用事实{% endfor %}"),
            node("draft", "answer", template="{{summary.value}}")])
        final = next(n for n in self.graph["nodes"] if n["id"] == "done")
        final["data"]["config"] = {"template": "{{summary.value}}\n复核意见 · {{review.note}}", "format": "text"}
        self.graph["edges"].extend([edge("backup", "summary"), edge("summary", "draft"), edge("draft", "review")])
        flow = self.save("备用资料人工补充", self.graph)
        original = self.server.engine.mcp.call

        async def invoke(sid, *args, **kwargs):
            if sid == self.service["id"]:
                raise ServiceError("CALL_TIMEOUT", "隔离测试超时")
            return await original(sid, *args, **kwargs)

        with patch.object(self.server.engine.mcp, "call", side_effect=invoke) as call:
            tid = self.submit(flow, {"key": uuid.uuid4().hex, "revision": flow["revision"], "message": "补充来源",
                                     "parameters": {"ticker": "TEST.SZ"}})
            event = self.waiting(tid, "review")
            reply = {"node": "review", "request_id": event["request_id"], "values": {"note": "仅为合成测试资料"}}
            response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json=reply)
            self.assertEqual(response.status_code, 202, response.text)
            run = self.terminal(tid)
            data = run["artifacts"][0]["parts"][0]["data"]
            drafts = data["workflow_replies"]
            self.assertEqual([item["node"] for item in drafts], ["draft"])
            self.assertIn("备用资料 · TEST.SZ", drafts[0]["value"])
            self.assertIn("10.2 CNY [mcp-close · mock]", drafts[0]["value"])
            self.assertEqual(self.result(run), drafts[0]["value"] + "\n复核意见 · " + reply["values"]["note"])
            self.assertEqual(self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json=reply).status_code, 400)
            self.assertEqual(sum(e["kind"] == "workflow_reply" for e in self.events(run)), 1)
            self.assertEqual(self.result(self.terminal(tid)), self.result(run))
            self.assertEqual([item.args[0] for item in call.call_args_list],
                             [self.service["id"], self.service["id"], self.backup.split(":")[0]])

    def test_empty_pauses_and_resumes_without_calling_again(self):
        self.routes()
        flow = self.save("补充资料", self.graph)
        with patch.object(self.server.engine.mcp, "call", return_value={"facts": []}) as call:
            tid = self.submit(flow, {"key": uuid.uuid4().hex, "revision": flow["revision"], "message": "补充",
                                     "parameters": {"ticker": "TEST.SZ"}})
            event = self.waiting(tid, "review")
            response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
                "node": "review", "request_id": event["request_id"], "values": {"note": "已复核"}})
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(self.result(self.terminal(tid)), "已复核")
            steps = self.chain(flow, {"id": tid})
            self.assertEqual(steps["review"]["parents"], ["fetch"])
            self.assertIsNone(steps["backup"]["call"])
            only, = self.timeline(flow, tid)
            self.assertEqual((only["status"], only["decision"]), ("completed", "empty"))
            self.assertEqual(call.await_count, 1)

    def test_timeout_is_bounded_and_not_a_cancellation(self):
        self.prepare()
        self.cfg["recovery"] = {"timeout": 1, "retries": 1, "interval_ms": 10}
        flow = self.save("超时重试", self.graph)
        first = True

        async def slow(*args, **kwargs):
            nonlocal first
            if first:
                first = False
                await asyncio.sleep(6)
            return {"ok": True}

        with patch.object(self.server.engine.mcp, "call", side_effect=slow):
            run = self.run_flow(flow, "超时", ticker="TEST.SZ")
        self.assertEqual(self.result(run), {"ok": True})
        self.assertTrue(any(e["kind"] == "tool" and e.get("code") == "CALL_TIMEOUT" for e in self.events(run)))

    def test_revocation_before_retry_stops_without_fallback(self):
        self.routes()
        flow = self.save("撤权", self.graph)

        async def revoke(*args, **kwargs):
            settings = self.store.settings()
            settings["agents"]["main"]["tools"] = [self.backup]
            self.store.save_settings(settings)
            raise ServiceError("MCP_UNAVAILABLE", "连接中断")

        with patch.object(self.server.engine.mcp, "call", side_effect=revoke) as call:
            run = self.run_flow(flow, "撤权", ticker="TEST.SZ")
        self.assertEqual(run["status"]["state"], "failed")
        self.assertEqual(run["metadata"]["error"]["code"], "PERMISSION_DENIED")
        self.assertEqual(call.await_count, 1)

    def test_policy_validation_and_exclusive_fields(self):
        self.routes()
        checks = self.validate()
        self.assertTrue(checks["runnable"], checks)
        self.graph["nodes"][2]["data"]["config"]["source"] = "fetch.error"
        self.assertFalse(self.validate()["runnable"])
        self.graph["nodes"][2]["data"]["config"]["source"] = "fetch.value"
        self.graph["edges"].pop()
        self.graph["edges"].pop()
        self.graph["nodes"] = self.graph["nodes"][:-2]
        self.assertIn("OPEN_BRANCH", str(self.validate()))
        for rule in ({}, {"retries": 3}, {"interval_ms": 20}, {"timeout": False}, {"timeout": 61},
                     {"empty": 1}, {"path": "items"}, {"path": "[0]", "empty": True}, {"error": "yes"},
                     {"retries": 1, "interval_ms": 5001}, {"empty": True, "path": "token"}, {"extra": 1}):
            with self.assertRaises(ServiceError, msg=rule):
                workflow_values.validate_config("tool", {"binding": self.binding, "recovery": rule}, "fetch")

    def test_one_call_budget_blocks_retry_and_fallback(self):
        self.routes()
        flow = self.save("一次调用额度", self.graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=ServiceError("CALL_TIMEOUT", "模拟超时")) as call:
            tid = self.submit(flow, {"key": uuid.uuid4().hex, "revision": flow["revision"], "message": "限次",
                                     "reasoning_effort": "light", "parameters": {"ticker": "TEST.SZ"}})
            run = self.terminal(tid)
        self.assertEqual(run["status"]["state"], "failed")
        self.assertEqual(run["metadata"]["error"]["code"], "TOOL_LIMIT")
        call.assert_awaited_once()
        self.assertFalse(any(e["kind"] == "tool" and e["step"] == "backup" for e in self.events(run)))

    def test_exhaustion_stops_if_error_route_not_enabled(self):
        self.prepare()
        self.cfg["recovery"] = {"retries": 2, "interval_ms": 0}
        flow = self.save("重试耗尽", self.graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=ServiceError("CALL_TIMEOUT", "模拟超时")) as call:
            run = self.run_flow(flow, "限次", ticker="TEST.SZ")
        self.assertEqual(run["status"]["state"], "failed")
        self.assertEqual(run["metadata"]["error"]["code"], "CALL_TIMEOUT")
        self.assertEqual(call.await_count, 3)
        self.assertEqual([e["selected"] for e in self.events(run) if e["kind"] == "workflow_tool_recovery"],
                         ["retry", "retry", "stop"])

    def test_non_transient_failure_routes_once(self):
        self.routes()
        flow = self.save("拒绝重复业务请求", self.graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=[
                ServiceError("TOOL_FAILED", "外部工具执行失败"), {"backup": True}]) as call:
            run = self.run_flow(flow, "备用", ticker="TEST.SZ")
        self.assertEqual(self.result(run), {"backup": True})
        self.assertEqual([c.args[0] for c in call.call_args_list], [self.service["id"], self.backup.split(":")[0]])

    def test_empty_value_classification(self):
        cfg = {"binding": "demo:read", "recovery": {"empty": True, "path": "item"}}
        for value in (False, 0, "0", [None], {"field": False}):
            self.assertEqual(recovery.classify({"item": value}, cfg)[0], "value")
        for data in ({}, {"item": None}, {"item": ""}, {"item": []}, {"item": {}}):
            self.assertEqual(recovery.classify(data, cfg)[0], "empty")
        cfg.update(binding="stock:daily_bars", recovery={"empty": True, "error": True})
        self.assertEqual(recovery.classify({"status": "unavailable"}, cfg)[0], "empty")
        self.assertEqual(recovery.classify({"status": "invalid_symbol"}, cfg)[0], "error")


class RecoveryBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_recovery_from_budget_cancellation_or_credentials(self):
        from unittest.mock import AsyncMock, Mock

        cfg = {"recovery": {"retries": 2, "error": True}}
        for code in ("BUDGET_EXHAUSTED", "TOOL_LIMIT", "TASK_TIMEOUT", "CANCELLED", "AUTH_FAILED",
                     "INVALID_TOOL_DATA", "PERMISSION_DENIED", "PROFILE_CHANGED"):
            budget = Mock()
            invoke = AsyncMock(side_effect=ServiceError(code, "停止"))
            with self.assertRaises(ServiceError) as caught:
                await recovery.execute(cfg, budget, "test", invoke)
            self.assertEqual(caught.exception.code, code)
            invoke.assert_awaited_once()
            budget.progress.emit.assert_not_called()

    async def test_cancel_while_waiting_for_retry(self):
        from unittest.mock import AsyncMock, Mock

        budget = Mock()
        budget.check.side_effect = [None, None, ServiceError("CANCELLED", "取消")]
        invoke = AsyncMock(side_effect=ServiceError("CALL_TIMEOUT", "超时"))
        with self.assertRaises(ServiceError) as caught:
            await recovery.execute({"recovery": {"retries": 2, "error": True}}, budget, "test", invoke)
        self.assertEqual(caught.exception.code, "CANCELLED")
        invoke.assert_awaited_once()
