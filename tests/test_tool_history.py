"""Console history must page only the active owner's terminal events."""
import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import test_control
import test_mode_isolation as modes
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control import finance_tools
from test_workflow_chat import MODE

PATH = "/api/memory/tools/history"


class ToolHistoryTests(unittest.TestCase):
    setUp = test_control.ConsoleAPITests.setUp
    tearDown = test_control.ConsoleAPITests.tearDown

    def owner(self):
        value = self.client.post("/api/memory/access").json()
        self.client.headers["X-Memory-Key"] = value["key"]
        return value["owner"]

    def task(self, owner, mode="standard"):
        store, tid = self.server.store, uuid4().hex
        store.task(tid, {"id": tid, "metadata": {"mode": mode}, "private": "hidden-value"})
        if owner:
            with store.db() as con:
                con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (tid, owner, "fixture"))
        return tid

    def log(self, tid, **fields):
        self.server.store.append_event(tid, {"kind": "tool", "step": "read", "tool": "demo:price",
                                             "transport": "mcp", "status": "completed", "duration_ms": 7,
                                             "timestamp": "2026-12-12T09:00:00+00:00", "label": "hidden-value",
                                             "arguments": {"secret": "hidden-value"}, **fields})

    def page(self, headers=None, **query):
        result = self.client.get(PATH, params=query, headers=headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertNotIn("hidden-value", result.text)
        return result.json()

    def test_isolation_and_stable_pagination(self):
        other = self.owner()
        first = self.owner()
        tid = self.task(first)
        self.log(tid, status="failed", code="TOOL_FAILED", attempt=1)
        self.log(tid, attempt=2)
        self.log(tid, kind="tool_receipt", status="returned")
        self.log(tid, kind="agent_tool")
        self.log(tid, status="running")
        pro = self.task(first, "professional")
        self.log(pro, tool="stock:daily_bars", transport="market")
        for private in [self.task(other), self.task(None), self.task(first, "legacy")]:
            self.log(private, tool="secret:hidden-value")
        page = self.page(limit=1)
        self.assertEqual([row["attempt"] for row in page["items"]], [2])
        self.assertNotIn("event_id", page["items"][0])
        self.assertNotIn("event_id", self.page(MODE)["items"][0])
        self.log(tid, attempt=3)
        older = self.page(limit=1, before=page["next_before"])
        self.assertIsNone(older["next_before"])
        self.assertEqual(older["items"][0]["code"], "TOOL_FAILED")
        self.assertEqual([e["task"] for e in self.page(MODE)["items"]], [pro])
        self.assertEqual(len(self.page(source="mcp", status="failed", q="PRICE")["items"]), 1)
        self.assertEqual(self.page(q="%")["items"], [])
        self.assertEqual(self.page(source="market")["items"], [])
        self.owner()
        self.assertFalse(self.page(before=page["next_before"])["items"])

    def test_usage_matches_terminal_attempts_across_tasks_in_event_order(self):
        peer = self.task(self.owner())
        owner = self.owner()
        first, second = self.task(owner), self.task(owner)
        self.log(first, attempt=1, status="failed")
        self.log(first, attempt=2)
        self.log(first, tool="demo:other")
        stamp = "2026-12-11T00:00:00Z"
        self.log(second, timestamp=stamp)
        for noise in ({"status": "running"}, {"kind": "step"}, {"kind": "agent_tool"}, {"transport": "invalid"}):
            self.log(second, **noise)
        for private in (peer, self.task(owner, "professional"), self.task(None)):
            self.log(private)
        usage = self.page(view="usage")
        self.assertFalse(usage["truncated"])
        self.assertEqual(usage["items"], [
            {"binding": "demo:price", "count": 3, "recent": stamp},
            {"binding": "demo:other", "count": 1, "recent": "2026-12-12T09:00:00+00:00"},
        ])
        self.assertEqual(sum(row["count"] for row in usage["items"]), len(self.page()["items"]))

    def test_exact_recent_attempts_ignore_similar_names_and_running_events(self):
        owner = self.owner()
        task = self.task(owner)
        for attempt in range(1, 5):
            self.log(task, attempt=attempt)
        self.log(task, tool="demo:price_extra")
        self.log(task, status="running")
        self.log(self.task(owner, "professional"))
        items = self.page(modes.STANDARD, binding="demo:price", limit=3)["items"]
        self.assertEqual([item["attempt"] for item in items], [4, 3, 2])
        self.assertTrue(all(item["task"] == task and item["binding"] == "demo:price" for item in items))

    def test_common_tools_receipts(self):
        self.owner()
        headers = modes.STANDARD
        first, last = finance_tools.PERFORMANCE, finance_tools.AVERAGES
        for key in (first, last):
            self.client.put("/api/memory/tools/" + key, headers=headers).raise_for_status()
        ids = []
        for index, key in enumerate((first, first, last)):
            prediction = {**MockPredictionAdapter().fetch(), "prediction_id": f"common-{index}"}
            cid = modes.ModeIsolationTests.new(self, headers)
            tid = modes.ModeIsolationTests.run_task(self, cid, headers, prediction=prediction,
                                                    tools=[key], tool_selection="installed", message="合成工具验收")
            modes.ModeIsolationTests.terminal(self, tid, headers)
            ids.append(tid)
        self.client.delete("/api/memory/tools/" + first, headers=headers).raise_for_status()
        usage = self.page(headers, view="usage")["items"]
        self.assertEqual([(row["binding"], row["count"]) for row in usage], [(last, 1), (first, 2)])
        catalog = self.client.get("/api/memory/tools", headers=headers).raise_for_status().json()["tools"]
        self.assertEqual([entry["id"] for entry in catalog if entry["installed"]], [last])
        items = self.page(headers, binding=first, limit=3)["items"]
        self.assertEqual([row["task"] for row in items], ids[1::-1])
        self.assertFalse(self.page(modes.PROFESSIONAL, view="usage")["items"])
        self.owner()
        self.assertFalse(self.page(headers, view="usage")["items"])
        self.assertFalse(self.page(headers, binding=first, limit=3)["items"])

    def test_history_reader_cannot_write_and_sees_only_committed_events(self):
        from stock_predict_mailer.control.tool_history import page

        owner = self.owner()
        tid = self.task(owner)
        self.log(tid)
        store = self.server.store
        with store.history_reader() as reader:
            with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                reader.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)", (tid, "{}"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            with store.db() as writer:
                writer.execute("INSERT INTO task_events(task_id,body) SELECT task_id,body FROM task_events WHERE task_id=?", (tid,))
                jobs = [pool.submit(page, store, owner, "standard", query) for query in ({}, {"view": ["usage"]})]
                self.assertEqual(len(jobs[0].result(timeout=5)["items"]), 1)
                self.assertEqual(jobs[1].result(timeout=5)["items"][0]["count"], 1)
        self.assertEqual(len(self.page()["items"]), 2)
        self.assertEqual(self.page(view="usage")["items"][0]["count"], 2)

    def test_binding_matches_exactly_before_limit(self):
        tid = self.task(self.owner())
        self.log(tid)
        for other in ("demo:price_more", "demo:Price", "peer:price", "demo:price.2"):
            self.log(tid, tool=other)
        self.assertEqual([row["binding"] for row in self.page(binding="demo:price", limit=1)["items"]], ["demo:price"])
        self.assertFalse(self.page(binding="price")["items"])
        self.assertEqual(self.client.get(PATH, params={"binding": "a" * 194}).status_code, 400)

    def test_summary_uses_only_measured_integer_counts_from_this_completed_event(self):
        tid = self.task(self.owner())
        self.log(tid)
        self.log(tid, tool_counts={"argument_count": 1, "fact_count": 0, "point_count": 5, "raw": "hidden-value"})
        self.log(tid, tool_counts={"argument_count": True, "fact_count": -1, "point_count": 2**31})
        self.log(tid, tool_counts={"argument_count": "hidden-value", "fact_count": [], "point_count": 1.5})
        self.log(tid, tool_counts={"raw": "hidden-value" * 100, "fact_count": 99})
        self.log(tid, tool_counts='{"fact_count":99}')
        self.log(tid, status="failed", tool_counts={"fact_count": 4})
        keys = {"argument_count", "fact_count", "point_count"}
        rows = self.page()["items"]
        self.assertEqual([{k: item[k] for k in item.keys() & keys} for item in rows],
                         [{}, {}, {}, {}, {}, {"argument_count": 1, "fact_count": 0, "point_count": 5}, {}])

    def test_damaged_legacy_event_cannot_block_upgrade_or_expose_its_payload(self):
        from stock_predict_mailer.control.store import Store

        owner = self.owner()
        tid = self.task(owner)
        store = self.server.store
        self.log(tid, tool="fixture:old", transport=None, provider="fixture")
        with store.db() as con:
            con.execute("DROP INDEX task_execution_history")
            con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)", (tid, "{hidden-value"))
        Store(self.f.root, self.f.key)
        items = self.page()["items"]
        self.assertEqual([(e["binding"], e["source"]) for e in items], [("fixture:old", "mcp")])

    def test_combined_filters_trace_and_scoped_usage(self):
        other = self.task(self.owner(), "professional")
        owner = self.owner()
        tid = self.task(owner, "professional")
        self.log(other, tool="another:tool")
        self.log(self.task(owner), tool="another:tool")
        workflow = {"flow": {"id": "demo-flow", "revision": "8" * 64, "input": "hidden-value"},
                    "graph": {"nodes": [{"id": "read", "data": {"config": {
                        "contracts": {"demo:price": "c" * 64}, "arguments": {"key": "hidden-value"}}}}],
                              "edges": [{"source": "read", "target": "report"}, {"source": "read", "target": "report"}]}}
        self.server.store.task(tid, {"id": tid, "metadata": {"workflow": workflow}})
        self.log(tid, timestamp="2026-12-11T23:59:59+08:00")
        self.log(tid, timestamp="2026-12-11T16:00:00Z", code="TOOL_FAILED", status="failed")
        self.log(tid, kind="agent_tool", iteration=2, strategy="react", order=3, input_keys=["hidden-value"], status="failed")
        self.log(tid, timestamp="2026-12-12T16:00:00+00:00")
        self.log(tid, kind="agent_tool", iteration=3, step="other")
        filters = dict(start="2026-12-12", end="2026-12-12", task=tid, workflow="demo-flow", step="read", code="tool_failed")
        result, = self.page(MODE, **filters)["items"]
        self.assertEqual((result["workflow"], result["revision"], result["contract"]), ("demo-flow", "8" * 64, "c" * 64))
        self.assertEqual((result["iteration"], result["input_count"], result["output_count"]), (2, 1, None))
        self.assertEqual(result["downstream"], ["report"])
        self.assertEqual((result["strategy"], result["order"]), ("react", 3))
        self.assertEqual(len(self.page(MODE, start=filters["start"], end=filters["end"])["items"]), 1)
        self.assertNotIn("iteration", self.page(MODE, limit=1)["items"][0])
        for field in ("task", "workflow", "step", "code"):
            self.assertEqual(self.page(MODE, **{**filters, field: "DIFFERENT"})["items"], [])
        self.assertFalse(self.page(**filters)["items"])
        usage, = self.page(MODE, view="usage")["items"]
        self.assertEqual(usage, {"binding": "demo:price", "count": 3, "recent": "2026-12-12T16:00:00+00:00"})
        self.owner()
        self.assertEqual(self.page(MODE, view="usage")["items"], [])
        self.assertEqual(self.page(MODE, task=tid)["items"], [])

    def test_filters_validate_and_keep_older_events(self):
        owner = self.owner()
        tid = self.task(owner)
        self.log(tid, transport="local", tool="stock:performance")
        with self.server.store.db() as con:
            for _ in range(105):
                key = uuid4().hex
                con.execute("INSERT INTO tasks VALUES (?,?)", (key, json.dumps({"metadata": {"request": {}}})))
                con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (key, owner, "fixture"))
        self.log(tid, kind="mail", status="simulated", recipient="hidden-value")
        self.log(tid, transport="http", tool=None, target="hidden-value")
        self.assertEqual([x["source"] for x in self.page()["items"]], ["http", "mail", "local"])
        self.assertEqual(self.page(source="local")["items"][0]["task"], tid)
        for suffix in ("limit=0", "limit=51", "limit=2&limit=3", "before=0", "before=9223372036854775808",
                       "before=", "status=running", "source=unknown", "owner=x", "q=" + "a" * 129,
                       "start=2026-02-30", "end=20261211", "end=2026-01-01&start=2026-01-02", "view=all",
                       "task=a&task=b", "step=%00", "workflow=" + "q" * 129, "code=%25", "view=usage&before=2"):
            self.assertEqual(self.client.get(PATH + "?" + suffix).status_code, 400, suffix)
        self.assertEqual(self.client.get(PATH, headers={"X-Analysis-Mode": "legacy"}).status_code, 400)
        self.assertEqual(self.client.get(PATH, headers={"X-Memory-Key": "invalid"}).status_code, 403)
