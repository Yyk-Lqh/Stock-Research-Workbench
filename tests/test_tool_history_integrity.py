"""Malformed legacy JSON must not appear as measured usage or a text identifier."""
import unittest

import test_tool_history as history
from test_workflow_chat import MODE


class ToolHistoryIntegrityTests(unittest.TestCase):
    setUp = history.ToolHistoryTests.setUp
    tearDown = history.ToolHistoryTests.tearDown
    owner = history.ToolHistoryTests.owner
    task = history.ToolHistoryTests.task
    log = history.ToolHistoryTests.log
    page = history.ToolHistoryTests.page

    def test_statusless_event_requires_original_task_identity_and_mode(self):
        tid = self.task(self.owner())
        self.log(tid)
        self.assertEqual([item["task"] for item in self.page()["items"]], [tid])
        with self.server.store.db() as con:
            raw = con.execute("SELECT body FROM tasks WHERE id=?", (tid,)).fetchone()[0]
        for path, value in (("$.id", "other"), ("$.status", "{}"), ("$.metadata.mode", "corrupt")):
            with self.subTest(path=path):
                with self.server.store.db() as con:
                    con.execute("UPDATE tasks SET body=json_set(?,?,?) WHERE id=?", (raw, path, value, tid))
                self.assertEqual(self.page()["items"], [])
                self.assertEqual(self.page(view="usage")["items"], [])

    def test_only_string_bindings_are_visible_in_pages_and_usage(self):
        tid = self.task(self.owner())
        self.log(tid)
        for tool in ({"private": "hidden-value"}, ["hidden-value"], False, 5):
            self.log(tid, tool=tool)
        for query in ({}, {"view": "usage"}, {"q": "hidden-value"}):
            with self.subTest(query=query):
                items = self.page(**query)["items"]
                self.assertEqual([row["binding"] for row in items], [] if "q" in query else ["demo:price"])
                if "view" in query:
                    self.assertEqual(items[0]["count"], 1)

    def test_malformed_metadata_does_not_expose_its_payload_or_hide_a_valid_call(self):
        tid = self.task(self.owner(), "professional")
        damaged = {"private": "hidden-value"}
        self.server.store.task(tid, {"id": tid, "metadata": {"mode": "professional", "workflow": {
            "flow": {"id": damaged, "revision": [damaged]}, "graph": {"nodes": [], "edges": []}}}})
        self.log(tid, step=damaged, timestamp=[damaged], attempt=2)
        with self.subTest(view="events"):
            item, = self.page(MODE)["items"]
            self.assertEqual((item["binding"], item["attempt"]), ("demo:price", 2))
            for field in ("workflow", "revision", "step", "timestamp"):
                self.assertIsNone(item[field])
            self.assertNotIn("event_id", item)
        with self.subTest(view="usage"):
            usage, = self.page(MODE, view="usage")["items"]
            self.assertEqual(usage, {"binding": "demo:price", "count": 1, "recent": None})

    def test_missing_invalid_or_boolean_measurements_are_distinct_from_measured_zero(self):
        tid = self.task(self.owner())
        self.log(tid, duration_ms=0, attempt=1)
        for duration, attempt in ((True, True), (False, False), (-1, 0), (1.5, -1)):
            self.log(tid, duration_ms=duration, attempt=attempt)
        self.assertEqual([(row["duration_ms"], row["attempt"]) for row in self.page()["items"]],
                         [(None, None)] * 4 + [(0, 1)])

    def test_agent_turns_and_counts_require_integer_and_array_fields(self):
        tid = self.task(self.owner(), "professional")
        self.log(tid)
        self.log(tid, kind="agent_tool", iteration=True, order=1)
        self.log(tid)
        self.log(tid, kind="agent_tool", iteration=2, order=True, input_keys={"key": "hidden-value"},
                 output_keys="hidden-value")
        self.log(tid)
        self.log(tid, kind="agent_tool", iteration=3, order=2, input_keys=[], output_keys=["hidden-value"])
        good, malformed, missing = self.page(MODE)["items"]
        self.assertEqual([good[k] for k in ("iteration", "order", "input_count", "output_count")], [3, 2, 0, 1])
        self.assertEqual(malformed["iteration"], 2)
        self.assertNotIn("order", malformed)
        self.assertIsNone(malformed["input_count"])
        self.assertIsNone(malformed["output_count"])
        self.assertNotIn("iteration", missing)
