"""Two isolated reads of one evidence packet, adjudicated by the run owner."""
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

import test_workflow_extended_nodes as extended
import test_workflow_research as research
from test_workflow_chat import BASE, MODE

FLOW = "stock-joint-review"
PACKET = {"symbol": "600519.SH", "as_of": "2025-11-26", "source": "合成三季报第 2 页",
          "claim": "回款改善", "evidence": "模拟经营现金流 120 万元，上期为 100 万元。"}
RESEARCH = "研究意见 · 合成资料中现金流同比增加。"
RISK = "风控意见 · 缺少同口径应收账款数据。"
CHECKS = {"checked_sources": True, "checked_risk": True, "note": "仅记录现金流变化，回款原因待核实。"}


class JointReviewTests(unittest.TestCase):
    setUp = research.ResearchWorkflowTests.setUp
    access = research.ResearchWorkflowTests.access
    submit = research.ResearchWorkflowTests.submit
    terminal = research.ResearchWorkflowTests.terminal
    waiting = research.ResearchWorkflowTests.waiting
    result = research.ResearchWorkflowTests.result
    events = research.ResearchWorkflowTests.events
    model = research.ResearchWorkflowTests.model
    reply = staticmethod(research.ResearchWorkflowTests.reply)
    run_default_template = research.ResearchWorkflowTests.run_default_template
    resume = research.ResearchWorkflowTests.resume
    restart_console = extended.ExtendedWorkflowTests.restart_console

    def begin(self, **fields):
        return self.run_default_template(FLOW, **{**PACKET, **fields})

    def pause(self):
        self.provider.actions = [RESEARCH, RISK]
        task = self.begin(share=True)
        pending = self.waiting(task, "review")
        for value in (*PACKET.values(), RESEARCH, RISK):
            self.assertIn(value, pending["prompt"])
        self.assertFalse(any(e["kind"] in ("workflow_reply", "tool", "mail") for e in self.events({"id": task})))
        return task, pending

    def test_two_independent_perspectives_require_owner_and_survive_restart_without_new_calls(self):
        key = self.client.headers["X-Memory-Key"]
        tid, pending = self.pause()
        self.assertEqual(len(self.provider.requests), 2)
        first, second = [call["messages"] for call in self.provider.requests]
        self.assertNotEqual(first[-2]["content"], second[-2]["content"])
        self.assertEqual(first[-1], second[-1])
        for value in PACKET.values():
            self.assertIn(value, first[-1]["content"])
        self.assertNotIn(RESEARCH, str(second))
        self.assertNotIn(RISK, str(first))
        self.access()
        response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
            "node": "review", "request_id": pending["request_id"], "action": "approve", "values": CHECKS})
        self.assertEqual(response.status_code, 403)
        self.restart_console(key)
        self.resume(tid, "review", "approve", CHECKS)
        final = self.terminal(tid)
        receipt = self.result(final)
        self.assertEqual(receipt["opinions"], {"research": RESEARCH, "risk": RISK})
        self.assertEqual(receipt["decision"], "approved")
        self.assertEqual(receipt["checks"], CHECKS)
        for field in ("symbol", "as_of", "source", "claim"):
            self.assertEqual(receipt[field], PACKET[field])
        for value in (RESEARCH, RISK, CHECKS["note"]):
            self.assertIn(value, self.reply(final))
        history = f"{BASE}/{FLOW}/runs/{tid}"
        restored = self.client.get(history, headers=MODE).raise_for_status().json()["task"]
        self.assertEqual(self.result(restored), receipt)
        self.access()
        self.assertEqual(self.client.get(history, headers=MODE).status_code, 404)
        self.assertEqual(len(self.provider.requests), 2)

    def test_no_material_leaves_the_workflow_without_consent_or_with_an_oversized_packet(self):
        for fields, reason in (({}, "未授权"), ({"share": True, "evidence": "测" * 421}, "填写上限")):
            with self.subTest(reason=reason):
                final = self.terminal(self.begin(**fields))
                self.assertIn(reason, self.reply(final))
                self.assertFalse(self.provider.requests)
                self.assertFalse(any(e["kind"] in ("model", "tool", "mail") for e in self.events(final)))

    def test_no_consensus_is_published_if_returned_unchecked_or_timed_out(self):
        for action, check, outcome in (("more_evidence", True, "more_evidence"), ("approve", False, "incomplete"),
                                       ("timeout", False, "timeout")):
            with self.subTest(outcome=outcome):
                tid, pending = self.pause()
                if action == "timeout":
                    at = datetime.fromtimestamp(pending["expires_at"], UTC)
                    with patch("stock_predict_mailer.control.orchestrator.utcnow", return_value=at):
                        self.server.engine.expire_workflow_inputs()
                else:
                    self.resume(tid, "review", action, {**CHECKS, "checked_risk": check})
                final = self.terminal(tid)
                receipt = self.result(final)
                self.assertEqual(receipt["decision"], outcome)
                self.assertEqual(receipt["opinions"], {})
                self.assertNotIn(RESEARCH, self.reply(final))
                self.assertNotIn(RISK, self.reply(final))
                self.assertFalse(any(e["kind"] in ("mail", "tool") for e in self.events(final)))
        self.assertEqual(len(self.provider.requests), 6)

    def test_second_model_failure_never_reaches_approval_or_delivers_the_first_opinion(self):
        self.provider.actions = [RESEARCH, 400]
        final = self.terminal(self.begin(share=True))
        self.assertEqual(final["status"]["state"], "failed")
        self.assertFalse(final["artifacts"])
        self.assertEqual(len(self.provider.requests), 2)
        self.assertIsNone(self.server.engine.pauses.get(final["id"]))
        self.assertFalse(any(e["kind"] == "workflow_reply" for e in self.events(final)))

    def test_long_opinion_cannot_be_truncated_into_an_approval(self):
        self.provider.actions = [RESEARCH, "险" * 221]
        final = self.terminal(self.begin(share=True))
        self.assertIn("220", self.reply(final))
        self.assertNotIn(RESEARCH, self.reply(final))
        self.assertIsNone(self.server.engine.pauses.get(final["id"]))
        self.assertEqual(len(self.provider.requests), 2)
