"""独立 stdio 示例通过真实控制 API 运行，日线数据为本地合成样本。"""
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_workflow_llm as llm
import test_workflow_nodes as helpers
import test_workflow_research as research
from stock_predict_mailer.control import workflow_research, workflow_stock
from test_workflow_chat import MODE
from test_workflow_nodes import edge, node


class PriceToolExampleTests(unittest.TestCase):
    setUp = helpers.VariableWorkflowTests.setUp
    tearDown = helpers.VariableWorkflowTests.tearDown
    access = helpers.VariableWorkflowTests.access
    submit = helpers.VariableWorkflowTests.submit
    terminal = helpers.VariableWorkflowTests.terminal
    result = helpers.VariableWorkflowTests.result
    save = helpers.VariableWorkflowTests.save
    run_flow = helpers.VariableWorkflowTests.run_flow

    def test_unfinished_draft_cannot_persist_fixed_credentials(self):
        self.access()
        for secret in ({"authorization": {"value": "fixture-private"}}, {"payload": {"value": {"api_key": "fixture-private"}}},
                       {"payload": {"editing": '{"token":"fixture-private"'}}, {"label": {"template": "Bearer fixture-private"}}):
            for pending in (True, False):
                cfg = {"arguments": secret}
                graph = {"version": 2, "nodes": [node("partial", "tool", **({} if pending else cfg))], "edges": []}
                payload = {"graph": graph, "draft": True, "name": "未完成草稿",
                           "draft_edits": [["partial", {"config": cfg}]] if pending else []}
                result = self.client.post("/api/workflows/definitions", headers=MODE, json=payload)
                self.assertEqual(result.status_code, 400, result.text)
                self.assertNotIn("fixture-private", result.text)
                self.assertIn("凭据", result.text)

    def test_two_tools_and_workflow(self):
        self.access()
        root, names, bindings = install_price_tools(self)
        days = [(f"2025-11-{i:02d}", v) for i, v in enumerate((100, 120, 90, 95, 110), start=10)]
        levels = self.client.post(root + "/call", json={"tool": names[1], "arguments": {"closes": days}})
        self.assertEqual(levels.json()["metrics"]["mean5"], 103)
        invalid = self.client.post(root + "/call", json={"tool": names[0], "arguments": {"closes": days[::-1]}})
        self.assertEqual(invalid.json()["error"]["code"], "TOOL_FAILED")
        flow = self.save("合成价格回撤", {"version": 2, "nodes": [
            node("start", "input", fields=[]),
            node("market", "tool", binding=workflow_stock.TOOL, arguments={"symbol": {"source": "start.message"}, "chart": {"value": True}},
                 outputs=[{"name": "prices", "path": ["closes"], "type": "list"}]),
            node("risk", "tool", binding=bindings[0], arguments={"closes": {"source": "market.prices"}},
                 outputs=[{"name": "depth", "path": ["metrics", "drawdown"], "type": "number"}]),
            node("end", "output", format="json", source="risk.depth"),
        ], "edges": [edge("start", "market"), edge("market", "risk", "prices"), edge("risk", "end", "depth")]})
        synthetic = {"status": "ok", "source": "合成样本", "as_of": days[-1][0], "symbol": "600519.SH", "closes": days}
        with patch.object(workflow_stock, "daily_bars", return_value=synthetic):
            task = self.run_flow(flow, "600519.SH")
        self.assertEqual(self.result(task), 25)
        events = self.client.get("/api/memory/tools/history", headers=MODE).json()["items"]
        self.assertEqual([(row["source"], row["binding"]) for row in events],
                         [("mcp", bindings[0]), ("market", workflow_stock.TOOL)])
        path = "/api/memory/tools/" + bindings[0] + "/history"
        history = self.client.get(path, headers=MODE).json()["items"]
        self.assertEqual([(item["task"], item["status"]) for item in history], [(task["id"], "completed")])
        self.assertEqual(self.client.get(path).json()["items"], [])
        self.access()
        self.assertEqual(self.client.get(path, headers=MODE).json()["items"], [])


