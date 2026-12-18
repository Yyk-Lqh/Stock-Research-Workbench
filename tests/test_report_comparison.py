"""Two historical reports are compared without executing any task."""
import unittest
from unittest.mock import patch

import test_mode_isolation as modes
import test_recent_research as recent
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter

PATH = "/api/tasks/compare"


class ComparisonTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    new = modes.ModeIsolationTests.new
    run_task = modes.ModeIsolationTests.run_task
    terminal = modes.ModeIsolationTests.terminal
    seed = recent.RecentResearchTests.seed

    def compare(self, left="one", right="two", status=200):
        response = self.client.get(PATH, params={"left": left, "right": right}, headers=modes.STANDARD)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def add(self, owner, tid, subject="SH600519", **fields):
        self.seed(owner, tid, subject)
        task = self.server.store.task(tid)
        analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        analysis.update(status="ok", analysis_model={"name": "本地分析", "config_revision": "private"})
        analysis["prediction"].update({"model_version": "v1", "direction": "up", "generated_at": "2025-04-01T00:00:00Z",
                                       "valid_until": "2025-04-02T00:00:00Z", "horizon": {"value": 1, "unit": "hours"},
                                       "synthetic": False, **fields})
        self.server.store.task(tid, task)

    def test_order_alias_expiry_and_offsets(self):
        owner = self.owner()
        self.add(owner, "one")
        self.add(owner, "two", "600519.sh", generated_at="2025-04-01T08:00:00+08:00", direction="down", model_version="v2")
        result = self.compare("two", "one")
        self.assertEqual(result["symbol"], "600519.SH")
        self.assertEqual([r["id"] for r in result["items"]], ["two", "one"])
        self.assertEqual(result["items"][0]["direction"], "down")
        self.assertEqual(result["items"][1]["analysis_model"], "本地分析")
        self.assertEqual(result["issues"], [])
        self.assertNotIn("private", str(result))
        self.assertNotIn("conversation", str(result))

    def test_scope_and_deleted_reports_are_indistinguishable(self):
        other = self.owner()
        owner = self.owner()
        self.add(owner, "one")
        self.add(other, "other")
        self.seed(None, "shared", "SH600519")
        self.seed(owner, "pro", "SH600519", mode="professional")
        self.seed(owner, "legacy", "SH600519", mode="legacy")
        self.seed(owner, "failed", "SH600519", state="failed")
        self.seed(owner, "child", "SH600519", context="parent")
        self.seed(owner, "debug", "SH600519", workflow={"debug": "step"})
        self.add(owner, "gone")
        self.server.engine.memory.delete_task("gone")
        expected = self.compare("one", "missing", 404)
        for key in ("other", "shared", "pro", "legacy", "failed", "child", "debug", "gone"):
            self.assertEqual(self.compare(key, "one", 404), expected)
        for headers in ({}, modes.LEGACY, modes.PROFESSIONAL):
            self.assertEqual(self.client.get(PATH+"?left=one&right=two", headers=headers).status_code, 403)
        del self.client.headers["X-Memory-Key"]
        self.assertEqual(self.client.get(PATH+"?left=one&right=two", headers=modes.STANDARD).status_code, 403)

    def test_invalid_pair(self):
        owner = self.owner()
        for q in ("", "left=a", "left=a&right=a", "left=a&right=x&left=b", "left=a&right=b&owner=x",
                  "left=a&right=%20", "left=a&right="+"b"*65):
            self.assertEqual(self.client.get(PATH+"?"+q, headers=modes.STANDARD).status_code, 400, q)
        self.add(owner, "one", "000001.SH")
        self.add(owner, "two", "SZ000001")
        self.compare(status=400)
        for tid in ("x", "y"):
            self.add(owner, tid, "示例")
        self.compare("x", "y", 400)

    def test_incompatible_fields_and_numeric_zero(self):
        owner = self.owner()
        self.add(owner, "one", value=0, value_unit="元")
        self.add(owner, "two", synthetic=True, horizon={"value": 1, "unit": "calendar_days"},
                 generated_at="2025-04-01T01:00:00Z", valid_until="2025-04-03T00:00:00Z",
                 value=10, value_unit="%", direction=None)
        result = self.compare()
        self.assertEqual(result["items"][0]["value"], 0)
        self.assertEqual(set(result["issues"]), {"horizon", "source", "generated_at", "valid_until", "value_unit", "output"})

    def test_partial_legacy_data(self):
        owner = self.owner()
        self.seed(owner, "one", "SH600519")
        self.add(owner, "two", horizon={"value": True, "unit": "hours"}, synthetic="yes", generated_at="bad",
                 value=True, direction="other")
        result = self.compare()
        self.assertIn("incomplete", result["issues"])
        self.assertIn("degraded", result["issues"])
        for key in ("horizon", "generated_at", "value", "direction", "synthetic"):
            self.assertIsNone(result["items"][1][key])

    def test_comparison_receipts(self):
        self.owner()
        cid = self.new(modes.STANDARD)
        ids = []
        for i, direction in enumerate(("up", "flat")):
            p = {**MockPredictionAdapter().fetch(), "subject": "600519.SH", "direction": direction,
                 "prediction_id": "comparison-"+str(i), "model_version": "fixture-"+str(i)}
            tid = self.run_task(cid, modes.STANDARD, prediction=p, message="合成对照")
            self.terminal(tid, modes.STANDARD)
            ids.append(tid)
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            rows = self.compare(*ids)["items"]
            self.assertEqual([r["direction"] for r in rows], ["up", "flat"])
            self.assertEqual([r["model_version"] for r in rows], ["fixture-0", "fixture-1"])
            self.assertIn("600519.SH", self.client.get(f"/api/tasks/{ids[1]}/report", headers=modes.STANDARD).text)
            self.owner()
            self.compare(*ids, status=404)
