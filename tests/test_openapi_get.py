"""真实回环 HTTP 与隔离的 MCP 子进程验收，仅传输合成数据。"""
import asyncio
import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

import test_workflow_agent_node as agents
import test_workflow_llm as llm
from mcp_server import openapi_mock as spec
from stock_predict_mailer.naming import env_key
from test_openapi_mock import API, QUOTE
from test_workflow_chat import MODE
from test_workflow_nodes import edge, node

PORT_KEY = env_key("OPENAPI_TEST_PORT")
DATA = b'{"symbol":"DEMO.SZ","close":19.75}'


class Quotes(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self.server.calls.append((self.path, dict(self.headers)))
        code, media, body = self.server.reply
        if self.server.delay:
            time.sleep(self.server.delay)
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "/never")
        self.send_header("Content-Type", media)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


def start_quotes():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Quotes)
    server.calls = []
    server.reply = (200, "application/json", DATA)
    server.delay = 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class LocalGetTests(unittest.TestCase):
    def setUp(self):
        self.quotes = start_quotes()
        self.addCleanup(self.quotes.server_close)
        self.addCleanup(self.quotes.shutdown)
        self.port = self.quotes.server_port
        self.enterContext(patch.dict(os.environ, {PORT_KEY: str(self.port)}))

    def test_strict_status_media_json_schema_size_and_timeout(self):
        op = spec.load(spec.DEMO, port=self.port)[1]["demo_quote"]
        for code, media, body in [
            (302, "application/json", DATA), (500, "application/json", b"private-value"),
            (200, "text/plain", DATA), (200, "application/json", b" " * (spec.LIMIT + 1) + DATA),
            (200, "application/json", b'{"symbol":"x","close":1,"close":2}'),
            (200, "application/json", b'{"symbol":"x","close":NaN}'),
            (200, "application/json", b'{"symbol":"private-value","close":"x"}'),
            (200, "application/json", b'{"symbol":"Bearer private-value","close":3}'),
        ]:
            self.quotes.reply = code, media, body
            with self.subTest(code=code, media=media, size=len(body)), self.assertRaises(spec.SpecError) as error:
                asyncio.run(op.get(QUOTE))
            self.assertNotIn("private-value", str(error.exception))
        self.assertEqual(len(self.quotes.calls), 8)
        self.quotes.delay = .25
        self.quotes.reply = (200, "application/json", DATA)
        with patch.object(spec, "GET_TIMEOUT", .1), self.assertRaises(spec.SpecError):
            asyncio.run(op.get(QUOTE))

    def test_route_and_header_restrictions_ignore_servers_and_allow_no_example(self):
        folder = self.enterContext(TemporaryDirectory())
        path = Path(folder) / "quote.json"
        doc = yaml.safe_load(spec.DEMO.read_text(encoding="utf-8"))
        doc["servers"] = [{"url": "https://not-used.invalid"}]
        entry = doc["paths"]["/quotes/{symbol}"]
        del entry["get"]["responses"]["200"]["content"]["application/json"]["example"]
        del entry["parameters"][0]["schema"]["enum"]
        for name in ("Host", "Content-Length", "X-HTTP-Method-Override", "X-Forwarded-For"):
            entry["get"]["parameters"][1]["name"] = name
            path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(spec.SpecError):
                spec.load(path, port=self.port)
        entry["get"]["parameters"][1]["name"] = "X-Region"
        path.write_text(json.dumps(doc), encoding="utf-8")
        op = spec.load(path, port=self.port)[1]["demo_quote"]
        for symbol in ("..", "%2F", "a/b", "a\\b", "a\r\n"):
            with self.subTest(symbol=symbol), self.assertRaises(spec.SpecError):
                asyncio.run(op.get({**QUOTE, "symbol": symbol}))
        self.assertFalse(self.quotes.calls)
        result = asyncio.run(op.get(QUOTE))
        self.assertEqual(result["data"]["close"], 19.75)
        self.assertTrue(result["synthetic"])
        self.assertNotIn("request", result)
        route, headers = self.quotes.calls[0]
        self.assertEqual(route, "/quotes/DEMO.SZ?days=3")
        self.assertEqual(headers["X-Region"], "demo")
        self.assertFalse({"Cookie", "Authorization"}.intersection(headers))


