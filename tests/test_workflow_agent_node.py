"""API and provider-wire regression for the classic Agent node."""
import json
import unittest
from unittest.mock import AsyncMock, patch

import test_workflow_llm as llm
import test_workflow_nodes as graph
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control import analysis_tools, workflow_tools
from test_workflow_chat import BASE, MODE


class AgentWorkflowTests(unittest.TestCase):
    setUp = llm.LLMWorkflowTests.setUp
    access = llm.LLMWorkflowTests.access
    save = llm.LLMWorkflowTests.save
    submit = llm.LLMWorkflowTests.submit
    terminal = llm.LLMWorkflowTests.terminal
    run_flow = llm.LLMWorkflowTests.run_flow
    events = llm.LLMWorkflowTests.events
    result = llm.LLMWorkflowTests.result
    model = llm.LLMWorkflowTests.model

    def tool(self):
        service = self.f.mcp()
        binding = service["id"] + ":get_context"
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = [binding]
        self.server.store.save_settings(settings)
        return binding

    @staticmethod
    def flow(config, *, output="text", fields=()):
        return {"version": 2, "nodes": [
            graph.node("start", "input", fields=list(fields)),
            graph.node("agent", "analysis", **config),
            graph.node("result", "output", source=f"agent.{output}", format="json"),
        ], "edges": [graph.edge("start", "agent"), graph.edge("agent", "result", output)]}

    @staticmethod
    def prediction_flow(config, failure="stop"):
        agent = graph.node("agent", "analysis", **config)
        agent["data"]["failurePolicy"] = failure
        return {"version": 2, "nodes": [
            graph.node("start", "input"), graph.node("check", "validation"), agent, graph.node("report", "report")
        ], "edges": [{"source": source, "target": target} for source, target in
                     (("start", "check"), ("check", "agent"), ("agent", "report"))]}

    def test_prediction_native_strategy_runs_report_and_keeps_verified_evidence(self):
        model = self.model("prediction-agent", capabilities=["tool_calls"])
        binding = self.tool()
        prediction = MockPredictionAdapter().fetch()
        receipt = {"conclusion_codes": ["MODEL_" + prediction["direction"].upper()],
                   "evidence_ids": ["prediction:" + prediction["prediction_id"]],
                   "uncertainty_codes": [], "delegate_roles": []}
        self.provider.actions = [
            {"content": None, "tool_calls": [{"id": "forecast_call", "type": "function",
                "function": {"name": "tool_1", "arguments": json.dumps({"subject": prediction["subject"]})}}]},
            json.dumps(receipt),
        ]
        config = {"strategy": "function_calling", "shared_model": model["id"], "tools": [binding],
                  "parameters": {"temperature": 0}, "instruction_mode": "jinja2",
                  "instruction": "检查 {{ vars['request.subject'] }}", "template": "复核 {{request.direction}}"}
        flow = self.save("预测 Agent 原生函数", self.prediction_flow(config))
        mcp = self.server.engine.mcp
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}}]})),
              patch.object(mcp, "call", new=AsyncMock(return_value={"raw": "provider_observation"})) as call):
            task = self.run_flow(flow, "预测校验", prediction=prediction)
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        call.assert_awaited_once()
        self.assertEqual(task["artifacts"][0]["parts"][0]["data"]["analysis"]["prediction"], prediction)
        first, final = self.provider.requests
        self.assertEqual(first["temperature"], 0)
        payload = json.loads(first["messages"][-1]["content"])
        self.assertEqual(payload["query"], "复核 " + prediction["direction"])
        self.assertEqual(payload["data"]["task_instruction"], "检查 " + prediction["subject"])
        self.assertEqual(payload["data"]["allowed_evidence_ids"], receipt["evidence_ids"])
        self.assertEqual(final["messages"][-1]["tool_call_id"], "forecast_call")
        events = self.events(task)
        self.assertTrue(any(e["kind"] == "agent_iteration" and e.get("usage", {}).get("total_tokens") == 16 for e in events))
        self.assertTrue(any(e["kind"] == "model" and e.get("model_source") == "shared" for e in events))
        self.assertEqual(next(e["evidence_ids"] for e in events if e["kind"] == "agent_evidence"), receipt["evidence_ids"])
        frozen = next(item for item in task["metadata"]["workflow"]["graph"]["nodes"] if item["id"] == "agent")
        config["contracts"] = {binding: workflow_tools.mcp_catalog(self.server.store)["definitions"][binding]["contract"]}
        self.assertEqual(frozen["data"]["config"], config)

    def test_fixed_agent_single_charge_redacts_model_input_and_reserves_final_answer(self):
        model = self.model("fixed-receipts")
        binding = self.tool()
        store = self.server.store
        settings = store.settings()
        settings["limits"]["max_calls"] = 2
        store.save_settings(settings)
        self.provider.actions = ["<think>excluded-thought</think>已复核"]
        flow = self.save("顺序工具", self.flow({"strategy": "fixed", "model": model["id"], "tools": [binding],
                                            "max_iterations": 9,
                                            "template": "{{start.message}}", "format": "text"}))
        with patch.object(self.server.engine.mcp, "call", new=AsyncMock(return_value={
                "summary": {"count": 0, "token": "excluded-token", "enabled": False}})) as call:
            task = self.run_flow(flow, "测试顺序工具")
            self.assertEqual(self.result(task), "已复核")
            self.assertEqual(task["artifacts"][0]["parts"][0]["data"]["usage"]["calls"], 2)
            request = self.provider.requests[0]["messages"][-1]["content"]
            self.assertIn('"count": 0', request)
            self.assertIn('"enabled": false', request)
            self.assertNotIn("excluded-", request)
            events = self.events(task)
            self.assertNotIn("excluded-", json.dumps(events))
            setup = next(e for e in events if e["kind"] == "agent_strategy")
            self.assertEqual((setup["strategy"], setup["max_iterations"]), ("fixed", 1))
            self.assertGreaterEqual(setup["remaining_tool_calls"], 1)
            frozen = next(n["data"] for n in task["metadata"]["workflow"]["graph"]["nodes"] if n["id"] == "agent")
            self.assertEqual(frozen["config"]["max_iterations"], 9)
            action = next(event for event in events if event["kind"] == "agent_tool")
            self.assertEqual((action["order"], action["status"], action["output_keys"]), (1, "completed", ["summary"]))
            self.assertEqual(action["strategy"], "fixed")
            self.assertGreaterEqual(action["duration_ms"], 0)
            self.assertEqual(next(e["tools_used"] for e in events if e["kind"] == "agent_iteration"), [binding])
            settings["limits"]["max_calls"] = 1
            store.save_settings(settings)
            blocked = self.run_flow(flow, "调用预算不够")
            self.assertEqual(blocked["metadata"]["error"]["code"], "BUDGET_EXHAUSTED")
            call.assert_awaited_once()
            self.assertEqual(len(self.provider.requests), 1)

    def test_native_batch_authorizes_entire_turn_and_replays_ids_in_order(self):
        model = self.model("batch", capabilities=["tool_calls"])
        binding = self.tool()
        flow = self.save("多标的核对", self.flow({"strategy": "function_calling", "model": model["id"], "tools": [binding],
                                            "template": "{{start.message}}", "format": "text"}))
        tools = [{"name": "get_context", "inputSchema": {"type": "object", "properties": {
            "symbol": {"type": "string"}, "api_key": {"type": "string", "default": "excluded-key"}}}}]
        calls = [{"type": "function", "id": name, "function": {"name": "tool_1", "arguments": json.dumps({"symbol": name})}}
                 for name in ("AAA", "BBB")]
        self.provider.actions = [{"content": None, "tool_calls": calls}, "两个标的已复核"]
        mcp = self.server.engine.mcp
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": tools})),
              patch.object(mcp, "call", new=AsyncMock(side_effect=[{"price": 0}, {"price": 1}])) as call):
            task = self.run_flow(flow, "双标的")
            self.assertEqual(self.result(task), "两个标的已复核")
            self.assertEqual([args.args[2] for args in call.await_args_list], [{"symbol": "AAA"}, {"symbol": "BBB"}])
            self.assertNotIn("excluded-key", json.dumps(self.provider.requests))
            messages = self.provider.requests[-1]["messages"]
            self.assertEqual([msg["tool_call_id"] for msg in messages[-2:]], ["AAA", "BBB"])
            self.assertEqual([json.loads(msg["content"])["price"] for msg in messages[-2:]], [0, 1])
            events = self.events(task)
            self.assertEqual([e["order"] for e in events if e["kind"] == "agent_tool"], [1, 2])
            history = self.client.get("/api/memory/tools/history", params={"task": task["id"]}, headers=MODE).json()
            path = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs/{task['id']}"
            response = self.client.get(path, headers=MODE, params={"call": history["items"][0]["event_id"]})
            timeline = response.raise_for_status().json()["timeline"]["items"]
            self.assertEqual([(row["iteration"], row["order"]) for row in timeline], [(1, 1), (1, 2)])
            self.assertTrue(all("retry_of" not in row and "gap" not in row for row in timeline))
            self.assertNotIn("excluded-key", response.text)
            self.assertNotIn("AAA", response.text)
            self.assertEqual(call.await_count, 2)
            self.assertEqual([e["strategy"] for e in events if e["kind"] == "agent_tool"], ["function_calling"] * 2)
            self.assertEqual(next(e["tools_used"] for e in events if e.get("action") == "final"), [binding, binding])
            self.provider.actions = [{"content": None, "tool_calls": calls}]
            constrained = self.submit(flow, {"revision": flow["revision"], "key": "tool-budget", "message": "单次工具额度",
                                             "parameters": {}, "reasoning_effort": "light"})
            self.assertEqual(self.terminal(constrained)["metadata"]["error"]["code"], "TOOL_LIMIT")
            self.assertEqual(call.await_count, 2)
            calls[1]["function"]["name"] = "unlisted"
            self.provider.actions = [{"content": None, "tool_calls": calls}]
            denied = self.run_flow(flow, "拒绝整批调用")
            self.assertEqual(denied["metadata"]["error"]["code"], "FORBIDDEN")
            self.assertEqual(call.await_count, 2)

    def test_react_rechecks_model_and_tool_before_sending_observations(self):
        model = self.model("changed")
        binding = self.tool()
        flow = self.save("授权变化", self.flow({"strategy": "react", "model": model["id"], "tools": [binding],
                                            "template": "{{start.message}}", "format": "text",
                                            "on_error": {"mode": "default", "value": "不可降级"}}))
        mcp = self.server.engine.mcp
        store = self.server.store
        for failure in ("WORKFLOW_PROFILE_CHANGED", "PERMISSION_DENIED"):
            async def changed(*args, failure=failure, **kwargs):
                if failure == "WORKFLOW_PROFILE_CHANGED":
                    store.put("models", {**model, "model": "changed-in-call"}, model["id"])
                else:
                    settings = store.settings()
                    settings["agents"]["main"]["tools"] = []
                    store.save_settings(settings)
                return {"content": "must-not-forward"}

            self.provider.requests.clear()
            self.provider.actions = ['{"tool":"tool_1","arguments":{}}', '{"final":"should not be requested"}']
            with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                    {"name": "get_context", "inputSchema": {"type": "object"}}]})),
                  patch.object(mcp, "call", new=changed)):
                task = self.run_flow(flow, failure)
            self.assertEqual(task["metadata"]["error"]["code"], failure)
            self.assertEqual(len(self.provider.requests), 1)
            self.assertNotIn("must-not-forward", json.dumps(self.events(task)))

    def test_prediction_fixed_checks_discovered_cutoff_and_rejects_live_contract_drift(self):
        binding = self.tool()
        sid = binding.split(":")[0]
        store = self.server.store
        tool = {"name": "get_context", "inputSchema": {"type": "object", "properties": {
            "subject": {"type": "string"}, "as_of": {"type": "string", "format": "date-time"}},
            "required": ["subject", "as_of"]}}
        token = analysis_tools.record_discovery(store, store.get("mcp", sid), {"tools": [tool]})
        analysis_tools.review(store, sid, {"tools": ["get_context"], "discovery_token": token})
        flow = self.save("固定预测资料", self.prediction_flow({"tools": [binding]}, failure="degrade"))
        prediction = MockPredictionAdapter().fetch()

        async def supply(sid, name, arguments, *, before_call, check_contract, **kwargs):
            check_contract(tool)
            before_call()
            self.assertEqual(arguments, {"subject": prediction["subject"], "as_of": prediction["generated_at"]})
            return {"schema_version": "1", "context_id": "mock", "subject": prediction["subject"], "facts": []}

        with patch.object(self.server.engine.mcp, "call", new=supply):
            task = self.run_flow(flow, "截止时间", prediction=prediction)
            self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
            receipt = next(e for e in self.events(task) if e["kind"] == "tool" and e["status"] == "completed")
            self.assertEqual((receipt["tool"], receipt["input_keys"]), (binding, ["subject", "as_of"]))
            tool["description"] = "tool contract changed"
            blocked = self.run_flow(flow, "契约失效", prediction=prediction)
            self.assertEqual(blocked["metadata"]["error"]["code"], "TOOL_CONTRACT_CHANGED")

    def test_stdio_agent_rechecks_role_after_replay_and_preserves_historical_contract(self):
        model = self.model("stdio-replay")
        binding = self.tool()
        sid = binding.split(":")[0]
        root = f"/api/mcp/{sid}"
        found = self.client.post(f"{root}/test")
        self.assertEqual(found.status_code, 200, found.text)
        review = {"tools": ["get_context"], "discovery_token": found.json()["discovery_token"]}
        self.client.post(f"{root}/tool-review", json=review).raise_for_status()
        fields = [{"name": "arguments", "type": "object", "required": True}]
        config = {"strategy": "fixed", "model": model["id"], "tools": [binding], "source": "start.arguments",
                  "template": "{{start.message}}", "format": "text"}
        flow = self.save("本机合成资料", self.flow(config, fields=fields))
        runs = f"{BASE}/{flow['id']}/runs"
        parameters = {"arguments": {"subject": "DEMO.SZ"}}
        self.provider.actions = ["已核对模拟资料", "恢复调用"]
        first = self.run_flow(flow, "核对合成资料", **parameters)
        self.assertEqual(self.result(first), "已核对模拟资料")
        self.assertIn("mcp-close", self.provider.requests[0]["messages"][-1]["content"])
        enrolled = first["metadata"]["workflow"]["graph"]["nodes"][1]["data"]["config"]["contracts"]
        self.assertEqual(list(enrolled), [binding])
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = []
        self.server.store.save_settings(settings)
        payload = {"revision": flow["revision"], "key": "revoked", "message": "拒绝", "parameters": parameters}
        denied = self.client.post(runs, headers=MODE, json=payload)
        self.assertEqual(denied.status_code, 403, denied.text)
        self.assertEqual(denied.json()["error"]["code"], "PERMISSION_DENIED")
        self.assertEqual(len(self.provider.requests), 1)
        settings["agents"]["main"]["tools"] = [binding]
        self.server.store.save_settings(settings)
        self.assertEqual(self.result(self.run_flow(flow, "恢复授权", **parameters)), "恢复调用")
        profile = self.server.store.get("mcp", sid)
        self.server.store.put("mcp", {**profile, "enabled": False}, sid)
        history = self.client.get(f"{runs}/{first['id']}", headers=MODE).json()
        self.assertEqual(history["version"], flow["revision"])
        self.assertEqual(history["task"]["metadata"]["workflow"]["graph"], flow["graph"])
        self.assertEqual(self.result(history["task"]), "已核对模拟资料")
        self.access()
        self.assertEqual(self.client.get(f"{runs}/{first['id']}", headers=MODE).status_code, 404)

    def test_prediction_react_invalid_evidence_degrades_without_accepting_it(self):
        model = self.model("react-forecast", native=False)
        self.provider.actions = [json.dumps({"final": {"conclusion_codes": ["VERIFY"], "evidence_ids": ["fabricated"],
                                                       "uncertainty_codes": [], "delegate_roles": []}})]
        value = self.prediction_flow({"strategy": "react", "model": model["id"], "max_iterations": 3}, failure="degrade")
        flow = self.save("预测 Agent 证据校验", value)
        task = self.run_flow(flow, "预测校验", prediction=MockPredictionAdapter().fetch())
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        self.assertTrue(any(e["kind"] == "agent_failure" and e.get("code") == "INVALID_AGENT_RESULT" for e in self.events(task)))
        self.assertNotIn("tools", self.provider.requests[0])
        self.assertIn("INVALID_AGENT_RESULT", str(task["artifacts"][0]["parts"][0]["data"]["analysis"]["limitations"]))

    def test_function_calling_sends_native_schema_and_replays_usage(self):
        model = self.model("native-agent", capabilities=["tool_calls"])
        binding = self.tool()
        schema = {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]}
        self.provider.actions = [
            {"content": None, "tool_calls": [{"id": "call_one", "type": "function",
                                              "function": {"name": "tool_1", "arguments": '{"count":0}'}}]},
            "已读取资料",
        ]
        value = self.flow({"strategy": "function_calling", "model": model["id"], "tools": [binding],
                           "instruction": "主题 {{ vars['start.message'] }}", "instruction_mode": "jinja2",
                           "template": "查询：{{start.message}}", "format": "text", "max_iterations": 3,
                           "parameters": {"temperature": 0}}, output="text")
        flow = self.save("原生工具执行", value)
        mcp = self.server.engine.mcp
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                {"name": "get_context", "description": "Read context", "inputSchema": schema}]})) as discover,
              patch.object(mcp, "call", new=AsyncMock(return_value={"count": 0, "token": "sensitive-fixture"})) as call):
            task = self.run_flow(flow, "主题 A")
        self.assertEqual(self.result(task), "已读取资料")
        discover.assert_awaited_once()
        self.assertEqual(call.await_args.args[2], {"count": 0})
        first, followup = self.provider.requests
        self.assertEqual(first["tools"][0]["function"]["parameters"], schema)
        self.assertEqual(first["temperature"], 0)
        self.assertEqual(first["messages"][-2:], [{"role": "system", "content": "主题 主题 A"},
                                                  {"role": "user", "content": "查询：主题 A"}])
        self.assertEqual(followup["messages"][-1]["tool_call_id"], "call_one")
        self.assertEqual(followup["messages"][-1]["role"], "tool")
        self.assertNotIn("sensitive-fixture", followup["messages"][-1]["content"])
        setup = next(e for e in self.events(task) if e["kind"] == "agent_strategy")
        self.assertEqual((setup["strategy"], setup["max_iterations"]), ("function_calling", 3))
        steps = [e for e in self.events(task) if e["kind"] == "agent_iteration"]
        self.assertEqual([e["action"] for e in steps], ["tool", "final"])
        self.assertEqual(steps[-1]["usage"]["total_tokens"], 16)

    def test_two_agent_rounds_are_not_retries_in_saved_run(self):
        model = self.model("two-turn", capabilities=["tool_calls"])
        binding = self.tool()
        self.provider.actions = [{"content": None, "tool_calls": [
            {"id": name, "type": "function", "function": {"name": "tool_1", "arguments": "{}"}}
        ]} for name in ("one", "two")] + ["已复核"]
        flow = self.save("连续复核", self.flow({"strategy": "function_calling", "model": model["id"], "tools": [binding],
                                            "template": "{{start.message}}", "format": "text", "max_iterations": 3}))
        mcp = self.server.engine.mcp
        tools = [{"name": "get_context", "inputSchema": {"type": "object", "properties": {}}}]
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": tools})),
              patch.object(mcp, "call", new=AsyncMock(return_value={"note": "PRIVATE_RESULT"})) as call):
            task = self.run_flow(flow, "PRIVATE_INPUT")
            self.assertEqual(self.result(task), "已复核")
            path = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs/{task['id']}"
            run = self.client.get(path, headers=MODE).raise_for_status().json()
            agent = next(row for row in run["trace"] if row["id"] == "agent")
            self.assertEqual((agent["calls"], agent["retries"]), (2, 0))
            self.assertEqual((agent["models"], agent["tokens"]), (3, 3 * 8))
            response = self.client.get(path, headers=MODE, params={"call": agent["call"]}).raise_for_status()
            self.assertNotIn("PRIVATE", response.text)
            items = response.json()["timeline"]["items"]
            self.assertEqual([row["iteration"] for row in items], [1, 2])
            self.assertTrue(all("retry_of" not in row for row in items))
            self.assertEqual((call.await_count, len(self.provider.requests)), (2, 3))

    def test_react_limit_activates_only_error_port(self):
        model = self.model("react-agent", native=False)
        binding = self.tool()
        nodes = self.flow({"strategy": "react", "model": model["id"], "tools": [binding],
                           "template": "{{start.message}}", "format": "text", "max_iterations": 1,
                           "on_error": {"mode": "branch"}})
        nodes["nodes"].append(graph.node("error", "output", source="agent.error", format="json"))
        nodes["edges"].append(graph.edge("agent", "error", "error"))
        self.provider.actions = ['{"tool":"tool_1","arguments":{}}']
        flow = self.save("ReAct 异常分支", nodes)
        mcp = self.server.engine.mcp
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}}]})),
              patch.object(mcp, "call", new=AsyncMock()) as call):
            task = self.run_flow(flow, "超出迭代上限")
        call.assert_not_awaited()
        self.assertEqual(self.result(task)["code"], "WORKFLOW_AGENT_LIMIT")
        self.assertNotIn("tools", self.provider.requests[0])
        self.assertTrue(any(e.get("step") == "result" and e.get("status") == "skipped" for e in self.events(task)))
        self.assertTrue(any(e["kind"] == "model_exit" and e["selected"] == "error" for e in self.events(task)))

    def test_allowed_tools_cannot_add_disabled_tool(self):
        model = self.model("restricted-agent")
        binding = self.tool()
        value = self.flow({"strategy": "react", "model": model["id"], "tools": [binding], "disabled_tools": [binding],
                           "allowed_tools": "allowed.value", "template": "{{start.message}}", "format": "text"})
        value["nodes"].append(graph.node("allowed", "aggregate", sources=["start.message"], empty="error"))
        value["edges"] = [graph.edge("start", "allowed"), graph.edge("allowed", "agent"), value["edges"][1]]
        flow = self.save("限制工具范围", value)
        task = self.run_flow(flow, binding)
        self.assertEqual(task["metadata"]["error"]["code"], "FORBIDDEN")
        self.assertEqual(self.provider.requests, [])

    def test_missing_native_capability_rejects_save(self):
        model = self.model("non-native")
        value = self.flow({"strategy": "function_calling", "model": model["id"], "template": "test", "format": "text"})
        blocked = self.client.post(BASE, headers=MODE, json={"name": "不兼容模型", "graph": value})
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(blocked.json()["error"]["code"], "PARAMETER_UNSUPPORTED")

    def test_existing_json_field_keeps_its_port_when_adopting_agent_settings(self):
        model = self.model("legacy-agent")
        config = {"model": model["id"], "template": "复核 {{start.message}}", "format": "json",
                  "fields": [{"name": "text", "type": "number", "required": True}]}
        self.provider.actions = ['{"text":0}', '{"text":0}']
        old = self.save("旧版 Agent 字段", self.flow(config))
        old_task = self.run_flow(old, "确认旧配置")
        self.assertEqual(self.result(old_task), 0)
        graph_with_settings = self.flow({**config, "strategy": "fixed"})
        graph_with_settings["nodes"].append(graph.node("rendered", "output", source="agent._agent_text", format="json"))
        graph_with_settings["edges"].append(graph.edge("agent", "rendered", "_agent_text"))
        new = self.save("启用 Agent 设置", graph_with_settings)
        task = self.run_flow(new, "确认新配置")
        self.assertEqual(self.result(task), 0)
        results = task["artifacts"][0]["parts"][0]["data"]["workflow_outputs"]
        self.assertEqual(results[1]["value"], '{"text":0}')
        frozen = old_task["metadata"]["workflow"]["graph"]
        self.assertNotIn("strategy", frozen["nodes"][1]["data"]["config"])
