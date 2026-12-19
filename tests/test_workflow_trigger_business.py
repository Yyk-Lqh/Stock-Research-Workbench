"""Exercise stock-template schedules and live authorization through disposable local services."""
import unittest
from unittest.mock import patch

import test_workflow_chat as chat
import test_workflow_dependencies as dependencies
import test_workflow_extended_nodes as nodes
import test_workflow_schedule as schedule
import test_workflow_template_integrity as samples
import test_workflow_webhook as webhook
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_templates
from stock_predict_mailer.control.workflow_schedule import MAX_DELAY

PLAN = {"time": "09:00", "timezone": "Asia/Shanghai"}
BEFORE = schedule.timestamp("2031-05-01T00:59:30+00:00")


class TriggerBusinessTests(unittest.TestCase):
    setUp = chat.WorkflowChatTests.setUp
    tearDown = chat.WorkflowChatTests.tearDown
    access = chat.WorkflowChatTests.access
    save = chat.WorkflowChatTests.save
    history = chat.WorkflowChatTests.history
    terminal = chat.WorkflowChatTests.terminal
    restart_console = nodes.ExtendedWorkflowTests.restart_console
    enable = webhook.WebhookTests.enable
    post = webhook.WebhookTests.post
    result = webhook.WebhookTests.result
    grant = dependencies.DependencyTests.grant

    def arm(self, owner, flow):
        timer = self.server.workflow_schedules
        config = timer.set(owner, flow["id"], {"revision": flow["revision"], "enabled": True}, now=BEFORE)
        return schedule.timestamp(config["next_at"])

    def test_copied_watchlist_runs_once_at_grace_boundary_then_skips_an_expired_day(self):
        token = self.access()
        owner = self.server.engine.memory.owner(token)
        graph = workflow_templates.watchlist()["graph"]
        start = graph["nodes"][0]["data"]["config"]
        start["schedule"] = PLAN
        for field, symbol in zip(start["fields"], samples.SYMBOLS, strict=True):
            field["default"] = symbol
        invalid = self.client.post(chat.BASE, headers=chat.MODE, json={"name": "定时三股复盘", "graph": graph})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.json()["error"]["issues"][0]["code"], "DELIVERY")
        # Remove the manual chat reply and keep the original structured output.
        automatic = nodes.chain(*(node for node in graph["nodes"] if node["data"]["type"] != "answer"))
        flow = self.save("定时三股复盘", automatic)
        due = self.arm(owner, flow)
        with patch.object(self.server.engine, "submit", side_effect=ServiceError("SERVICE_STOPPING", "模拟重启", True)):
            self.server.workflow_schedules.tick(due)
        self.assertEqual(self.history(flow), [])
        self.restart_console(token)
        timer = self.server.workflow_schedules
        bars = [samples.projected_series(symbol) for symbol in samples.SYMBOLS]
        with patch(samples.MARKET, side_effect=bars) as market:
            timer.tick(due + MAX_DELAY)
            receipt = timer.status(owner, flow["id"])
            self.assertEqual(receipt["last_status"], "submitted", receipt)
            output = self.result(receipt["last_task"])
            self.assertIn("上涨 3 只", output["summary"])
            for row, key in zip(bars, ("first", "second", "third"), strict=True):
                self.assertEqual(output[key]["observations"], row["observations"])
            timer.tick(due + MAX_DELAY)
            later = schedule.timestamp(receipt["next_at"])
            timer.tick(later + MAX_DELAY + 1)
            self.assertEqual(timer.status(owner, flow["id"])["last_status"], "missed")
            self.assertEqual(market.call_count, 3)
        history, = self.history(flow)
        self.assertEqual(history["id"], receipt["last_task"])
        self.assertEqual(history["version"], flow["revision"])
        self.assertEqual(history["trigger"], {"kind": "schedule", "scheduled_at": receipt["last_at"]})

    def test_revoking_tool_permission_blocks_both_a_scheduled_slot_and_a_reserved_event(self):
        token = self.access()
        owner = self.server.engine.memory.owner(token)
        self.binding = self.f.mcp()["id"] + ":get_context"
        self.grant(True)

        def automatic(**trigger):
            fields = [{**nodes.field("arguments", "object"), "default": {"subject": "FIXTURE.SZ"}}]
            return nodes.chain(nodes.node("start", "input", fields=fields, **trigger),
                               nodes.node("fetch", "tool", binding=self.binding, source="start.arguments"),
                               nodes.node("out", "output", source="fetch.value", format="json"))

        scheduled = self.save("到点核对资料", automatic(schedule=PLAN))
        due = self.arm(owner, scheduled)
        event = self.save("事件核对资料", automatic(webhook={"knowledge_scope": "private"}))
        _, hook = self.enable(event)
        content = webhook.body({"message": "模拟核对"})
        with patch.object(self.server.engine, "submit", side_effect=ServiceError("BUSY", "模拟容量限制", True)):
            self.assertEqual(self.post(hook, "trial", content).status_code, 503)
        self.grant(False)
        self.restart_console(token)
        timer = self.server.workflow_schedules
        with (patch.object(self.server.engine.mcp, "discover", side_effect=AssertionError) as discover,
              patch.object(self.server.engine.mcp, "call", side_effect=AssertionError) as call):
            timer.tick(due)
            blocked = timer.status(owner, scheduled["id"])
            self.assertEqual(blocked["last_status"], "failed", blocked)
            self.assertFalse(blocked["last_task"])
            self.assertIn("主 Agent", blocked["last_error"])
            denied = self.post(hook, "trial", content)
            self.assertIn(denied.status_code, (400, 403), denied.text)
            self.assertEqual(denied.json()["error"]["code"], "PERMISSION_DENIED")
            discover.assert_not_called()
            call.assert_not_called()
        self.assertEqual(self.history(scheduled), [])
        self.assertEqual(self.history(event), [])