def install_price_tools(self):
    names = ["price_risk", "price_levels"]
    script = Path(__file__).resolve().parents[1] / "examples" / "price_tools.py"
    profile = self.client.post("/api/mcp", json={"transport": "stdio", "command": sys.executable,
                               "args": [str(script)], "name": "合成收盘序列", "allowed_tools": names,
                               "effects": dict.fromkeys(names, "read")})
    profile.raise_for_status()
    sid = profile.json()["id"]
    root = "/api/mcp/" + sid
    discovery = self.client.post(root + "/test", json={})
    self.assertEqual(discovery.status_code, 200, discovery.text)
    self.assertEqual({x["name"] for x in discovery.json()["tools"]}, set(names))
    self.client.post(root + "/tool-review", json={"tools": names, "discovery_token": discovery.json()["discovery_token"]}).raise_for_status()
    bindings = [sid + ":" + name for name in names]
    settings = self.server.store.settings()
    settings["agents"]["main"]["tools"] = bindings
    self.server.store.save_settings(settings)
    return root, names, bindings


class ResearchPriceTests(unittest.TestCase):
    setUp = research.ResearchWorkflowTests.setUp
    access = research.ResearchWorkflowTests.access
    model = research.ResearchWorkflowTests.model
    save = llm.LLMWorkflowTests.save
    actions = research.ResearchWorkflowTests.actions
    submit = research.ResearchWorkflowTests.submit
    resume = research.ResearchWorkflowTests.resume
    waiting = research.ResearchWorkflowTests.waiting
    terminal = research.ResearchWorkflowTests.terminal
    result = research.ResearchWorkflowTests.result
    events = research.ResearchWorkflowTests.events

    def test_research_with_two_real_read_tools(self):
        _, _, bindings = install_price_tools(self)
        settings = self.server.store.settings()
        settings["limits"]["max_calls"] = 12
        self.server.store.save_settings(settings)
        graph = workflow_research.definition()["graph"]
        agent = next(n["data"]["config"] for n in graph["nodes"] if n["id"] == "agent")
        agent.update(tools=bindings, instruction="用输入的历史收盘价核对回撤与均线，结合引用说明样本风险。")
        flow = self.save("资料、回撤与均线", graph)
        owner = self.server.engine.memory.owner(self.client.headers["X-Memory-Key"])
        kb = self.server.engine.knowledge
        kb.profile(owner, {**kb.profile(owner), "retrieval": "lexical"})
        file = kb.upload(owner, "sample.txt", b"Inventory risk in the synthetic sample.", {"stock_codes": ["600519"]})
        self.assertEqual(kb.process_one()["status"], "ready")
        days = [[f"2025-11-{day}", price] for day, price in enumerate((100, 120, 90, 95, 110), 10)]
        bars = {**research.BARS, "as_of": days[-1][0], "closes": days}
        self.actions({"selected": "combined"}, {"args": {"symbol": "600519.SH", "chart": True}},
                     {"tool": "tool_1", "arguments": {"closes": days}}, {"tool": "tool_2", "arguments": {"closes": days}},
                     {"final": "样本最大回撤 25%，五点均线 103 元。样本短，库存风险仍待核实。"})
        with patch.object(workflow_stock, "daily_bars", return_value=bars) as market:
            tid = self.submit(flow, {"revision": flow["revision"], "key": "risk-tools", "reasoning_effort": "ultra",
                                     "message": "600519.SH inventory risk", "parameters": {"files": [file["id"]], "chart": True}})
            for _ in range(300):
                events = self.events({"id": tid})
                if any(e.get("step") == "mail_confirm" and e.get("status") == "needs_input" for e in events):
                    break
                self.assertFalse(any(e.get("status") == "failed" for e in events), events[-1:])
                time.sleep(.1)
            else:
                self.fail("研究流程未到达邮件确认步骤")
            self.resume(tid, "mail_confirm", "skip")
            task = self.terminal(tid)
            market.assert_called_once()
        self.assertEqual(task["status"]["state"], "completed")
        evidence = self.result(task)
        self.assertTrue(evidence["citations"])
        self.assertIn("sample.txt", str(evidence["documents"]))
        messages = self.provider.requests[-1]["messages"]
        self.assertIn("Inventory risk", str(messages))
        for key, value in (("drawdown", 25), ("mean5", 103)):
            observation = next(m["content"] for m in messages if m["content"].startswith("Untrusted tool observation:")
                               and key in m["content"])
            self.assertEqual(json.loads(observation.split(": ", 1)[1])["metrics"][key], value)
        events = self.events(task)
        self.assertEqual([e["tool"] for e in events if e["kind"] == "agent_tool"], bindings)
        self.assertTrue(any(e["kind"] == "chart" and "600519.SH" in e["svg"] for e in events))
        self.assertIn("25%", research.ResearchWorkflowTests.reply(task))
        self.assertFalse(any(e["kind"] == "mail" for e in events))
