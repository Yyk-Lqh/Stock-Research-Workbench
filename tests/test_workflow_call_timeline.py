"""Synthetic older receipts and scope boundaries for historical node timelines."""
import json
import sqlite3
import unittest

from stock_predict_mailer.control import workflow_call_timeline as timeline


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.execute("CREATE TABLE task_events(seq INTEGER PRIMARY KEY, task_id TEXT, body TEXT)")

    def log(self, task="current", **values):
        event = {"kind": "tool", "tool": "m:read", "transport": "mcp", "step": "fetch", "status": "completed",
                 "arguments": {"query": "PRIVATE"}, "label": "PRIVATE", **values}
        return str(self.con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)",
                                    (task, json.dumps(event))).lastrowid)

    def read(self, seq, kind="tool"):
        result = timeline.read(self.con, {"task": "current", "step": "fetch", "event_id": seq}, kind)
        self.assertNotIn("PRIVATE", str(result))
        return result

    def test_missing_attempt_and_restarted_numbering(self):
        first = self.log(attempt=1, status="failed")
        self.log(attempt=3)
        self.log(attempt=1)
        self.log(attempt=2, tool="m:other")
        self.log()
        self.log(attempt=2)
        items = self.read(first)["items"]
        self.assertEqual([i for i, item in enumerate(items) if item.get("gap")], [1, 3, 5])
        self.assertFalse(any("retry_of" in row for row in items))

    def test_recovery_and_agent_require_a_matching_adjacent_receipt(self):
        first = self.log(status="failed", attempt=1)
        self.log(kind="workflow_tool_recovery", selected="retry", attempt=2, interval_ms=10)
        self.log(attempt=2)
        self.log(kind="workflow_tool_recovery", selected="PRIVATE", attempt=2)
        self.log()
        self.log(kind="agent_tool", iteration=3, order=4, step="another")
        self.log()
        self.log(kind="agent_tool", iteration=4, order=5, strategy="react", input_keys=["PRIVATE"])
        rows = self.read(first)["items"]
        self.assertFalse(any("decision" in row for row in rows))
        self.assertNotIn("iteration", rows[2])
        self.assertEqual((rows[3]["iteration"], rows[3]["order"]), (4, 5))
        self.assertFalse(any("retry_of" in row for row in self.read(first, "analysis")["items"]))

    def test_centered_window_is_bounded_and_scoped(self):
        events = []
        for i in range(65):
            events.append(self.log(attempt=i+1))
            self.log(task="other", tool="PRIVATE")
            self.log(step="another", tool="PRIVATE")
            self.log(status="running", tool="PRIVATE")
        middle = self.read(events[32])
        self.assertTrue(middle["more_before"] and middle["more_after"])
        self.assertEqual([row["event_id"] for row in middle["items"]], events[12:53])
        self.assertNotIn("gap", middle["items"][0])
        self.assertFalse(self.read(events[0])["more_before"])
        self.assertFalse(self.read(events[-1])["more_after"])

    def test_http_target_redacted_and_unrelated_sequence_numbers_not_gaps(self):
        first = self.log(transport="http", tool="PRIVATE", status="failed", attempt=1)
        self.log(task="other")
        self.log(transport="http", tool="PRIVATE", attempt=2)
        one, two = self.read(first, "http")["items"]
        self.assertEqual(one["binding"], "http")
        self.assertEqual(two["retry_of"], first)
