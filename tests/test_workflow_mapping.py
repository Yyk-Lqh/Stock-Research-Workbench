"""Professional tool mapping, dry previews and actual local stdio workflow runs."""
import unittest
from unittest.mock import patch

import test_workflow_nodes as fixtures
from stock_predict_mailer.control import analysis_tools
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

    def test_large_summary_redacts_before_shortening(self):
        from stock_predict_mailer.control.workflow_values import summarize

        raw = {"value": {"subject": "FIXTURE.SZ", "facts": [{"token": "private-example", "text": "x" * 2000}] * 10}}
        preview = summarize(raw, structured=True)
        self.assertEqual(preview["value"]["subject"], "FIXTURE.SZ")
        self.assertNotIn("private-example", str(preview))
        self.assertIn("另有", str(preview))
        self.assertEqual(len(raw["value"]["facts"]), 10)
