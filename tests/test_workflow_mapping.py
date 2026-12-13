"""Professional tool mapping, dry previews and actual local stdio workflow runs."""
import unittest
from unittest.mock import patch

import test_workflow_nodes as fixtures
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_tools, workflow_paths, workflow_values
from test_workflow_chat import MODE
from test_workflow_nodes import edge, node

URL = "/api/workflows/tools/arguments"


class ToolMappingTests(unittest.TestCase):
    setUp = fixtures.VariableWorkflowTests.setUp
    tearDown = fixtures.VariableWorkflowTests.tearDown
    access = fixtures.VariableWorkflowTests.access
    save = fixtures.VariableWorkflowTests.save
    submit = fixtures.VariableWorkflowTests.submit
    terminal = fixtures.VariableWorkflowTests.terminal
    result = fixtures.VariableWorkflowTests.result
    run_flow = fixtures.VariableWorkflowTests.run_flow

    def prepare(self):
        self.access()
        self.service = self.f.mcp()
        self.binding = self.service["id"] + ":get_context"
        self.store = self.server.store
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = [self.binding]
        self.store.save_settings(settings)
        self.input = node("start", "input", fields=[{"name": "ticker", "type": "text", "required": True}])
        self.lookup = node("fetch", "tool", binding=self.binding, bindings=[{"name": "subject", "source": "start.ticker"}])
        self.cfg = self.lookup["data"]["config"]
        self.graph = {"version": 2, "nodes": [self.input, self.lookup, node("out", "output", source="fetch.value", format="json")],
                      "edges": [edge("start", "fetch"), edge("fetch", "out")]}
        self.payload = {"binding": self.binding, "node": "fetch", "graph": self.graph, "request": {"parameters": {"ticker": "FIXTURE.SZ"}}}
        analysis_tools.record_discovery(self.store, self.service, {"tools": [
            {"name": "get_context", "inputSchema": {"type": "object", "properties": {"subject": {"type": "string"}},
                                                    "required": ["subject"], "additionalProperties": False}}
        ]})

    def preview(self):
        with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError), patch.object(
                self.server.engine.mcp, "call", side_effect=AssertionError):
            response = self.client.post(URL, headers=MODE, json=self.payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def validate(self):
        response = self.client.post("/api/workflows/validate", headers=MODE, json={
            "workflow": {"mode": "custom", "key": "check", "graph": self.graph}})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_preview_matches_actual_execution_and_persisted_mapping(self):
        self.prepare()
        preview = self.preview()
        self.assertEqual(preview["arguments"], {"subject": "FIXTURE.SZ"})
        self.assertFalse(preview["errors"])
        flow = self.save("逐项映射", self.graph)
        self.assertEqual(flow["graph"]["nodes"][1]["data"]["config"]["bindings"], self.cfg["bindings"])
        actual = self.result(self.run_flow(flow, "读取资料", ticker="FIXTURE.SZ"))
        self.assertEqual(actual["subject"], preview["arguments"]["subject"])

    def test_duplicate_missing_and_conflicting_bindings(self):
        self.prepare()
        self.assertTrue(self.validate()["runnable"])
        for fields in ([], self.cfg["bindings"] * 2, [{"name": "subject", "source": "gone.value"}],
                       [{"name": "subject", "source": "out.value"}], [{"name": "bad key", "source": "start.ticker"}]):
            self.cfg["bindings"] = fields
            self.assertFalse(self.validate()["runnable"], fields)
        self.cfg.update(bindings=[{"name": "subject", "source": "start.ticker"}], source="start.ticker")
        self.assertFalse(self.validate()["runnable"])
        del self.cfg["source"]
        self.input["data"]["config"]["fields"].append({"name": "args", "type": "object", "required": True})
        self.graph["edges"][0].update(input="source", field="args")
        self.assertFalse(self.validate()["runnable"])

    def test_object_compatibility_and_hidden_keys(self):
        self.prepare()
        self.input["data"]["config"]["fields"][0]["type"] = "object"
        del self.cfg["bindings"]
        self.cfg["source"] = "start.ticker"
        self.payload["request"]["parameters"]["ticker"] = {"subject": "FIXTURE.SZ", "api_key": "do-not-return"}
        result = self.preview()
        self.assertNotIn("do-not-return", str(result))
        self.assertIn("不接受参数", str(result["errors"]))
        del self.cfg["source"]
        self.graph["edges"][0].update(input="source", field="ticker")
        self.assertEqual(self.preview()["arguments"]["subject"], "FIXTURE.SZ")

    def test_preview_missing_permissions_and_mode(self):
        self.prepare()
        self.assertEqual(self.client.post(URL, headers={"X-Analysis-Mode": "standard"}, json=self.payload).status_code, 403)
        self.payload["request"]["tools"] = []
        self.assertEqual(self.client.post(URL, headers=MODE, json=self.payload).status_code, 403)
        self.store.put("mcp", {**self.service, "enabled": False}, self.service["id"])
        self.assertEqual(self.client.post(URL, headers=MODE, json={"binding": self.binding}).status_code, 403)
        self.assertFalse(self.validate()["runnable"])

    def test_pending_output_is_not_fabricated(self):
        self.prepare()
        self.graph["nodes"].append(node("source", "template", template="{{start.ticker}}"))
        self.graph["edges"].extend([edge("start", "source"), edge("source", "fetch")])
        self.cfg["bindings"][0]["source"] = "source.value"
        result = self.preview()
        self.assertIsNone(result["arguments"])
        self.assertEqual(result["pending"], ["source.value"])

    def test_stock_contract_and_mapping_types(self):
        self.prepare()
        self.cfg["binding"] = self.payload["binding"] = "stock:daily_bars"
        self.assertIn("缺少必填参数", str(self.preview()["errors"]))
        self.cfg["bindings"][0]["name"] = "symbol"
        self.assertFalse(self.preview()["errors"])
        self.cfg["bindings"].append({"name": "chart", "source": "start.ticker"})
        self.assertIn("类型冲突", str(self.preview()["errors"]))

    def test_mapping_must_be_available_on_every_execution_path(self):
        self.prepare()
        graph = fixtures.classification()
        graph["nodes"][4] = self.lookup
        self.cfg["bindings"] = [{"name": "subject", "source": "quote.value"}]
        graph["nodes"][-1]["data"]["config"]["source"] = "fetch.value"
        for link in graph["edges"]:
            for name in ("source", "target"):
                if link[name] == "report":
                    link[name] = "fetch"
        self.graph = graph
        invalid = self.validate()
        self.assertIn("VARIABLE_PATH", [item["code"] for item in invalid["issues"]])
        self.cfg["bindings"][0]["source"] = "start.message"
        self.assertTrue(self.validate()["runnable"])

    def test_replacement_checks_mapped_keys_and_types(self):
        self.prepare()
        self.cfg["binding"] = "removed:get_context"
        body = {"graph": self.graph, "node": "fetch", "before": self.cfg["binding"], "after": self.binding}
        preview = self.client.post("/api/workflows/tools/replacement", headers=MODE, json=body).json()
        self.assertIn("subject ← start.ticker", preview["source"])
        self.assertFalse(preview["errors"])
        self.input["data"]["config"]["fields"][0]["type"] = "number"
        changed = self.client.post("/api/workflows/tools/replacement", headers=MODE, json=body).json()
        self.assertIn("类型冲突", str(changed["errors"]))
        self.assertNotEqual(preview["revision"], changed["revision"])

    def chain(self):
        self.prepare()
        self.row = {"name": "subject", "source": "fetch.value", "path": "facts[0].id"}
        self.graph["nodes"].insert(2, node("second", "tool", binding=self.binding, bindings=[self.row]))
        self.graph["nodes"][-1]["data"]["config"]["source"] = "second.value"
        self.graph["edges"][1:] = [edge("fetch", "second"), edge("second", "out")]
        self.payload["node"] = "second"
        props = {"id": {"type": "string", "example": "hidden-sample"}, "value": {"type": "number"},
                 "access_token": {"type": "string"}}
        analysis_tools.record_discovery(self.store, self.service, {"tools": [{
            "name": "get_context",
            "inputSchema": {"type": "object", "properties": {"subject": {"type": "string"}}, "required": ["subject"]},
            "outputSchema": {"type": "object", "properties": {
                "facts": {"type": "array", "items": {"type": "object", "properties": props}}}},
        }]})

    def test_chain_declared_paths_and_real_stdio_calls(self):
        self.chain()
        info = self.preview()
        self.assertFalse(info["errors"])
        self.assertIsNone(info["arguments"])
        self.assertEqual(info["pending"], ["fetch.value"])
        self.assertIn("fetch.value.facts[0].id", info["source"])
        self.assertIn({"path": "facts[0].id", "types": ["string"]}, info["paths"])
        self.assertNotIn("access_token", str(info))
        self.assertNotIn("hidden-sample", str(info))
        flow = self.save("读取嵌套字段", self.graph)
        self.assertEqual(flow["graph"]["nodes"][2]["data"]["config"]["bindings"][0], self.row)
        actual = self.result(self.run_flow(flow, "串联", ticker="FIXTURE.SZ"))
        self.assertEqual(actual["subject"], "mcp-close")

    def test_trace_captures_only_resolved_metadata(self):
        self.chain()
        run = self.run_flow(self.save("工具追踪", self.graph), "追踪", ticker="FIXTURE.SZ")
        self.assertEqual(self.result(run)["subject"], "mcp-close")
        events = fixtures.VariableWorkflowTests.events(self, run)
        traces = {e["step"]: e["tool_trace"] for e in events if "tool_trace" in e}
        self.assertEqual(set(traces), {"fetch", "second"})
        self.assertEqual(traces["second"], [{**self.row, "state": "resolved", "type": "string"}])
        self.assertNotIn("FIXTURE.SZ", str(traces))
        self.assertNotIn("mcp-close", str(traces))
        self.assertEqual(len([e for e in events if e["kind"] == "tool" and e["status"] == "completed"]), 2)

    def test_trace_reports_lookup_failure_before_second_call(self):
        self.chain()
        self.row["path"] = "facts[999].id"
        run = self.run_flow(self.save("路径失败", self.graph), "追踪", ticker="FIXTURE.SZ")
        self.assertEqual(run["status"]["state"], "failed")
        events = [e for e in fixtures.VariableWorkflowTests.events(self, run) if e.get("step") == "second"]
        self.assertFalse(any(e["kind"] == "tool" for e in events))
        failure = next(e for e in events if e["kind"] == "node_result")
        self.assertEqual(failure["tool_trace"], [{**self.row, "state": "missing"}])
        self.assertEqual(failure["field"], "bindings")
        self.assertEqual(failure["code"], "WORKFLOW_VARIABLE_MISSING")

    def test_trace_whole_object_wire_has_origin_without_raw_values(self):
        self.prepare()
        self.input["data"]["config"]["fields"][0]["type"] = "object"
        self.cfg.pop("bindings")
        self.graph["edges"][0].update(input="source", field="ticker")
        run = self.run_flow(self.save("连线追踪", self.graph), "追踪", ticker={"subject": "FIXTURE.SZ"})
        self.assertEqual(self.result(run)["subject"], "FIXTURE.SZ")
        event = next(e for e in fixtures.VariableWorkflowTests.events(self, run) if "tool_trace" in e)
        self.assertEqual(event["tool_trace"], [{"source": "start.ticker", "count": 1, "state": "resolved", "type": "object"}])

    def test_trace_distinguishes_null_omitted_and_invalid(self):
        rows = [{"name": name, "source": "fetch.value", "path": name, "missing": policy}
                for name, policy in [("blank", "omit"), ("absent", "null"), ("skip", "omit"), ("flag", "error")]]
        cfg = {"bindings": rows}
        trace = []
        data = {"fetch.value": {"blank": None, "flag": False, "secret": "not-in-trace"}}
        args = workflow_values.tool_arguments(cfg, data, {}, "test", trace=trace)
        self.assertEqual(args, {"blank": None, "absent": None, "flag": False})
        self.assertEqual([item["state"] for item in trace], ["resolved", "fallback_null", "omitted", "resolved"])
        self.assertEqual(trace[0]["type"], "null")
        self.assertEqual(trace[-1]["type"], "boolean")
        self.assertNotIn("not-in-trace", str(trace))
        rows[0]["path"] = "blank[0]"
        trace = []
        with self.assertRaises(ServiceError):
            workflow_values.tool_arguments(cfg, data, {}, "test", trace=trace)
        self.assertEqual(trace, [{**rows[0], "state": "wrong_type"}])

    def test_chain_respects_source_scope_and_stale_cache(self):
        self.chain()
        self.graph["nodes"][2]["data"]["config"]["binding"] = self.payload["binding"] = "stock:daily_bars"
        self.row["name"] = "symbol"
        self.payload["request"]["tools"] = []
        self.assertEqual(self.client.post(URL, headers=MODE, json=self.payload).status_code, 403)
        self.payload["request"]["tools"] = [self.binding]
        self.assertFalse(self.preview()["errors"])
        analysis_tools.record_discovery(self.store, self.service, error="offline")
        self.assertIn("运行时确认", str(self.preview()["warnings"]))
        info = self.client.post(URL, headers=MODE, json={"binding": self.binding}).json()
        self.assertEqual(info["paths"], [])
        self.store.put("mcp", {**self.service, "enabled": False}, self.service["id"])
        self.assertEqual(self.client.post(URL, headers=MODE, json=self.payload).status_code, 403)

    def test_chain_array_type_and_missing_warnings(self):
        self.chain()
        self.row.update(path="facts[9].value", missing="omit")
        preview = self.preview()
        self.assertIn("类型冲突", str(preview["errors"]))
        self.assertIn("必填", str(preview["warnings"]))
        self.row.update(path="facts[9].id", missing="null")
        self.assertIn("不接受 null", str(self.preview()["warnings"]))
        self.row.update(path="facts[1].unknown", missing="error")
        self.assertIn("运行时确认", str(self.preview()["warnings"]))

    def test_entry_path_preview_and_runtime_match(self):
        self.prepare()
        self.input["data"]["config"]["fields"][0]["type"] = "list"
        self.cfg["bindings"][0].update(path="[1].标的")
        data = [{"标的": "TEST"}, {"标的": "FIXTURE.SZ"}]
        self.payload["request"]["parameters"]["ticker"] = data
        self.assertEqual(self.preview()["arguments"], {"subject": "FIXTURE.SZ"})
        flow = self.save("数组入口", self.graph)
        self.assertEqual(self.result(self.run_flow(flow, "读取", ticker=data))["subject"], "FIXTURE.SZ")
        self.cfg["bindings"][0].update(path="[2].标的", missing="omit")
        self.assertIn("缺少必填", str(self.preview()["errors"]))
        self.cfg["bindings"][0]["missing"] = "null"
        self.assertIn("类型冲突", str(self.preview()["errors"]))

    def test_validate_malformed_paths_and_wrong_root(self):
        self.prepare()
        row = self.cfg["bindings"][0]
        row["path"] = "id"
        self.assertFalse(self.validate()["runnable"])
        self.input["data"]["config"]["fields"][0]["type"] = "object"
        self.assertTrue(self.validate()["runnable"])
        for path in ["[0]", "a[-1]", "a[*]", "a..b", ".a", "a.", "api_key", "a.__proto__", "q[00]",
                     "constructor", "a[10000]", "a().b", "x." * 8 + "z", "x" * 201, None, [], ""]:
            row["path"] = path
            self.assertFalse(self.validate()["runnable"], path)
        row.update(path="id", missing="default")
        self.assertFalse(self.validate()["runnable"])
        row.pop("path")
        row["missing"] = "omit"
        self.assertFalse(self.validate()["runnable"])

    def test_missing_distinct_from_null_wrong_type_and_unexecuted_branch(self):
        row = {"source": "fetch.value", "name": "v", "path": "facts[0][0].id"}
        cfg = {"bindings": [row]}

        def read(data):
            return workflow_values.tool_arguments(cfg, data, {}, "test")

        absent = {"fetch.value": {"facts": [[]]}}
        with self.assertRaises(ServiceError) as caught:
            read(absent)
        self.assertEqual(caught.exception.code, "WORKFLOW_VARIABLE_MISSING")
        row["missing"] = "null"
        self.assertEqual(read(absent), {"v": None})
        row["missing"] = "omit"
        self.assertEqual(read(absent), {})
        for value in (0, False, None, ""):
            self.assertIs(read({"fetch.value": {"facts": [[{"id": value}]]}})["v"], value)
        for wrong in ({}, {"fetch.value": {"facts": [None]}}, {"fetch.value": {"facts": {}}}):
            with self.assertRaises(ServiceError):
                read(wrong)
        with self.assertRaises(ServiceError):
            workflow_values.template_bindings(cfg, "template", program=True)

    def test_schema_outline_is_bounded(self):
        props = {f"key{i}": {"type": "string"} for i in range(100)}
        self.assertEqual(len(workflow_paths.outline({"properties": props})), 64)
        nested = {"type": "number"}
        for _ in range(10):
            nested = {"type": "array", "items": nested}
        self.assertEqual(len(workflow_paths.outline(nested)), 8)

    def test_large_summary_redacts_before_shortening(self):
        from stock_predict_mailer.control.workflow_values import summarize

        raw = {"value": {"subject": "FIXTURE.SZ", "facts": [{"token": "private-example", "text": "x" * 2000}] * 10}}
        preview = summarize(raw, structured=True)
        self.assertEqual(preview["value"]["subject"], "FIXTURE.SZ")
        self.assertNotIn("private-example", str(preview))
        self.assertIn("另有", str(preview))
        self.assertEqual(len(raw["value"]["facts"]), 10)
