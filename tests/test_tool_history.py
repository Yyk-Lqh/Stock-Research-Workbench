"""Console history must page only the active owner's terminal events."""
import json
import unittest
from uuid import uuid4

import test_control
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
                       "before=", "status=running", "source=unknown", "owner=x", "q=" + "a" * 129):
            self.assertEqual(self.client.get(PATH + "?" + suffix).status_code, 400, suffix)
        self.assertEqual(self.client.get(PATH, headers={"X-Analysis-Mode": "legacy"}).status_code, 400)
        self.assertEqual(self.client.get(PATH, headers={"X-Memory-Key": "invalid"}).status_code, 403)