class GetWorkflowTests(unittest.TestCase):
    access = llm.LLMWorkflowTests.access
    save = llm.LLMWorkflowTests.save
    submit = llm.LLMWorkflowTests.submit
    terminal = llm.LLMWorkflowTests.terminal
    run_flow = llm.LLMWorkflowTests.run_flow
    events = llm.LLMWorkflowTests.events
    result = llm.LLMWorkflowTests.result
    model = llm.LLMWorkflowTests.model

    def setUp(self):
        llm.LLMWorkflowTests.setUp(self)
        LocalGetTests.setUp(self)

    def test_allowlist_and_target_bound_preview(self):
        body = {"local_get": True}
        for invalid in ("", "8767", "65536", "8080/abc", "127.0.0.1:9000"):
            with patch.dict(os.environ, {PORT_KEY: invalid}):
                self.assertEqual(self.client.post(API, json=body).json()["error"]["code"], "PERMISSION_DENIED")
        digest = self.client.post(API, json=body).json()["sha256"]
        with patch.dict(os.environ, {PORT_KEY: "11111" if self.port != 11111 else "11112"}):
            changed = self.client.post(API, json={**body, "sha256": digest})
            self.assertEqual(changed.json()["error"]["code"], "CONFIG_CONFLICT")
        self.assertEqual(self.client.post(API, json={"sha256": digest}).json()["error"]["code"], "CONFIG_CONFLICT")
        self.assertFalse(self.quotes.calls)

    def test_get_from_workflow_agent_history_and_revocation(self):
        body = {"local_get": True}
        preview = self.client.post(API, json=body).json()
        self.assertEqual(preview["port"], self.port)
        profile = self.client.post(API, json={**body, "sha256": preview["sha256"]}).json()["profile"]
        sid, name = profile["id"], "demo_quote"
        root, binding = "/api/mcp/" + sid, f"{sid}:{name}"
        post = {"tool": name, "arguments": QUOTE}
        self.assertEqual(self.client.post(root + "/call", json=post).json()["error"]["code"], "PERMISSION_DENIED")
        found = self.client.post(root + "/test", json={})
        found.raise_for_status()
        granted = {**profile, "allowed_tools": [name], "effects": {name: "read"}}
        self.client.put(root, json=granted).raise_for_status()
        self.client.post(root + "/tool-review", json={"tools": [name], "discovery_token": found.json()["discovery_token"]}).raise_for_status()
        for change in ({"args": profile["args"] + ["--port", "22222"]}, {"env": {PORT_KEY: "11111"}}, {"auth_token": "private-value"}):
            self.assertEqual(self.client.put(root, json={**granted, **change}).json()["error"]["code"], "PERMISSION_DENIED")
        self.assertFalse(self.quotes.calls)
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = [binding]
        self.server.store.save_settings(settings)
        flow = self.save("受控本机查询", {"version": 2, "nodes": [
            node("start", "input", fields=[]),
            node("quote", "tool", binding=binding, arguments={"symbol": {"source": "start.message"}, "days": {"value": 3}}),
            node("end", "output", format="json", source="quote.value"),
        ], "edges": [edge("start", "quote"), edge("quote", "end")]})
        task = self.run_flow(flow, "DEMO.SZ")
        self.assertEqual(self.result(task)["data"]["close"], 19.75)
        history = f"/api/memory/tools/{binding}/history"
        row = self.client.get(history, headers=MODE).json()["items"][0]
        self.assertEqual(row["task"], task["id"])
        self.assertNotIn("DEMO.SZ", json.dumps(row))
        self.assertEqual(self.client.get(history).json()["items"], [])
        model = self.model("local-openapi", native=False)
        config = {"strategy": "react", "model": model["id"], "tools": [binding],
                  "template": "{{start.message}}", "format": "text"}
        flow = self.save("本机 GET 工具协同", agents.AgentWorkflowTests.flow(config))
        self.provider.actions = [json.dumps({"tool": "tool_1", "arguments": QUOTE}), '{"final":"合成样例"}']
        agent = self.run_flow(flow, "读取示例")
        self.assertEqual(self.result(agent), "合成样例")
        self.assertIn("19.75", self.provider.requests[-1]["messages"][-1]["content"])
        self.assertEqual(len(self.quotes.calls), 2)
        with patch.dict(os.environ, {PORT_KEY: ""}):
            denied = self.client.post(root + "/call", json=post)
            self.assertEqual(denied.json()["error"]["code"], "PERMISSION_DENIED")
        self.client.put(root, json=profile).raise_for_status()
        self.assertEqual(self.client.post(root + "/call", json=post).json()["error"]["code"], "PERMISSION_DENIED")
        self.assertEqual(len(self.quotes.calls), 2)
