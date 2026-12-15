"""Scoped reads and reviewed service switches with disposable workflows."""

import unittest
from unittest.mock import patch

import test_workflow_chat as fixtures
from test_workflow import graph
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import edge, node


class PluginImpactTests(unittest.TestCase):
    setUp = fixtures.WorkflowChatTests.setUp
    tearDown = fixtures.WorkflowChatTests.tearDown
    access = fixtures.WorkflowChatTests.access
    save = fixtures.WorkflowChatTests.save

    def prepare(self):
        self.key = self.access()
        self.service = self.f.mcp()
        self.sid = self.service["id"]
        self.path = "/api/workflows/impact/mcp/" + self.sid
        self.binding = self.sid + ":get_context"
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = [self.binding]
        self.server.store.save_settings(settings)
        self.graph = {
            "version": 2,
            "nodes": [
                node("start", "input", fields=[{"name": "args", "type": "object", "required": True}]),
                node("lookup", "tool", binding=self.binding, source="start.args"),
                node("out", "output", source="lookup.value", format="json"),
            ],
            "edges": [edge("start", "lookup"), edge("lookup", "out")],
        }

    def read(self):
        response = self.client.get(self.path, headers=MODE)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_local_diagnostics_separate_roles_review_and_service_state(self):
        self.prepare()
        def details():
            return {row["name"]: row for row in self.read()["resource"]["tools"]}
        rows = details()
        self.assertEqual(rows["get_context"]["roles"], ["main"])
        self.assertEqual(rows["send_email"]["roles"], [])
        self.assertFalse(rows["get_context"]["reviewed"])
        root = "/api/mcp/" + self.sid
        found = self.client.post(root + "/test", json={}).raise_for_status().json()
        self.assertIn("复核", details()["get_context"]["blocked"])
        self.client.post(root + "/tool-review", json={
            "tools": ["get_context"], "discovery_token": found["discovery_token"]}).raise_for_status()
        checked = details()["get_context"]
        self.assertTrue(checked["reviewed"])
        self.assertFalse(checked["blocked"])
        self.client.put(root, json={**self.service, "enabled": False}).raise_for_status()
        self.assertIn("启用", details()["get_context"]["blocked"])

    def test_owner_filter_current_and_pinned_trigger_without_graph_or_secrets(self):
        self.prepare()
        original = self.save("原始流程", self.graph)
        current = BASE + "/" + original["id"]
        self.assertEqual(self.client.get(current, headers=MODE).json()["revision"], original["revision"])
        self.assertEqual(self.client.get(current, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        self.access()
        self.assertEqual(self.client.get(current, headers=MODE).status_code, 404)
        self.save("其他所有者", self.graph)
        self.client.headers["X-Memory-Key"] = self.key
        with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError):
            value = self.read()
        self.assertEqual([row["name"] for row in value["flows"]], ["原始流程"])
        self.assertEqual(value["flows"][0]["nodes"][0]["uses"], ["get_context"])
        self.assertEqual(value["resource"]["roles"], ["main"])
        self.assertNotIn("command", value["resource"])
        self.assertNotIn("graph", value["flows"][0])
        self.assertEqual(self.client.get(self.path, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        update = self.client.put(
            BASE + "/" + original["id"],
            headers=MODE,
            json={
                "name": "已改用本地输出",
                "base_revision": original["revision"],
                "graph": {
                    "version": 2,
                    "nodes": [node("start", "input", fields=[]), node("out", "output", source="start.message", format="text")],
                    "edges": [edge("start", "out")],
                },
            },
        )
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(self.read()["flows"], [])
        from stock_predict_mailer.control import plugin_impact

        owner = self.server.engine.memory.owner(self.key)
        with self.server.store.db() as con:
            con.execute(
                "INSERT INTO workflow_schedules (owner,flow,revision,next_at) VALUES (?,?,?,?)", (owner, original["id"], original["revision"], 4102444800)
            )
            con.execute(
                "INSERT INTO workflow_webhooks VALUES (?,?,?,?,?,?)", (owner, original["id"], "fixture-endpoint", original["revision"], 1, b"fixture-secret")
            )
        pinned = plugin_impact.inspect(self.server.store, owner, "mcp", self.sid)["flows"]
        self.assertEqual(len(pinned), 1)
        self.assertEqual(set(pinned[0]["origins"]), {"webhook", "schedule"})
        self.assertEqual(pinned[0]["revision"], original["revision"])
        self.assertNotIn("fixture-", str(pinned))
        scoped, = self.client.get(self.path + "?tool=get_context", headers=MODE).json()["flows"]
        self.assertEqual(set(scoped["origins"]), {"webhook", "schedule"})
        self.assertEqual(scoped["revision"], original["revision"])
        with self.server.store.db() as con:
            con.execute("INSERT INTO workflow_deleted VALUES (?,?)", (owner, original["id"]))
        self.assertEqual(self.read()["flows"], [])

    def test_single_tool_counts_direct_and_enabled_agent_references_in_saved_drafts(self):
        from test_workflow_agent_node import AgentWorkflowTests

        self.prepare()
        self.save("直接读取", self.graph)
        other = self.sid + ":get_context_more"
        for name, disabled in [("候选工具", []), ("已排除", [self.binding])]:
            graph = AgentWorkflowTests.flow({"tools": [self.binding, other], "disabled_tools": disabled})
            self.save(name, graph, draft=True, draft_edits=[["agent", {"label": "待复核"}]])
        url = self.path + "?tool=get_context"
        with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError):
            response = self.client.get(url, headers=MODE)
        self.assertEqual(response.status_code, 200, response.text)
        flows = response.json()["flows"]
        self.assertEqual([(f["name"], f["draft"], f["nodes"][0]["reference"]) for f in flows],
                         [("候选工具", True, "agent"), ("直接读取", False, "direct")])
        self.assertEqual([f["nodes"][0]["compatibility"]["get_context"]["status"] for f in flows],
                         ["unverified", "unverified"])
        self.assertNotIn("get_context_more", response.text)
        self.assertNotIn("mail", response.json()["resource"])
        self.assertEqual(response.json()["resource"]["roles"], ["main"])
        self.assertEqual(self.client.get(url, headers={"X-Analysis-Mode": "standard"}).status_code, 403)
        for query in ("tool=get_context&tool=x", "tool=", "tool=bad%3Aid", "unknown=x"):
            self.assertEqual(self.client.get(self.path + "?" + query, headers=MODE).status_code, 400)
        self.access()
        self.assertEqual(self.client.get(url, headers=MODE).json()["flows"], [])

    def test_contract_impact_distinguishes_current_trigger_and_unreviewed_without_io(self):
        from mock_tool_review import review_context
        from stock_predict_mailer.control import analysis_tools

        self.prepare()
        store = self.server.store
        review_context(store, self.service)
        original = self.save("资料接口", self.graph)
        owner = self.server.engine.memory.owner(self.key)
        with store.db() as con:
            con.execute("INSERT INTO workflow_schedules (owner,flow,revision,next_at) VALUES (?,?,?,?)",
                        (owner, original["id"], original["revision"], 4102444800))

        def impact(single=False):
            with patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError), \
                    patch.object(self.server.engine.mcp, "call", side_effect=AssertionError):
                response = self.client.get(self.path + ("?tool=get_context" if single else ""), headers=MODE)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn(original["graph"]["nodes"][1]["data"]["config"]["contracts"][self.binding], response.text)
            self.assertNotIn("PRIVATE_SCHEMA", response.text)
            return {flow["revision"]: flow["nodes"][0]["compatibility"]["get_context"]["status"]
                    for flow in response.json()["flows"]}

        old = original["revision"]
        self.assertEqual(impact(), {old: "matched"})
        candidate = {"name": "get_context", "description": "PRIVATE_SCHEMA",
                     "inputSchema": {"type": "object", "properties": {"symbol": {"type": "string"}}}}
        token = analysis_tools.record_discovery(store, self.service, {"tools": [candidate]})
        self.assertEqual(impact(), {old: "blocked"})
        analysis_tools.review(store, self.sid, {"tools": ["get_context"], "discovery_token": token})
        self.assertEqual(impact(True), {old: "changed"})
        updated = self.client.put(BASE + "/" + original["id"], headers=MODE, json={
            "base_revision": old, "graph": self.graph, "name": "资料接口"})
        self.assertEqual(updated.status_code, 200, updated.text)
        new = updated.json()["revision"]
        self.assertNotEqual(old, new)
        self.assertEqual(impact(), {old: "changed", new: "matched"})
        self.assertEqual(impact(True), impact())
        review_context(store, self.service)
        self.assertEqual(impact(), {old: "matched", new: "changed"})
        settings = store.settings()
        settings["agents"]["main"]["tools"] = []
        store.save_settings(settings)
        self.assertEqual(impact(), {old: "blocked", new: "blocked"})
        self.access()
        self.assertEqual(impact(), {})

    def test_only_change_enabled_and_reject_stale_configuration(self):
        self.prepare()
        self.save("工作流", self.graph)
        resource = self.read()["resource"]
        url = "/api/mcp/" + self.sid
        payload = {"enabled": False, "expected_revision": resource["revision"]}
        before = self.server.store.get("mcp", self.sid)
        response = self.client.put(url, json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {**before, "enabled": False})
        self.assertEqual(len(self.read()["flows"]), 1)
        changed = self.server.store.put("mcp", {**before, "name": "新配置"}, self.sid)
        stale = self.client.put(url, json=payload)
        self.assertIn("CONFIG_CONFLICT", stale.text)
        self.assertEqual(self.server.store.get("mcp", self.sid), changed)

    def test_delete_checks_reviewed_revision_and_preserves_role_guard(self):
        self.prepare()
        url = "/api/mcp/" + self.sid
        body = {"expected_revision": self.read()["resource"]["revision"]}
        denied = self.client.request("DELETE", url, json=body)
        self.assertIn("CONFIG_IN_USE", denied.text)
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = []
        self.server.store.save_settings(settings)
        self.server.store.put("mcp", {**self.service, "name": "changed"}, self.sid)
        self.assertIn("CONFIG_CONFLICT", self.client.request("DELETE", url, json=body).text)
        body["expected_revision"] = self.read()["resource"]["revision"]
        self.assertEqual(self.client.request("DELETE", url, json=body).status_code, 200)
        self.assertEqual(self.client.get(self.path, headers=MODE).status_code, 404)

    def test_plugin_defaults_and_specific_renderer(self):
        self.access()
        draft = graph()
        draft["nodes"][4]["data"]["config"]["renderer"] = "chart_bar"
        self.save("渲染检查", draft)
        for name, count in [("chart_bar", 1), ("chart_line", 0), ("report_html", 1)]:
            self.path = "/api/workflows/impact/plugin/" + name
            data = self.read()
            self.assertEqual(len(data["flows"]), count)
            self.assertEqual(data["resource"]["api_version"], 1)
            self.assertNotIn("market_file", str(data))
        self.assertEqual(self.client.get("/api/workflows/impact/plugin/missing", headers=MODE).status_code, 404)
