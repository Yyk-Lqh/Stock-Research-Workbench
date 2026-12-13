"""OpenAPI 本地模拟，使用真实 stdio、控制接口与本地模拟模型。"""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

import test_workflow_agent_node as agents
import test_workflow_llm as llm
from mcp_server import openapi_mock as mock
from test_workflow_chat import MODE
from test_workflow_nodes import edge, node

QUOTE = {"symbol": "DEMO.SZ", "days": 3, "X-Region": "demo"}
API = "/api/mcp/presets/openapi-mock"


class MockSchemaTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "规范.json"
        self.doc = yaml.safe_load(mock.DEMO.read_text(encoding="utf-8"))

    def test_json_matches_yaml_and_encodes_path(self):
        self.path.write_text(json.dumps(self.doc), encoding="utf-8")
        original, copy = mock.load(mock.DEMO), mock.load(self.path)
        self.assertNotEqual(original[0], copy[0])
        self.assertEqual(original[1], copy[1])
        params = self.doc["paths"]["/quotes/{symbol}"]["parameters"]
        del params[0]["schema"]["enum"]
        self.path.write_text(json.dumps(self.doc), encoding="utf-8")
        op = mock.load(self.path)[1]["demo_quote"]
        self.assertEqual(op.run({"symbol": "ab/c&d?"})["request"]["path"], "/quotes/ab%2Fc%26d%3F")

    def test_invalid_contracts_blocked(self):
        entries = self.doc["paths"]["/quotes/{symbol}"]
        for invalid in ("write", "security", "secret", "body", "remote", "wrong-example", "duplicate", "unsafe-pattern", "unmatched"):
            with self.subTest(invalid=invalid):
                doc = deepcopy(self.doc)
                item = doc["paths"]["/quotes/{symbol}"]
                op = item["get"]
                response = op["responses"]["200"]["content"]["application/json"]
                if invalid == "write":
                    item["post"] = op
                elif invalid == "security":
                    doc["security"] = [{"basic": []}]
                elif invalid == "secret":
                    op["parameters"][1]["name"] = "Authorization"
                elif invalid == "body":
                    op["requestBody"] = {}
                elif invalid == "remote":
                    response["schema"] = {"$ref": "https://example.invalid/schema"}
                elif invalid == "wrong-example":
                    response["example"]["close"] = "wrong"
                elif invalid == "duplicate":
                    doc["paths"]["/other/{symbol}"] = entries
                elif invalid == "unsafe-pattern":
                    response["schema"]["properties"]["symbol"]["pattern"] = "a"
                elif invalid == "unmatched":
                    item["parameters"][0]["name"] = "wrong"
                self.path.write_text(json.dumps(doc), encoding="utf-8")
                with self.assertRaises(ValueError):
                    mock.load(self.path)

    def test_reject_ambiguous_or_complex_input(self):
        for extension, raw in (("json", '{"a": 1, "a": 2}'), ("yaml", 'a: b\na: c'), ("yaml", "a: &a [*a]"),
                               ("yaml", "[" * 28 + "]" * 28), ("yaml", "a: !!str hello"),
                               ("json", " " * (mock.LIMIT + 1))):
            path = self.path.with_suffix("." + extension)
            path.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError):
                mock.load(path)


