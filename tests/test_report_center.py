"""Report pages are private, chronological and independent of the grouped lookup."""
import unittest
from unittest.mock import patch

import test_mode_isolation as modes
import test_recent_research as recent
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control.memory import Memory
from stock_predict_mailer.control.store import Store

PATH = "/api/tasks/reports"


class ReportCenterTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    new = modes.ModeIsolationTests.new
    run_task = modes.ModeIsolationTests.run_task
    terminal = modes.ModeIsolationTests.terminal
    seed = recent.RecentResearchTests.seed

    def read(self, **params):
        response = self.client.get(PATH, headers=modes.STANDARD, params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def seed_at(self, owner, tid, subject, timestamp, status):
        self.seed(owner, tid, subject)
        task = self.server.store.task(tid)
        task["status"]["timestamp"] = timestamp
        task["artifacts"][0]["parts"][0]["data"]["analysis"]["status"] = status
        self.server.store.task(tid, task)

    def test_shanghai_days_status_and_literal_subject(self):
        owner = self.owner()
        self.seed_at(owner, "before", "SH600519", "2026-01-01T15:59:59.999Z", "ok")
        self.seed_at(owner, "start", "600519.sh", "2026-01-01T16:00:00Z", "ok")
        self.seed_at(owner, "end", "sh600519", "2026-01-02T23:59:59.999+08:00", "degraded")
        self.seed_at(owner, "after", "SH600519", "2026-01-02T16:00:00Z", None)
        self.seed(owner, "pattern", "Alpha_100%")
        day = {"start": "2026-01-02", "end": "2026-01-02"}
        self.assertEqual([i["id"] for i in self.read(q="SH600519", **day)["items"]], ["end", "start"])
        self.assertEqual([i["id"] for i in self.read(q="0519", status="ok", **day)["items"]], ["start"])
        self.assertEqual([i["id"] for i in self.read(status="unknown")["items"]], ["after"])
        self.assertEqual([i["id"] for i in self.read(q="a_100%", status="degraded")["items"]], ["pattern"])
        self.assertEqual(self.read(q="%x")["items"], [])

    def test_filters_before_cursor_and_delete(self):
        owner = self.owner()
        for i in range(15):
            self.seed(owner, str(i), "000001.SZ" if i % 2 == 0 else "000002.SZ")
        first = self.read(q="000001", limit=4)
        self.assertEqual([i["id"] for i in first["items"]], ["14", "12", "10", "8"])
        self.server.engine.memory.delete_task("8")
        tail = self.read(q="000001", before=first["next_before"], limit=4)
        self.assertEqual([i["id"] for i in tail["items"]], ["6", "4", "2", "0"])
        self.assertIsNone(tail["next_before"])

    def test_owner_mode_and_invalid_inputs(self):
        other = self.owner()
        owner = self.owner()
        self.seed(other, "other", "OTHER")
        self.seed(None, "public", "PUBLIC")
        self.seed(owner, "pro", "PRO", mode="professional")
        self.seed(owner, "legacy", "LEGACY", mode="legacy")
        self.seed(owner, "failed", "FAIL", state="failed")
        self.seed(owner, "child", "CHILD", context="parent")
        self.seed(owner, "dbg", "DEBUG", workflow={"debug": "step"})
        self.seed(owner, "main", "000001.SZ")
        result = self.read()
        self.assertEqual([item["id"] for item in result["items"]], ["main"])
        self.assertNotIn("private", str(result))
        for args in ("limit=51", "before=bad", "limit=0", "end=2026-02-29", "q=bad%0Atext", "q=a&q=b",
                     "start=2026-02-12&end=2026-02-11", "status=failed", "owner=other", "mode=all", "q="+"x"*201):
            self.assertEqual(self.client.get(PATH+"?"+args, headers=modes.STANDARD).status_code, 400, args)
        for headers in ({}, modes.PROFESSIONAL, modes.LEGACY):
            self.assertEqual(self.client.get(PATH, headers=headers).status_code, 403)
        del self.client.headers["X-Memory-Key"]
        self.assertEqual(self.client.get(PATH, headers=modes.STANDARD).status_code, 403)

    def test_index_existing_archive_and_invalid_rows(self):
        owner = self.owner()
        with self.server.store.db() as con:
            con.execute("DROP INDEX IF EXISTS personal_report_time")
            con.execute("INSERT INTO tasks VALUES ('invalid','not-json')")
        self.seed(owner, "old", "600519.SH")
        Memory(Store(self.f.root, self.f.key))
        with self.server.store.db() as con:
            self.assertIn("personal_report_time", {row[1] for row in con.execute("PRAGMA index_list(tasks)")})
        self.assertEqual(self.read()["items"][0]["id"], "old")
        self.seed_at(owner, "new", "600519.SH", "2026-01-05T16:00:00.000Z", "ok")
        self.assertEqual(self.read(limit=1)["items"][0]["id"], "new")

    def test_research_home_receipts(self):
        self.owner()
        cid = self.new(modes.STANDARD)
        prediction = {**MockPredictionAdapter().fetch(), "subject": "600519.SH"}
        tid = self.run_task(cid, modes.STANDARD, prediction=prediction, message="首页合成研究")
        self.terminal(tid, modes.STANDARD)
        watch = "/api/memory/watchlist"
        self.client.put(watch, headers=modes.STANDARD,
                        json={"action": "add", "revision": 0, "symbol": "SH600519"}).raise_for_status()

        def load():
            reports = self.read(limit=5)["items"]
            saved = self.client.get(watch, headers=modes.STANDARD).raise_for_status().json()
            return [r["id"] for r in reports], saved["symbols"]

        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            self.assertEqual(load(), ([tid], ["600519.SH"]))
            self.assertIn("600519.SH", self.client.get(f"/api/tasks/{tid}/report", headers=modes.STANDARD).text)
            self.owner()
            self.assertEqual(load(), ([], []))
            self.assertEqual(self.client.get(f"/api/tasks/{tid}/report", headers=modes.STANDARD).status_code, 403)

    def test_report_archive_receipts(self):
        self.owner()
        cid = self.new(modes.STANDARD)
        p = {**MockPredictionAdapter().fetch(), "subject": "600519.SH"}
        ids = []
        for question in ("首次分析", "核对来源"):
            tid = self.run_task(cid, modes.STANDARD, prediction=p, message=question)
            self.terminal(tid, modes.STANDARD)
            ids.append(tid)
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            first = self.read(q="SH600519", status="ok", limit=1)
            tail = self.read(q="SH600519", status="ok", limit=1, before=first["next_before"])
            self.assertEqual([first["items"][0]["id"], tail["items"][0]["id"]], ids[::-1])
            self.assertEqual(first["items"][0]["conversation_id"], cid)
            self.assertIsNone(tail["items"][0]["conversation_id"])
            self.assertEqual(self.read(status="degraded")["items"], [])
            self.assertIn("600519.SH", self.client.get(f"/api/tasks/{ids[0]}/report", headers=modes.STANDARD).text)
            self.owner()
            self.assertEqual(self.read()["items"], [])
            self.assertEqual(self.client.get(f"/api/tasks/{ids[0]}/report", headers=modes.STANDARD).status_code, 403)
