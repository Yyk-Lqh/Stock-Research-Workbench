"""Professional tool mappings, live authorization and history against an isolated console."""
import asyncio
import unittest
import uuid
from copy import deepcopy
from unittest.mock import patch

import test_workflow_nodes as helpers
from stock_predict_mailer.agent_service.adapters import MockContextAdapter, MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_tools
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import edge, node


class WorkflowToolContractTests(unittest.TestCase):
    tearDown = helpers.VariableWorkflowTests.tearDown
    access = helpers.VariableWorkflowTests.access
    submit = helpers.VariableWorkflowTests.submit
    terminal = helpers.VariableWorkflowTests.terminal
    events = helpers.VariableWorkflowTests.events
    result = helpers.VariableWorkflowTests.result
    save = helpers.VariableWorkflowTests.save
    run_flow = helpers.VariableWorkflowTests.run_flow

    def setUp(self):
        helpers.VariableWorkflowTests.setUp(self)
        self.access()
        self.profile = self.f.mcp()
        self.sid = self.profile["id"]
        self.binding = self.sid + ":get_context"
        self.grant(True)

    def grant(self, enabled):
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = [self.binding] if enabled else []
        self.server.store.save_settings(settings)

    def review(self, token):
        response = self.client.post(f"/api/mcp/{self.sid}/tool-review",
                                    json={"tools": ["get_context"], "discovery_token": token})
        self.assertEqual(response.status_code, 200, response.text)

    def directory(self):
        response = self.client.get("/api/workflows/tools/mcp", headers=MODE)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def validate(self, graph):
        request = {"workflow": {"key": "validate", "mode": "custom", "graph": graph}}
        response = self.client.post("/api/workflows/validate", headers=MODE, json=request)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def graph(self, **overrides):
        config = {"binding": self.binding, "arguments": {"subject": {"source": "start.message"}},
                  "outputs": [{"name": "quote_id", "path": ["facts", 0, "id"], "type": "text"}], **overrides}
        return {"version": 2, "nodes": [
            node("start", "input", fields=[]), node("read", "tool", **config),
            node("out", "output", format="json", source="read.quote_id"),
        ], "edges": [edge("start", "read"), edge("read", "out", "quote_id")]}

    def test_stdio_discover_review_debug_run_revoke_restore_and_endpoint_change(self):
        discovery = self.client.post(f"/api/mcp/{self.sid}/test", json={})
        self.assertEqual(discovery.status_code, 200, discovery.text)
        unreviewed = self.directory()
        self.assertNotIn(self.binding, unreviewed["bindings"])
        self.assertIn("复核", unreviewed["definitions"][self.binding]["reason"])
        self.assertFalse(self.validate(self.graph())["runnable"])
        self.review(discovery.json()["discovery_token"])
        definition = self.directory()["definitions"][self.binding]
        self.assertEqual(definition["input_schema"]["properties"]["subject"]["type"], "string")
        self.assertTrue(definition["available"])
        self.assertNotIn(self.sid + ":send_email", self.directory()["definitions"])
        flow = self.save("本地合成事实", self.graph())
        config = flow["graph"]["nodes"][1]["data"]["config"]
        self.assertEqual(config["contracts"], {self.binding: definition["contract"]})
        debug = self.client.post("/api/tasks", headers=MODE, json={
            "workflow": {"graph": flow["graph"], "mode": "custom", "key": "test-debug", "debug": "read"},
            "message": "FIXTURE.SZ", "parameters": {}})
        self.assertEqual(debug.status_code, 202, debug.text)
        detail = self.terminal(debug.json()["id"])["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(detail["summary"]["read.quote_id"], "mcp-close")
        task = self.run_flow(flow, "FIXTURE.SZ")
        self.assertEqual(self.result(task), "mcp-close")
        self.assertEqual(task["metadata"]["workflow"]["graph"]["nodes"][1]["data"]["config"], config)
        self.grant(False)
        request = {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "FIXTURE.SZ", "parameters": {}}
        blocked = self.client.post(f"{BASE}/{flow['id']}/runs", headers=MODE, json=request)
        self.assertEqual(blocked.status_code, 403, blocked.text)
        self.grant(True)
        self.assertEqual(self.result(self.run_flow(flow, "OTHER.SZ")), "mcp-close")
        self.server.store.put("mcp", {**self.profile, "env": {"TOOLS_TEST": "new-instance"}}, self.sid)
        self.assertFalse(self.validate(flow["graph"])["runnable"])
        history = self.client.get(f"/api/tasks/{task['id']}", headers=MODE).json()
        self.assertEqual(self.result(history), "mcp-close")
        response = self.client.get("/api/memory/tools/history", headers=MODE, params={
            "task": task["id"], "workflow": flow["id"], "step": "read", "source": "mcp"})
        self.assertEqual(response.status_code, 200, response.text)
        event, = response.json()["items"]
        self.assertEqual(event["contract"], definition["contract"])
        self.assertEqual(event["revision"], flow["revision"])
        self.assertEqual(event["downstream"], ["out"])
        self.assertNotIn("FIXTURE.SZ", response.text)
        # Re-authorize the replacement instance. A frozen historical run stays unchanged.
        discovered = self.client.post(f"/api/mcp/{self.sid}/test", json={})
        self.assertEqual(discovered.status_code, 200, discovered.text)
        self.review(discovered.json()["discovery_token"])
        stale = self.validate(flow["graph"])
        self.assertFalse(stale["runnable"])
        self.assertTrue(any(issue["code"] == "TOOL_CONTRACT_CHANGED" for issue in stale["issues"]))
        replacement = deepcopy(flow["graph"])
        preview = self.client.post("/api/workflows/tools/replacement", headers=MODE, json={
            "graph": replacement, "node": "read", "before": self.binding, "after": self.binding, "rebind": True})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["errors"])
        new_contract = preview.json()["current_contract"]
        self.assertEqual(new_contract, self.directory()["definitions"][self.binding]["contract"])
        self.assertNotEqual(new_contract, definition["contract"])
        replacement["nodes"][1]["data"]["config"]["contracts"][self.binding] = new_contract
        self.assertTrue(self.validate(replacement)["runnable"])
        updated = self.client.put(f"{BASE}/{flow['id']}", headers=MODE, json={
            "name": flow["name"], "base_revision": flow["revision"], "graph": replacement})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertNotEqual(updated.json()["revision"], flow["revision"])
        version = self.client.get(f"{BASE}/{flow['id']}/revisions/{flow['revision']}", headers=MODE).json()
        self.assertEqual(version["graph"], flow["graph"])
        fresh = self.run_flow(updated.json(), "NEW.SZ")
        self.assertEqual(self.result(fresh), "mcp-close")
        self.assertNotEqual(fresh["id"], task["id"])
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}", headers=MODE).json(), history)

    def test_mapping_schema_validation_falsy_values_template_paths_and_redaction(self):
        schema = {"type": "object", "required": ["subject", "n", "flag"], "additionalProperties": False, "properties": {
            "subject": {"type": "string"}, "flag": {"type": "boolean"}, "n": {"type": "integer", "enum": [0, 1]},
            "list": {"type": "array"}, "input": {"type": "object"}, "nullable": {"type": ["string", "null"]},
            "token": {"type": "string", "default": "sensitive-marker"}, "empty": {"type": "string"},
        }}
        tool = {"name": "get_context", "inputSchema": schema, "outputSchema": {"type": "object"}}
        self.review(analysis_tools.record_discovery(self.server.store, self.profile, {"tools": [tool]}))
        self.assertNotIn("sensitive-marker", str(self.directory()))
        arguments = {"subject": {"template": "代码 {{start.message}}"}, "n": {"source": "start.rows", "path": [0, "n"]},
                     "flag": {"value": False}, "input": {"value": {}}, "list": {"value": []},
                     "nullable": {"value": None}, "empty": {"value": ""}}
        graph = self.graph(arguments=arguments)
        graph["nodes"][0]["data"]["config"]["fields"] = [{"name": "rows", "type": "list", "required": True}]
        task_input = {"rows": [{"n": 0}]}
        preview = self.client.post("/api/workflows/tools/arguments", headers=MODE, json={
            "binding": self.binding, "node": "read", "graph": graph,
            "request": {"message": "TEST", "parameters": task_input}})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertIn("契约参数", preview.json()["source"])
        self.assertEqual(preview.json()["errors"], [])
        self.assertEqual(preview.json()["arguments"]["flag"], False)
        self.assertEqual(preview.json()["arguments"]["n"], 0)
        captured = []

        async def invoke(sid, name, params, *, check_contract, before_call, **kwargs):
            check_contract(tool)
            before_call()
            captured.append(params)
            return {"facts": [{"id": "synthetic-id", "api_key": "sensitive-marker"}], "header": "Bearer sensitive-marker"}

        with patch.object(self.server.engine.mcp, "call", side_effect=invoke):
            flow = self.save("多类型参数", graph)
            task = self.run_flow(flow, "TEST", **task_input)
        self.assertEqual(captured, [{"subject": "代码 TEST", "n": 0, "flag": False, "list": [], "input": {}, "nullable": None, "empty": ""}])
        self.assertEqual(self.result(task), "synthetic-id")
        self.assertNotIn("sensitive-marker", str(self.events(task)))
        for name, invalid in (("n", {"value": False}), ("n", {"value": 3}), ("n", {"source": "start.message"}),
                              ("n", {"source": "unknown.message"}), ("flag", None), ("token", {"value": "private"})):
            with self.subTest(name=name, invalid=invalid):
                candidate = deepcopy(graph)
                params = candidate["nodes"][1]["data"]["config"]["arguments"]
                if invalid is None:
                    del params[name]
                else:
                    params[name] = invalid
                response = self.validate(candidate)
                self.assertFalse(response["runnable"], response)
                self.assertTrue(any(issue.get("field") == f"arguments.{name}" for issue in response["issues"]), response)

    def test_contract_drift_blocks_even_with_error_branch_and_after_review(self):
        tool = {"name": "get_context", "description": "fixture", "inputSchema": {"type": "object"}}
        changed = {**tool, "description": "modified"}
        self.review(analysis_tools.record_discovery(self.server.store, self.profile, {"tools": [tool]}))
        graph = self.graph(on_error={"mode": "branch"}, retry=2)
        graph["nodes"].append(node("fallback", "output", source="read.error", format="json"))
        graph["edges"].append(edge("read", "fallback", "error"))
        flow = self.save("契约变化", graph)
        sent = []

        async def drift(*args, check_contract, **kwargs):
            check_contract(changed)
            sent.append(args)

        with patch.object(self.server.engine.mcp, "call", side_effect=drift) as call:
            rejected = self.run_flow(flow, "TEST")
        self.assertEqual(rejected["metadata"]["error"]["code"], "TOOL_CONTRACT_CHANGED")
        self.assertEqual(sent, [])
        call.assert_awaited_once()
        self.assertNotIn(self.binding, self.directory()["bindings"])
        self.review(analysis_tools.record_discovery(self.server.store, self.profile, {"tools": [changed]}))
        stale = self.validate(flow["graph"])
        self.assertFalse(stale["runnable"])
        self.assertTrue(any(issue["code"] == "TOOL_CONTRACT_CHANGED" for issue in stale["issues"]))
        self.assertTrue(self.validate(graph)["runnable"])

    def test_retry_transient_failure_and_handle_missing_output(self):
        graph = self.graph(on_error={"mode": "branch"}, retry=1)
        graph["nodes"].append(node("fallback", "output", source="read.error", format="json"))
        graph["edges"].append(edge("read", "fallback", "error"))
        flow = self.save("错误分支", graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=[
            ServiceError("MCP_UNAVAILABLE", "本地桩暂不可用", True), {"facts": [{"id": "retried"}]}, {}
        ]) as call:
            task = self.run_flow(flow, "TEST")
            self.assertEqual(self.result(task), "retried")
            self.assertTrue(any(event.get("retries") == 1 for event in self.events(task)))
            events = self.events(task)
            trace = next(e["tool_trace"] for e in events if e["kind"] == "node_result" and e["step"] == "read")
            self.assertEqual(trace, [{"name": "subject", "mapping": "source", "state": "resolved", "type": "string",
                                      "source": "start.message", "depth": 0}])
            self.assertEqual([e["attempt"] for e in events if e["kind"] == "tool" and e["status"] == "running"], [1, 2])
            missing = self.run_flow(flow, "TEST")
            self.assertEqual(self.result(missing)["code"], "WORKFLOW_TOOL_OUTPUT")
            path = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs/"
            for run, status, selected, exit_name in ((task, "completed", 1, "value"), (missing, "degraded", 2, "error")):
                receipt = self.client.get(path + run["id"], headers=MODE).raise_for_status()
                self.assertEqual(receipt.json()["nodes"]["read"], {
                    "state": status, "selected": [selected], "inputs": [{"source": "start", "state": "resolved"}]})
                self.assertEqual(next(row["exit"] for row in receipt.json()["trace"] if row["id"] == "read"), exit_name)
                self.assertNotIn("subject", receipt.text)
                self.assertNotIn("TEST", receipt.text)
            self.assertEqual(call.await_count, 3)

    def test_lookup_call_uses_exact_attempt_step_owner_and_revision(self):
        graph = self.graph(retry=1)
        graph["nodes"].insert(2, node("second", "tool", binding=self.binding, arguments={
            "subject": {"source": "read.quote_id"}}, outputs=[
                {"name": "quote_id", "path": ["facts", 0, "id"], "type": "text"}]))
        graph["nodes"][2]["data"]["label"] = "read"
        graph["nodes"][-1]["data"]["config"]["source"] = "second.quote_id"
        graph["edges"] = [edge("start", "read"), edge("read", "second"), edge("second", "out")]
        flow = self.save("两次读取", graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=[
            ServiceError("MCP_UNAVAILABLE", "PRIVATE_FAILURE", True),
            {"facts": [{"id": "PRIVATE_FIRST"}]}, {"facts": [{"id": "PRIVATE_SECOND"}]}
        ]) as call:
            task = self.run_flow(flow, "PRIVATE_INPUT")
            self.assertEqual(self.result(task), "PRIVATE_SECOND")
            tid = task["id"]
            history = self.client.get("/api/memory/tools/history", headers=MODE, params={"task": tid}).json()["items"]
            self.assertEqual(len(history), 3)
            second, success, failed = history
            self.assertEqual(len({row["event_id"] for row in history}), 3)
            root = f"{BASE}/{flow['id']}"
            path = f"{root}/revisions/{flow['revision']}/runs/{tid}"
            # Newer definitions must not replace the saved node or its neighbors.
            latest = self.client.put(root, headers=MODE, json={
                "base_revision": flow["revision"], "name": "新版", "graph": self.graph()
            }).raise_for_status().json()

            def locate(event, url=path, status=200):
                result = self.client.get(url, headers=MODE, params={"call": event})
                self.assertEqual(result.status_code, status, result.text[:300])
                self.assertNotIn("PRIVATE", result.text)
                self.assertNotIn("quote_id", result.text)
                return result.json()

            before = self.events(task)
            for row, key, attempt, state in [(failed, "read", 1, "failed"), (success, "read", 2, "completed"),
                                             (second, "second", 1, "completed")]:
                item = locate(row["event_id"])
                self.assertEqual(item["call"]["event_id"], row["event_id"])
                self.assertEqual((item["call"]["attempt"], item["call"]["status"]), (attempt, state))
                self.assertEqual(item["location"]["node"], {"id": key, "label": "read", "state": "completed"})
                chain = {entry["id"]: entry for entry in item["trace"]}
                self.assertEqual(chain["second"]["parents"], ["read"])
                self.assertEqual(chain["read"]["call"], success["event_id"])
                self.assertEqual(chain["second"]["call"], second["event_id"])
                events = item["timeline"]["items"]
                if key == "read":
                    self.assertEqual([e["event_id"] for e in events], [failed["event_id"], success["event_id"]])
                    self.assertEqual(events[0]["decision"], "retry")
                    self.assertEqual(events[1]["retry_of"], failed["event_id"])
                else:
                    self.assertEqual([e["event_id"] for e in events], [second["event_id"]])
                self.assertEqual(item["location"]["name"], "两次读取")
            first = locate(failed["event_id"])["location"]
            self.assertEqual(first["downstream"][0]["id"], "second")
            self.assertEqual(first["downstream"][0]["inputs"], ["resolved"])
            self.assertEqual(locate(second["event_id"])["location"]["upstream"][0]["id"], "read")
            self.assertEqual(self.events(task), before)
            self.assertEqual(call.await_count, 3)
            locate(failed["event_id"], path.replace(flow["revision"], latest["revision"]), 404)
            locate(failed["event_id"], path.replace(tid, "f"*32), 404)
            locate("9223372036854775807", status=404)
            for bad in ("0", "1.5", "9223372036854775808", "x"):
                locate(bad, status=400)
            self.assertEqual(self.client.get(path+"?call=1&call=2", headers=MODE).status_code, 400)
            self.assertNotEqual(self.client.get(path+"?call=1", headers={"X-Analysis-Mode": "standard"}).status_code, 200)
            self.grant(False)
            self.assertEqual(locate(second["event_id"])["location"]["node"]["id"], "second")
            self.assertEqual(call.await_count, 3)
            key = self.client.headers["X-Memory-Key"]
            self.access()
            locate(failed["event_id"], status=404)
            self.client.headers["X-Memory-Key"] = key
            self.client.request("DELETE", root, headers=MODE, json={"base_revision": latest["revision"]}).raise_for_status()
            locate(second["event_id"], status=404)

    def test_argument_receipts_omit_values_expressions_and_nested_keys(self):
        from stock_predict_mailer.control.workflow_values import tool_arguments

        trace = []
        cfg = {"arguments": {"a": {"value": "PRIVATE"}, "b": {"template": "PRIVATE"},
                             "c": {"source": "start.input", "path": ["PRIVATE", 0]}}}
        values = {"start.input": {"PRIVATE": [42]}}
        self.assertEqual(tool_arguments(cfg, values, {}, "read", trace=trace), {"a": "PRIVATE", "b": "PRIVATE", "c": 42})
        self.assertEqual([row["mapping"] for row in trace], ["value", "template", "source"])
        self.assertEqual(trace[-1]["depth"], 2)
        self.assertNotIn("PRIVATE", repr(trace))
        self.assertNotIn("42", repr(trace))

    def test_legacy_service_has_a_live_pin_and_is_not_silently_replaced(self):
        graph = self.graph()
        flow = self.save("旧版无发现记录的服务", graph)
        tool = {"name": "get_context", "inputSchema": {"type": "object"}}

        async def invoke(*args, check_contract, before_call, **kwargs):
            check_contract(tool)
            before_call()
            return {"facts": [{"id": "initial"}]}

        with patch.object(self.server.engine.mcp, "call", side_effect=invoke):
            self.assertEqual(self.result(self.run_flow(flow, "TEST")), "initial")
            tool["description"] = "已变化"
            rejected = self.run_flow(flow, "TEST")
            self.assertEqual(rejected["metadata"]["error"]["code"], "TOOL_CONTRACT_CHANGED")
        self.server.store.put("mcp", {**self.profile, "env": {"MODE": "other"}}, self.sid)
        self.assertFalse(self.validate(flow["graph"])["runnable"])
        self.assertTrue(self.validate(graph)["runnable"])

    def test_timeout_is_bounded_and_source_mapping_conflict_is_located(self):
        for options in ({"timeout": 0}, {"retry": True}, {"retry": 3}, {"source": "start.message"},
                        {"outputs": [{"name": "value", "type": "any", "path": [0]}]}):
            with self.subTest(options=options):
                result = self.validate(self.graph(**options))
                self.assertFalse(result["runnable"])
                self.assertTrue(any(item.get("node") == "read" and item.get("field") for item in result["issues"]))
        graph = self.graph(timeout=1, on_error={"mode": "branch"})
        graph["nodes"].append(node("fallback", "output", source="read.error", format="json"))
        graph["edges"].append(edge("read", "fallback", "error"))
        flow = self.save("调用超时", graph)

        async def delay(*args, **kwargs):
            await asyncio.sleep(10)

        with patch.object(self.server.engine.mcp, "call", side_effect=delay):
            task = self.run_flow(flow, "TEST")
            self.assertEqual(self.result(task)["code"], "CALL_TIMEOUT")

    def test_stock_projection_chart_and_workspace_shutdown(self):
        market = "stock:daily_bars"
        graph = self.graph(binding=market, arguments={"symbol": {"source": "start.message"}, "chart": {"value": True}},
                           outputs=[{"name": "quote_id", "type": "number", "path": ["closes", 1, 1]}])
        flow = self.save("合成行情结果", graph)
        synthetic = {"status": "ok", "source": "合成样本", "symbol": "600519.SH", "as_of": "2026-11-02",
                     "closes": [("2026-10-30", 101.25), ("2026-11-02", 102.50)]}
        with patch("stock_predict_mailer.control.workflow_stock.daily_bars", return_value=synthetic) as fetch:
            task = self.run_flow(flow, "600519.SH")
            self.assertEqual(self.result(task), 102.50)
            self.assertEqual(fetch.call_args.args[1], "sh600519")
            self.assertTrue(any(event["kind"] == "chart" and "合成样本" in event["caption"] for event in self.events(task)))
        (self.server.store.root / "market.json").write_text('{"enabled":false}', encoding="utf-8")
        self.assertFalse(self.directory()["definitions"][market]["available"])
        self.assertFalse(self.validate(flow["graph"])["runnable"])

    def test_prediction_readiness_routes_without_sending_check_details(self):
        graph = {"version": 2, "nodes": [
            node("input", "input"), node("validate", "validation"), node("audit", "tool", tool="facts_audit"),
            node("yes", "analysis"), node("no", "analysis"), node("report", "report"),
        ], "edges": [edge("input", "validate"), edge("validate", "audit"),
                     {**edge("audit", "yes"), "condition": "tool_ready"}, {**edge("audit", "no"), "condition": "tool_not_ready"},
                     edge("yes", "report"), edge("no", "report")]}
        flow = self.save("事实盘点后分支", graph, inputs={"prediction": True, "context": False})
        for expected, params in (("yes", {"context": {k: v for k, v in MockContextAdapter().fetch().items() if k != "chart_data"}}),
                                 ("no", {})):
            task = self.run_flow(flow, "TEST", prediction=MockPredictionAdapter().fetch(), **params)
            self.assertEqual(task["status"]["state"], "completed", task["metadata"])
            executed = {event["step"] for event in self.events(task) if event["kind"] == "step" and event["status"] == "completed"}
            self.assertEqual(executed & {"yes", "no"}, {expected})
        graph["edges"][0]["condition"] = "tool_ready"
        self.assertFalse(self.validate(graph)["runnable"])