class OpenAPIMockTests(unittest.TestCase):
    setUp = llm.LLMWorkflowTests.setUp
    access = llm.LLMWorkflowTests.access
    save = llm.LLMWorkflowTests.save
    submit = llm.LLMWorkflowTests.submit
    terminal = llm.LLMWorkflowTests.terminal
    run_flow = llm.LLMWorkflowTests.run_flow
    events = llm.LLMWorkflowTests.events
    result = llm.LLMWorkflowTests.result
    model = llm.LLMWorkflowTests.model

    def install(self):
        response = self.client.post(API, json={})
        response.raise_for_status()
        summary = response.json()
        self.assertEqual(summary["operations"][0]["required"], ["symbol"])
        self.assertNotIn("12.5", response.text)
        request = {"sha256": summary["sha256"]}
        result = self.client.post(API, json=request).json()
        self.assertTrue(result["created"])
        profile = result["profile"]
        sid, name = profile["id"], "demo_quote"
        root = "/api/mcp/" + sid
        self.assertEqual(profile["allowed_tools"], [])
        denied = self.client.post(root + "/call", json={"tool": name, "arguments": QUOTE})
        self.assertEqual(denied.json()["error"]["code"], "PERMISSION_DENIED")
        found = self.client.post(root + "/test", json={})
        self.assertEqual(found.status_code, 200, found.text)
        self.assertEqual(found.json()["tools"][0]["name"], name)
        granted = {**profile, "allowed_tools": [name], "effects": {name: "read"}}
        self.client.put(root, json=granted).raise_for_status()
        self.client.post(root + "/tool-review", json={"tools": [name], "discovery_token": found.json()["discovery_token"]}).raise_for_status()
        duplicate = self.client.post(API, json=request).json()
        self.assertFalse(duplicate["created"])
        self.assertEqual(duplicate["profile"]["id"], sid)
        self.assertEqual(duplicate["profile"]["allowed_tools"], [name])
        binding = f"{sid}:{name}"
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = [binding]
        self.server.store.save_settings(settings)
        return binding, root

    def test_file_pinning_and_failure_without_revealing_file(self):
        path = self.f.root / "股票 样本.yaml"
        path.write_bytes(mock.DEMO.read_bytes())
        body = {"path": str(path)}
        before = self.server.store.list("mcp")
        preview = self.client.post(API, json=body).json()
        body["sha256"] = preview["sha256"]
        self.assertEqual(self.server.store.list("mcp"), before)
        path.write_bytes(mock.DEMO.read_bytes() + b"\n")
        self.assertEqual(self.client.post(API, json=body).json()["error"]["code"], "CONFIG_CONFLICT")
        path.write_bytes(mock.DEMO.read_bytes())
        profile = self.client.post(API, json=body).json()["profile"]
        path.write_bytes(mock.DEMO.read_bytes() + b"\n")
        result = self.client.post(f"/api/mcp/{profile['id']}/test", json={})
        self.assertEqual(result.json()["error"]["code"], "MCP_UNAVAILABLE")
        path.write_text("secret: private-value", encoding="utf-8")
        rejected = self.client.post(API, json=body)
        self.assertNotIn("private-value", rejected.text)
        self.assertEqual(rejected.json()["error"]["code"], "OPENAPI_SCHEMA")
        for value in ("relative.json", "//host/share.json", str(path.with_suffix(".txt"))):
            self.assertEqual(self.client.post(API, json={"path": value}).json()["error"]["code"], "INVALID_INPUT")

    def test_mock_never_accepts_mail_resources_or_secrets(self):
        preview = self.client.post(API, json={}).json()
        profile = self.client.post(API, json={"sha256": preview["sha256"]}).json()["profile"]
        root = "/api/mcp/" + profile["id"]
        for change in ({"effects": {"demo_quote": "email"}}, {"allowed_resources": ["demo://data"]},
                       {"env": {"DEMO": "private-value"}}, {"auth_token": "private-value"}):
            reply = self.client.put(root, json={**profile, **change})
            self.assertEqual(reply.json()["error"]["code"], "PERMISSION_DENIED")
            self.assertNotIn("private-value", reply.text)
        self.assertEqual(self.client.get(root).json(), profile)

    def test_mock_workflow_history_and_revocation(self):
        binding, root = self.install()
        wrong = self.client.post(root + "/call", json={"tool": "demo_quote", "arguments": {**QUOTE, "days": 6}})
        self.assertEqual(wrong.json()["error"]["code"], "INVALID_TOOL_DATA")
        flow = self.save("本地模拟行情", {"version": 2, "nodes": [
            node("start", "input", fields=[]),
            node("quote", "tool", binding=binding, arguments={"symbol": {"source": "start.message"},
                 "days": {"value": 3}, "X-Region": {"value": "demo"}}),
            node("end", "output", format="json", source="quote.value"),
        ], "edges": [edge("start", "quote"), edge("quote", "end")]})
        task = self.run_flow(flow, "DEMO.SZ")
        result = self.result(task)
        self.assertTrue(result["synthetic"])
        self.assertEqual(result["data"]["close"], 12.5)
        self.assertEqual(result["request"], {"method": "GET", "path": "/quotes/DEMO.SZ?days=3", "headers": {"X-Region": "demo"}})
        history = f"/api/memory/tools/{binding}/history"
        self.assertEqual(self.client.get(history, headers=MODE).json()["items"][0]["task"], task["id"])
        self.assertEqual(self.client.get(history).json()["items"], [])
        profile = self.client.get(root).json()
        self.client.put(root, json={**profile, "allowed_tools": [], "effects": {}}).raise_for_status()
        blocked = self.client.post(root + "/call", json={"tool": "demo_quote", "arguments": QUOTE})
        self.assertEqual(blocked.json()["error"]["code"], "PERMISSION_DENIED")

    def test_agent_reads_labelled_simulation(self):
        binding, _ = self.install()
        model = self.model("local-openapi", native=False)
        config = {"strategy": "react", "model": model["id"], "tools": [binding],
                  "template": "{{start.message}}", "format": "text"}
        flow = self.save("本地模拟工具协同", agents.AgentWorkflowTests.flow(config))
        self.provider.actions = [json.dumps({"tool": "tool_1", "arguments": QUOTE}), '{"final":"合成样例"}']
        task = self.run_flow(flow, "读取示例")
        self.assertEqual(self.result(task), "合成样例")
        feedback = self.provider.requests[-1]["messages"][-1]["content"]
        self.assertIn("synthetic", feedback)
        self.assertIn("12.5", feedback)
        self.assertEqual([event["tool"] for event in self.events(task) if event["kind"] == "agent_tool"], [binding])
