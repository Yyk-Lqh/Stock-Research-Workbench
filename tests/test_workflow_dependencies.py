"""Tool availability and durable approval paths on a disposable console."""

import json
import os
import unittest
import uuid
from unittest.mock import patch

import test_workflow_extended_nodes as base
from stock_predict_mailer.control import workflow_dependencies as deps
from test_workflow import graph as prediction_graph
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import edge, node


class DependencyTests(unittest.TestCase):
    setUp = base.ExtendedWorkflowTests.setUp
    tearDown = base.ExtendedWorkflowTests.tearDown
    access = base.ExtendedWorkflowTests.access
    save = base.ExtendedWorkflowTests.save
    submit = base.ExtendedWorkflowTests.submit
    terminal = base.ExtendedWorkflowTests.terminal
    result = base.ExtendedWorkflowTests.result
    waiting = base.ExtendedWorkflowTests.waiting
    restart_console = base.ExtendedWorkflowTests.restart_console
    events = base.ExtendedWorkflowTests.events

    def grant(self, enabled):
        store = self.server.store
        settings = store.settings()
        settings["agents"]["main"]["tools"] = [self.binding] if enabled else []
        store.save_settings(settings)

    def setup_tool(self):
        self.owner = self.access()
        self.service = self.f.mcp()
        self.binding = self.service["id"] + ":get_context"
        self.grant(True)
        self.graph = chain(
            node("start", "input", fields=[field("arguments", "object")]),
            node("review", "human", prompt="复核后继续", fields=[field("reviewer", "text")], wait_seconds=120),
            node("fetch", "tool", binding=self.binding, source="start.arguments"),
            node("out", "output", source="fetch.value", format="json"),
        )

    def pause(self):
        flow = self.save("复核后读取资料", self.graph)
        self.task = self.submit(
            flow, {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "复核", "parameters": {"arguments": {"subject": "FIXTURE.SZ"}}}
        )
        event = self.waiting(self.task)
        self.payload = {"node": "review", "request_id": event["request_id"], "values": {"reviewer": "甲"}}
        self.path = f"/api/tasks/{self.task}/continue"

    def validate(self, **options):
        response = self.client.post(
            "/api/workflows/validate",
            headers=MODE,
            json={"workflow": {"mode": "custom", "key": "check", "graph": self.graph}, "include_dependencies": True, **options},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_report_respects_main_selection_and_effect_without_tool_io(self):
        self.setup_tool()
        with (
            patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError),
            patch.object(self.server.engine.mcp, "call", side_effect=AssertionError),
        ):
            self.assertNotIn("dependencies", self.validate(include_dependencies=False))
            ready = self.validate()
            self.assertTrue(ready["runnable"], ready)
            self.assertEqual(
                ready["dependencies"], [{"node": "fetch", "binding": self.binding, "kind": "mcp", "name": "Mock MCP · get_context", "status": "ready", "message": "已授权只读"}]
            )
            missing = self.validate(tools=[])
            self.assertFalse(missing["runnable"])
            self.assertIn("本轮未选择", missing["dependencies"][0]["message"])
            self.grant(False)
            denied = self.validate(tools=[self.binding])
            self.assertFalse(denied["runnable"])
            self.assertIn("主 Agent", denied["dependencies"][0]["message"])
            self.grant(True)
            self.server.store.put("mcp", {**self.service, "enabled": False}, self.service["id"])
            self.assertEqual(self.validate()["dependencies"][0]["status"], "blocked")

    def test_report_only_exposes_current_pin_for_an_authorized_selected_tool(self):
        self.setup_tool()
        config = self.graph["nodes"][2]["data"]["config"]
        config["contracts"] = {self.binding: "a" * 64}
        with (
            patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError),
            patch.object(self.server.engine.mcp, "call", side_effect=AssertionError),
        ):
            stale = self.validate()
            self.assertFalse(stale["runnable"], stale)
            row = stale["dependencies"][0]
            self.assertEqual(row["status"], "blocked")
            self.assertIn("契约已变化", row["message"])
            self.assertRegex(row["current_contract"], r"^[0-9a-f]{64}$")
            config["contracts"][self.binding] = row["current_contract"]
            fresh = self.validate()
            self.assertTrue(fresh["runnable"], fresh)
            self.assertEqual(fresh["dependencies"][0]["status"], "ready")
            self.assertNotIn("current_contract", self.validate(tools=[])["dependencies"][0])
            self.grant(False)
            self.assertNotIn("current_contract", self.validate()["dependencies"][0])

    def test_restored_permission_continues_same_checkpoint_after_restart(self):
        self.setup_tool()
        self.pause()
        self.grant(False)
        self.restart_console(self.owner)
        response = self.client.post(self.path, headers=MODE, json=self.payload)
        self.assertEqual(response.status_code, 403, response.text)
        self.assertIn("fetch", response.text)
        pending = self.server.engine.pauses.get(self.task)
        self.assertEqual(pending.request_id, self.payload["request_id"])
        self.assertIsNone(pending.response)
        self.grant(True)
        accepted = self.client.post(self.path, headers=MODE, json=self.payload)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        task = self.terminal(self.task)
        self.assertEqual(self.result(task)["subject"], "FIXTURE.SZ")
        events = self.events(task)
        for kind, step in [("tool", "fetch"), ("step", "start")]:
            self.assertEqual(sum(e["kind"] == kind and e.get("step") == step and e.get("status") == "completed" for e in events), 1)
        self.assertNotEqual(self.client.post(self.path, headers=MODE, json=self.payload).status_code, 202)

    def test_changed_contract_preserves_pending_approval_until_restored(self):
        from mock_tool_review import review_context
        from stock_predict_mailer.control import analysis_tools

        self.setup_tool()
        store = self.server.store
        review_context(store, self.service)
        self.pause()
        sid = self.service["id"]
        change = {"name": "get_context", "inputSchema": {"type": "object",
                  "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}}
        token = analysis_tools.record_discovery(store, self.service, {"tools": [change]})
        self.restart_console(self.owner)
        store = self.server.store
        with patch.object(self.server.engine.mcp, "call", side_effect=AssertionError) as call, \
                patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError):
            for code in ("PERMISSION_DENIED", "TOOL_CONTRACT_CHANGED"):
                if code == "TOOL_CONTRACT_CHANGED":
                    analysis_tools.review(store, sid, {"tools": ["get_context"], "discovery_token": token})
                rejected = self.client.post(self.path, headers=MODE, json=self.payload)
                self.assertEqual(rejected.json().get("error", {}).get("code"), code, rejected.text)
                self.assertIn("本次确认尚未提交", rejected.text)
                pending = self.server.engine.pauses.get(self.task)
                self.assertEqual(pending.request_id, self.payload["request_id"])
                self.assertIsNone(pending.response)
            call.assert_not_called()
        review_context(store, self.service)
        accepted = self.client.post(self.path, headers=MODE, json=self.payload)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        task = self.terminal(self.task)
        self.assertEqual(self.result(task)["subject"], "FIXTURE.SZ")
        self.assertEqual(sum(e["kind"] == "tool" and e["status"] == "completed" for e in self.events(task)), 1)
        self.assertNotEqual(self.client.post(self.path, headers=MODE, json=self.payload).status_code, 202)

    def test_changed_service_cannot_replace_the_frozen_profile(self):
        self.setup_tool()
        self.pause()
        self.server.store.put("mcp", {**self.service, "args": ["-m", "unavailable_fixture"]}, self.service["id"])
        rejected = self.client.post(self.path, headers=MODE, json=self.payload)
        self.assertIn("WORKFLOW_PROFILE_CHANGED", rejected.text)
        self.assertIsNone(self.server.engine.pauses.get(self.task).response)

    def test_declined_branch_skips_unselected_revoked_tool(self):
        self.setup_tool()
        self.graph["nodes"][1]["data"]["config"].update(
            channel="webapp", actions=[{"id": "approve", "label": "批准", "style": "primary"}, {"id": "deny", "label": "拒绝", "style": "outline"}]
        )
        self.graph["nodes"].extend(
            [node("no", "output", source="review.reviewer", format="text"), node("late", "output", source="review.__action_id", format="text")]
        )
        self.graph["edges"][1] = edge("review", "fetch", "approve")
        self.graph["edges"].extend([edge("review", "no", "deny"), edge("review", "late", "timeout")])
        self.pause()
        self.grant(False)
        self.assertEqual(self.client.post(self.path, headers=MODE, json={**self.payload, "action": "approve"}).status_code, 403)
        response = self.client.post(self.path, headers=MODE, json={**self.payload, "action": "deny"})
        self.assertEqual(response.status_code, 202, response.text)
        task = self.terminal(self.task)
        self.assertEqual(task["status"]["state"], "completed")
        self.assertFalse(any(row["kind"] == "tool" for row in self.events(task)))

    def test_accepted_response_is_checked_again_after_restart(self):
        self.setup_tool()
        self.pause()
        with patch.object(self.server.engine, "_launch", side_effect=RuntimeError("temporary admission error")):
            self.assertEqual(self.client.post(self.path, headers=MODE, json=self.payload).status_code, 202)
            self.grant(False)
            self.restart_console(self.owner)
        task = self.terminal(self.task)
        self.assertEqual(task["metadata"]["error"]["code"], "PERMISSION_DENIED")
        self.assertFalse(any(row["kind"] == "tool" for row in self.events(task)))

    def test_restart_rejects_reapproved_schema_after_durable_confirmation(self):
        from mock_tool_review import review_context
        from stock_predict_mailer.control import analysis_tools

        self.setup_tool()
        store = self.server.store
        review_context(store, self.service)
        self.pause()
        with patch.object(self.server.engine, "_launch", side_effect=RuntimeError("worker unavailable")):
            accepted = self.client.post(self.path, headers=MODE, json=self.payload)
            self.assertEqual(accepted.status_code, 202, accepted.text)
            new = {"name": "get_context", "inputSchema": {"type": "object"},
                   "outputSchema": {"type": "object", "properties": {"summary": {"type": "string"}}}}
            token = analysis_tools.record_discovery(store, self.service, {"tools": [new]})
            analysis_tools.review(store, self.service["id"], {"tools": ["get_context"], "discovery_token": token})
            self.restart_console(self.owner)
        run = self.terminal(self.task)
        self.assertEqual(run["status"]["state"], "failed")
        self.assertEqual(run["metadata"]["error"]["code"], "TOOL_CONTRACT_CHANGED")
        self.assertFalse(any(event["kind"] == "tool" for event in self.events(run)))

    def test_http_permission_and_target_identity_are_checked_before_accepting(self):
        self.setup_tool()
        self.graph["nodes"][2] = node("fetch", "http", target="quotes", source="start.arguments", timeout=3)
        key = deps.workflow_http.TARGETS_ENV
        targets = {"quotes": {"url": "https://api.example.test/prices", "method": "GET"}}
        with patch.dict(os.environ, {key: json.dumps(targets)}):
            self.pause()
            self.assertNotIn("example.test", json.dumps(self.validate()["dependencies"]))
            os.environ[key] = "{}"
            denied = self.client.post(self.path, headers=MODE, json=self.payload)
            self.assertEqual(denied.status_code, 403, denied.text)
            self.assertIn("本次确认尚未提交", denied.text)
            targets["quotes"]["url"] += "/changed"
            os.environ[key] = json.dumps(targets)
            changed = self.client.post(self.path, headers=MODE, json=self.payload)
            self.assertIn("WORKFLOW_PROFILE_CHANGED", changed.text)
            self.assertIsNone(self.server.engine.pauses.get(self.task).response)

    def test_revoked_flow_is_blocked_then_runs_again_without_resaving(self):
        self.setup_tool()
        self.graph = chain(*(self.graph["nodes"][i] for i in (0, 2, 3)))
        flow = self.save("工具授权复核", self.graph)

        def submit():
            return self.client.post(
                f"{BASE}/{flow['id']}/runs",
                headers=MODE,
                json={
                    "revision": flow["revision"],
                    "key": uuid.uuid4().hex,
                    "message": "核对",
                    "parameters": {"arguments": {"subject": "FIXTURE.SZ"}},
                },
            )

        original = submit()
        self.assertEqual(original.status_code, 202, original.text)
        first = self.terminal(original.json()["id"])
        self.assertEqual(self.result(first)["subject"], "FIXTURE.SZ")
        self.grant(False)
        self.assertEqual(submit().status_code, 403)
        self.grant(True)
        again = submit()
        self.assertEqual(again.status_code, 202, again.text)
        second = self.terminal(again.json()["id"])
        self.assertEqual(self.result(second), self.result(first))
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["metadata"]["workflow"]["flow"]["revision"], flow["revision"])

    def test_renderer_plugins_are_checked_locally(self):
        self.access()
        self.graph = prediction_graph()
        plugins = self.validate()["dependencies"]
        self.assertEqual([(item["kind"], item["status"]) for item in plugins], [("chart", "ready"), ("report", "ready")])
        self.assertEqual([item["renderer"] for item in plugins], ["chart_line", "report_html"])
        self.graph["nodes"][4]["data"]["config"]["renderer"] = "nonexistent_renderer"
        result = self.validate()
        self.assertFalse(result["runnable"])
        self.assertEqual(result["dependencies"][0]["status"], "warning")

    def test_market_disabled_is_an_advisory_without_network_access(self):
        self.setup_tool()
        self.graph["nodes"][2]["data"]["config"]["binding"] = "stock:daily_bars"
        with patch.object(deps, "_settings", return_value=(None, None, False, None)):
            result = self.validate()
        self.assertTrue(result["runnable"], result)
        self.assertEqual(result["dependencies"][0]["status"], "warning")
