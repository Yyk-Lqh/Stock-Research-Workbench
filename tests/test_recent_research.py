"""Recent personal reports are grouped before pagination and never resubmitted."""
import unittest
from unittest.mock import patch

import test_mode_isolation as modes
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control.orchestrator import a2a_task

PATH = "/api/tasks/research"


class RecentResearchTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    new = modes.ModeIsolationTests.new
    run_task = modes.ModeIsolationTests.run_task
    terminal = modes.ModeIsolationTests.terminal

    def read(self, **params):
        response = self.client.get(PATH, params=params, headers=modes.STANDARD)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def seed(self, owner, name, symbol, *, mode="standard", state="completed", context=None, workflow=None):
        prediction = {"subject": symbol, "synthetic": True}
        task = a2a_task(name, state, mode=mode, context_id=context, workflow=workflow,
                        result={"analysis": {"prediction": prediction, "status": "degraded"}}, brief={"subject": "ignore", "recipient": "private"})
        task["status"]["timestamp"] = "2026-01-02T12:00:00+08:00"
        if owner:
            self.server.engine.memory.bind_child(owner, "", name, task=task)
        else:
            self.server.store.task(name, task)

    def test_personal_scope_and_main_reports_only(self):
        other = self.owner()
        owner = self.owner()
        self.seed(other, "another", "OTHER")
        self.seed(None, "shared", "SHARED")
        self.seed(owner, "mine", "600519.sh")
        self.seed(owner, "child", "CHILD", context="mine")
        self.seed(owner, "debug", "DEBUG", workflow={"debug": "step"})
        self.seed(owner, "failed", "FAIL", state="failed")
        self.seed(owner, "pro", "PRO", mode="professional")
        self.seed(owner, "legacy", "OLD", mode="legacy")
        self.seed(owner, "empty", "  ")
        self.seed(owner, "invalid", 42)
        self.server.store.task("no-result", a2a_task("no-result", "completed", mode="standard"))
        self.server.engine.memory.bind_child(owner, "", "no-result")
        page = self.read()
        self.assertEqual([item["id"] for item in page["items"]], ["mine"])
        self.assertEqual(page["items"][0]["subject"], "600519.SH")
        self.assertIsNone(page["items"][0]["conversation_id"])
        self.assertEqual(page["items"][0]["analysis_status"], "degraded")
        self.assertNotIn("private", str(page))
        for headers in ({}, modes.PROFESSIONAL, modes.LEGACY):
            self.assertEqual(self.client.get(PATH, headers=headers).status_code, 403)
        del self.client.headers["X-Memory-Key"]
        self.assertEqual(self.client.get(PATH, headers=modes.STANDARD).status_code, 403)

    def test_group_first_and_exact_history_with_ties(self):
        owner = self.owner()
        for i, name in enumerate(["sh600519", "600519.SH", "600519.SH extra", "000001.SZ", "SH600519"]):
            self.seed(owner, str(i), name)
        first = self.read(limit=1)
        self.assertEqual(first["items"][0]["count"], 3)
        self.assertEqual(first["items"][0]["id"], "4")
        second = self.read(before=first["next_before"], limit=2)
        self.assertEqual([item["id"] for item in second["items"]], ["3", "2"])
        self.assertIsNone(second["next_before"])
        history = self.read(subject="600519.sh", limit=2)
        self.assertEqual([item["id"] for item in history["items"]], ["4", "1"])
        page = self.read(subject="sh600519", before=history["next_before"])
        self.assertEqual([item["id"] for item in page["items"]], ["0"])
        self.assertIsNone(page["next_before"])
        self.assertEqual(self.read(subject="6005")["items"], [])

    def test_invalid_filters(self):
        self.owner()
        for query in ("owner=other", "limit=0", "limit=51", "limit=1&limit=2", "before=x", "before=%7C0",
                      "subject=", "subject=bad%0Aname", "subject=" + "x"*201, "subject=A&subject=B"):
            self.assertEqual(self.client.get(PATH+"?"+query, headers=modes.STANDARD).status_code, 400, query)

    def test_report_replay_conversation_removal_and_fallback(self):
        self.owner()
        cid = self.new(modes.STANDARD)
        p = {**MockPredictionAdapter().fetch(), "subject": "600519.SH"}
        first = self.run_task(cid, modes.STANDARD, prediction=p, message="首次研究")
        self.terminal(first, modes.STANDARD)
        initial = self.read()["items"][0]
        self.assertEqual(initial["conversation_id"], cid)
        self.assertEqual(initial["model_version"], p["model_version"])
        self.assertTrue(initial["synthetic"])
        self.assertEqual(initial["analysis_status"], "ok")
        second = self.run_task(cid, modes.STANDARD, prediction=p, message="二次研究")
        self.terminal(second, modes.STANDARD)
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            latest = self.read()["items"][0]
            self.assertEqual((latest["id"], latest["count"], latest["conversation_id"]), (second, 2, cid))
            previous = self.read(subject="SH600519")["items"][1]
            self.assertEqual(previous["id"], first)
            self.assertIsNone(previous["conversation_id"])
            self.client.delete("/api/conversations/"+cid, headers=modes.STANDARD).raise_for_status()
            self.assertIsNone(self.read()["items"][0]["conversation_id"])
            report = self.client.get(f"/api/tasks/{first}/report", headers=modes.STANDARD)
            self.assertEqual(report.status_code, 200, report.text[:100])
            self.assertIn("600519.SH", report.text)
            self.client.delete("/api/tasks/"+second, headers=modes.STANDARD).raise_for_status()
            fallback = self.read()["items"][0]
            self.assertEqual((fallback["id"], fallback["count"]), (first, 1))
            self.owner()
            self.assertEqual(self.read()["items"], [])
            self.assertEqual(self.client.get(f"/api/tasks/{first}/report", headers=modes.STANDARD).status_code, 403)
