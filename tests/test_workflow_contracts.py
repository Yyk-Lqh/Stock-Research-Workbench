"""Local-only checks for candidate MCP bindings on the professional canvas."""
import unittest
from unittest.mock import patch

import test_workflow_chat as fixtures
from stock_predict_mailer.control import analysis_tools
from test_workflow_chat import MODE
from test_workflow_nodes import edge, node

URL = "/api/workflows/tools/replacement"


class ContractTests(unittest.TestCase):
    setUp = fixtures.WorkflowChatTests.setUp
    tearDown = fixtures.WorkflowChatTests.tearDown
    access = fixtures.WorkflowChatTests.access

    def prepare(self):
        self.access()
        self.store = self.server.store
        self.old = self.f.mcp()
        self.new = self.f.mcp()
        self.before = self.old["id"] + ":get_context"
        self.after = self.new["id"] + ":get_context"
        settings = self.store.settings()
        settings["agents"]["main"]["tools"] = [self.before, self.after]
        self.store.save_settings(settings)
        self.lookup = node("lookup", "tool", binding=self.before, source="start.args")
        self.graph = {
            "version": 2,
            "nodes": [
                node("start", "input", fields=[{"name": "args", "type": "object"}, {"name": "amount", "type": "number"}]),
                self.lookup,
                node("report", "output", fields=[{"name": "context", "type": "object", "source": "lookup.value"}]),
            ],
            "edges": [edge("start", "lookup"), edge("lookup", "report")],
        }
        self.payload = {"graph": self.graph, "node": "lookup", "before": self.before, "after": self.after}

    def discover(self, service, field="subject", kind="string", output="facts", **extra):
        tool = {"name": "get_context", "inputSchema": {
            "type": "object", "properties": {field: {"type": kind, **extra}}, "required": [field], "additionalProperties": False},
            "outputSchema": {"type": "object", "properties": {output: {"type": "array", "description": "private-output-example"}}}}
        return analysis_tools.record_discovery(self.store, service, {"tools": [tool]})

    def inspect(self):
        with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError), patch.object(
            self.server.engine.mcp, "call", side_effect=AssertionError
        ):
            result = self.client.post(URL, json=self.payload, headers=MODE)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_rebind_requires_stale_pin_review_and_current_access(self):
        self.prepare()
        self.payload.update(after=self.before, rebind=True)
        cfg = self.lookup["data"]["config"]

        def status():
            return self.client.post(URL, json=self.payload, headers=MODE).status_code

        self.assertEqual(status(), 400)
        cfg["contracts"] = {self.before: "a" * 64}
        self.assertEqual(status(), 403)
        token = self.discover(self.old)
        self.assertEqual(status(), 403)
        analysis_tools.review(self.store, self.old["id"], {"tools": ["get_context"], "discovery_token": token})
        info = self.inspect()
        self.assertFalse(info["errors"])
        self.assertIn("旧版指纹", str(info["warnings"]))
        self.assertNotIn("private-output-example", str(info))
        self.assertRegex(info["current_contract"], r"^[a-f0-9]{64}$")
        cfg["outputs"] = [{"name": "summary", "type": "text", "path": ["facts"]}]
        self.assertIn("所选输出类型", str(self.inspect()["errors"]))
        cfg["outputs"][0]["type"] = "list"
        self.assertFalse(self.inspect()["errors"])
        del cfg["outputs"]
        cfg["contracts"][self.before] = info["current_contract"]
        self.assertEqual(status(), 400)
        cfg["contracts"][self.before] = "b" * 64
        self.assertNotEqual(self.inspect()["revision"], info["revision"])
        cfg["source"] = "start.amount"
        self.assertIn("必须是对象", str(self.inspect()["errors"]))
        self.lookup["data"].update(type="analysis", config={"tools": [self.before], "strategy": "react",
                                                            "contracts": cfg["contracts"]})
        self.assertFalse(self.inspect()["errors"])
        self.lookup["data"]["config"]["disabled_tools"] = [self.before]
        self.assertEqual(status(), 400)
        self.lookup["data"]["config"]["disabled_tools"] = []
        self.discover(self.old, field="ticker")
        self.assertEqual(status(), 403)

    def test_dynamic_object_and_output_changes_do_not_leak_examples(self):
        self.prepare()
        self.discover(self.old)
        self.discover(self.new, output="prices", default="private-input-example")
        info = self.inspect()
        self.assertEqual(info["downstream"], ["report"])
        self.assertEqual(info["inputs"], [{"name": "subject", "types": ["string"], "required": True}])
        self.assertEqual(info["outputs"][0]["name"], "prices")
        self.assertIn("facts", str(info["warnings"]))
        self.assertIn("运行时", str(info["warnings"]))
        self.assertNotIn("private-", str(info))
        self.assertFalse(info["errors"])
        self.discover(self.new, output="prices", default="new-default")
        self.assertNotEqual(info["revision"], self.inspect()["revision"])

    def test_empty_object_and_invalid_source(self):
        self.prepare()
        self.discover(self.new)
        cfg = self.lookup["data"]["config"]
        del cfg["source"]
        self.assertIn("缺少必填参数", str(self.inspect()["errors"]))
        cfg["source"] = "start.amount"
        self.assertIn("必须是对象", str(self.inspect()["errors"]))
        cfg["source"] = "start.missing"
        self.assertIn("找不到参数", str(self.inspect()["errors"]))
        cfg["source"] = "start.args"
        self.graph["edges"].clear()
        self.assertIn("不在当前节点上游", str(self.inspect()["errors"]))

    def test_typed_aggregate_wired_port_takes_precedence(self):
        self.prepare()
        self.discover(self.new)
        item = {"name": "subject", "source": "start.amount"}
        self.graph["nodes"].append(node("params", "aggregate", mode="object", empty="error", entries=[item]))
        self.graph["edges"].append(edge("start", "params"))
        self.graph["edges"].append({**edge("params", "lookup"), "input": "source"})
        result = self.inspect()
        self.assertIn("params.value", result["source"])
        self.assertIn("subject ← start.amount", result["source"])
        self.assertIn("类型冲突", str(result["errors"]))
        item["source"] = "start.message"
        self.assertFalse(self.inspect()["errors"])
        item["name"] = "other"
        self.assertIn("不接受参数", str(self.inspect()["errors"]))

    def test_discovery_absent_stale_missing_or_failed(self):
        self.prepare()
        self.assertIn("测试与发现", str(self.inspect()["warnings"]))
        analysis_tools.record_discovery(self.store, self.new, {"tools": []})
        self.assertTrue(self.inspect()["errors"])
        analysis_tools.record_discovery(self.store, self.new, error="do-not-expose")
        result = self.inspect()
        self.assertNotIn("do-not-expose", str(result))
        self.assertIn("失效", str(result["warnings"]))
        self.discover(self.new)
        self.store.put("mcp", {**self.new, "args": ["changed"]}, self.new["id"])
        self.assertFalse(self.inspect()["inputs"])

    def test_scope_and_current_permissions(self):
        self.prepare()
        self.assertEqual(self.client.post(URL, json=self.payload, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        for invalid in ({"node": "missing"}, {"before": self.after}, {"after": "invalid"}):
            response = self.client.post(URL, json={**self.payload, **invalid}, headers=MODE)
            self.assertGreaterEqual(response.status_code, 400)
            self.assertLess(response.status_code, 500)
        self.store.put("mcp", {**self.new, "enabled": False}, self.new["id"])
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 403)

    def test_dynamic_agent_and_prediction_retrieval_are_distinct(self):
        self.prepare()
        self.discover(self.new, field="other")
        self.lookup["data"].update(type="analysis", config={"tools": [self.before], "strategy": "react"})
        result = self.inspect()
        self.assertFalse(result["errors"])
        self.assertIn("模型", result["source"])
        self.graph["nodes"][0]["data"]["config"] = {}
        self.lookup["data"].update(type="retrieval", config={"binding": self.before})
        self.assertIn("缺少必填参数", str(self.inspect()["errors"]))

    def test_replacement_detects_nested_changes_for_mapped_consumers(self):
        self.prepare()
        self.discover(self.old)
        row = {"name": "subject", "source": "lookup.value", "path": "facts[2].id"}
        self.graph["nodes"].append(node("detail", "tool", binding=self.before, bindings=[row]))
        self.graph["edges"].append(edge("lookup", "detail"))
        self.discover(self.new)
        self.assertIn("facts[2].id", str(self.inspect()["warnings"]))

        def check(kind):
            item = {"type": "object", "properties": {"id": {"type": kind}}}
            output = {"type": "object", "properties": {"facts": {"type": "array", "items": item}}}
            analysis_tools.record_discovery(self.store, self.new, {"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}, "outputSchema": output}]})
            return self.inspect()

        self.assertIn("facts[2].id 类型冲突", str(check("number")["errors"]))
        self.assertFalse(check("string")["errors"])
        self.graph["nodes"][-1]["data"]["enabled"] = False
        self.assertFalse(check("number")["errors"])

    def test_whole_object_transfer_and_downstream_revision(self):
        self.prepare()
        self.discover(self.old)
        self.graph["nodes"].append(node("next", "tool", binding=self.before, source="lookup.value"))
        self.graph["edges"].append(edge("lookup", "next"))

        def output(shape):
            analysis_tools.record_discovery(self.store, self.new, {"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}, "outputSchema": shape}
            ]})

        output({"type": "object", "properties": {"price": {"type": "number"}}, "additionalProperties": False})
        self.assertIn("下游 next · 缺少必填字段", str(self.inspect()["errors"]))
        output({"type": "object", "properties": {"subject": {"type": "number"}}})
        self.assertIn("字段类型冲突", str(self.inspect()["errors"]))
        output({"type": "object", "properties": {"subject": {"type": "string"}}})
        previous = self.inspect()
        self.assertFalse(previous["errors"])
        self.assertIn("不保证提供", str(previous["warnings"]))
        self.discover(self.old, field="code")
        self.assertNotEqual(self.inspect()["revision"], previous["revision"])

    def test_upstream_output_contract_and_non_data_edges(self):
        self.prepare()
        self.discover(self.new)
        self.discover(self.old, output="subject")
        self.graph["nodes"].append(node("upstream", "tool", binding=self.before, source="start.args"))
        self.graph["edges"].append({**edge("upstream", "lookup"), "input": "source"})
        self.graph["nodes"].append(node("other", "tool", binding=self.before, source="start.args"))
        self.graph["edges"].append(edge("lookup", "other"))
        result = self.inspect()
        self.assertIn("上游 upstream · 字段类型冲突", str(result["errors"]))
        self.assertNotIn("other", result["downstream"])

    def test_agent_disabled_duplicate_and_malformed_drafts(self):
        self.prepare()
        self.lookup["data"].update(type="analysis", config={"tools": [self.before, self.after], "disabled_tools": [self.after]})
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 400)
        self.lookup["data"].update(type="tool", config={"binding": self.before})
        self.graph["edges"].append({**edge("missing", "lookup"), "input": "source"})
        self.assertEqual(self.client.post(URL, json=self.payload, headers=MODE).status_code, 400)
