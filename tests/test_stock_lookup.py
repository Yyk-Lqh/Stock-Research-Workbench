"""Personal symbol lookup combines only exact, caller-owned results."""
import unittest
from unittest.mock import patch

import test_mode_isolation as modes
import test_recent_research as recent
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control.recent_research import stock_lookup

PATH = "/api/tasks/stock"


class StockLookupTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    new = modes.ModeIsolationTests.new
    run_task = modes.ModeIsolationTests.run_task
    terminal = modes.ModeIsolationTests.terminal
    seed = recent.RecentResearchTests.seed

    def lookup(self, symbol):
        result = self.client.get(PATH, params={"symbol": symbol}, headers=modes.STANDARD)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def test_exact_matches_only(self):
        other = self.owner()
        owner = self.owner()
        self.seed(other, "other", "000001.SZ")
        self.seed(owner, "similar", "000001.SZ extra")
        self.seed(owner, "market", "000001.SH")
        self.seed(owner, "pro", "000001.SZ", mode="professional")
        self.seed(owner, "child", "000001.SZ", context="parent")
        self.seed(owner, "first", "sz000001")
        self.seed(owner, "second", "000001.SZ")
        result = self.lookup(" sz000001 ")
        self.assertEqual(result["symbol"], "000001.SZ")
        self.assertEqual(result["latest"]["id"], "second")
        self.assertEqual(result["latest"]["count"], 2)
        self.assertNotIn("private", str(result))
        self.assertEqual(self.lookup("bj830001"), {"symbol": "830001.BJ", "revision": 0, "watched": False, "latest": None})

    def test_lookup_uses_only_read_only_connections(self):
        owner = self.owner()
        self.seed(owner, "example", "000001.SZ")
        with patch.object(self.server.store, "db", side_effect=AssertionError("writer connection requested")):
            result = stock_lookup(self.server.engine.memory, owner, {"symbol": ["sz000001"]})
        self.assertEqual(result["latest"]["id"], "example")

    def test_validation_and_permissions(self):
        self.owner()
        for args in ("", "symbol=", "symbol=600519", "symbol=SH600519&symbol=SZ000001",
                     "symbol=SH600519&owner=other", "symbol=600519.HK", "symbol=ＳＨ600519"):
            self.assertEqual(self.client.get(PATH+"?"+args, headers=modes.STANDARD).status_code, 400, args)
        for headers in ({}, modes.PROFESSIONAL, modes.LEGACY):
            self.assertEqual(self.client.get(PATH+"?symbol=SH600519", headers=headers).status_code, 403)
        del self.client.headers["X-Memory-Key"]
        self.assertEqual(self.client.get(PATH+"?symbol=SH600519", headers=modes.STANDARD).status_code, 403)

    def test_watchlist_revision_and_privacy(self):
        self.owner()
        def add(symbol, revision):
            return self.client.put("/api/memory/watchlist", headers=modes.STANDARD,
                                   json={"revision": revision, "action": "add", "symbol": symbol})
        initial = self.lookup("SH600519")
        self.assertEqual(add("SZ000001", 0).status_code, 200)
        self.assertEqual(add("SH600519", initial["revision"]).status_code, 409)
        updated = self.lookup("600519.SH")
        self.assertFalse(updated["watched"])
        self.assertNotIn("000001", str(updated))
        self.assertEqual(add("SH600519", updated["revision"]).status_code, 200)
        self.assertTrue(self.lookup("600519.SH")["watched"])
        self.owner()
        self.assertEqual(self.lookup("SH600519"), initial)

    def test_lookup_receipts(self):
        self.owner()
        cid = self.new(modes.STANDARD)
        prediction = {**MockPredictionAdapter().fetch(), "subject": "600519.SH"}
        tid = self.run_task(cid, modes.STANDARD, prediction=prediction, message="合成研究")
        self.terminal(tid, modes.STANDARD)
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            result = self.lookup("SH600519")
            self.assertEqual(result["latest"]["id"], tid)
            self.assertFalse(result["watched"])
            self.assertEqual(self.client.put("/api/memory/watchlist", headers=modes.STANDARD,
                             json={"revision": result["revision"], "action": "add", "symbol": result["symbol"]}).status_code, 200)
            saved = self.lookup("600519.sh")
            self.assertTrue(saved["watched"])
            self.assertEqual(saved["latest"]["conversation_id"], cid)
            self.assertIn("600519.SH", self.client.get(f"/api/tasks/{tid}/report", headers=modes.STANDARD).text)
            self.owner()
            isolated = self.lookup("600519.SH")
            self.assertFalse(isolated["watched"])
            self.assertIsNone(isolated["latest"])
