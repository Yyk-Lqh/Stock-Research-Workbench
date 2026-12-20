"""Professional canvas task and event snapshots read consistent, authorized data."""
import json
import sqlite3
import unittest
from unittest.mock import patch

import test_workflow_nodes as fixture
from test_workflow_chat import MODE


class RunSnapshotTests(unittest.TestCase):
    setUp = fixture.VariableWorkflowTests.setUp
    tearDown = fixture.VariableWorkflowTests.tearDown
    access = fixture.VariableWorkflowTests.access
    save = fixture.VariableWorkflowTests.save
    submit = fixture.VariableWorkflowTests.submit
    terminal = fixture.VariableWorkflowTests.terminal
    run_flow = fixture.VariableWorkflowTests.run_flow

    def completed(self):
        self.access()
        task = self.run_flow(self.save("原子读取", fixture.classification()), "行情")
        self.assertEqual(task["status"]["state"], "completed")
        return task, f"/api/tasks/{task['id']}/events"

    def test_tail_has_matching_public_task_and_events_without_changing_old_response(self):
        task, url = self.completed()
        store = self.server.store
        tid = task["id"]
        saved = store.task(tid)
        old = self.client.get(url, headers=MODE).raise_for_status().json()
        self.assertEqual(set(old), {"events"})
        self.assertTrue(old["events"])
        page = self.client.get(url + "?after=0&snapshot=1", headers=MODE).raise_for_status().json()
        self.assertEqual(page["events"], old["events"])
        self.assertEqual(page["task"], task)
        self.assertEqual(store.task(tid), saved)
        cursor = page["events"][-1]["seq"]
        latest = self.client.get(f"{url}?after={cursor}&snapshot=1", headers=MODE).raise_for_status().json()
        self.assertEqual(latest, {"task": task, "events": []})

    def test_only_last_page_includes_task_and_public_redaction_is_identical(self):
        task, url = self.completed()
        store = self.server.store
        tid = task["id"]
        saved = store.task(tid)
        config = saved["metadata"]["workflow"]["graph"]["nodes"][0]["data"]
        config.update(type="database", config={"path": "private-example.sqlite"})
        store.task(tid, saved)
        private = "hidden-original-document"
        with store.db() as con:
            row = {"kind": "node_result", "step": "lookup", "summary": {"citation_id": "a", "text": private}}
            con.executemany("INSERT INTO task_events(task_id,body) VALUES (?,?)",
                            [(tid, json.dumps(row))] * 101)
        first = self.client.get(url + "?after=0&snapshot=1", headers=MODE).raise_for_status().json()
        self.assertNotIn("task", first)
        self.assertEqual(len(first["events"]), 100)
        after = first["events"][-1]["seq"]
        last = self.client.get(f"{url}?after={after}&snapshot=1", headers=MODE).raise_for_status().json()
        self.assertGreater(last["events"][0]["seq"], after)
        self.assertEqual(last["task"], self.client.get(url.removesuffix("/events"), headers=MODE).json())
        self.assertEqual(last["events"], self.client.get(f"{url}?after={after}", headers=MODE).json()["events"])
        self.assertNotIn(private, json.dumps([first, last]))
        self.assertNotIn("private-example.sqlite", json.dumps(last))
        self.assertIn(private, json.dumps(store.events(tid, after)))
        self.assertEqual(store.task(tid), saved)

    def test_snapshot_requires_explicit_professional_mode_and_current_owner(self):
        _, url = self.completed()
        for suffix in ("?snapshot=", "?snapshot=false", "?snapshot=1&snapshot=1", "?after=-1&snapshot=1"):
            self.assertEqual(self.client.get(url + suffix, headers=MODE).status_code, 400)
        for headers in ({}, {"X-Analysis-Mode": "standard"}):
            self.assertEqual(self.client.get(url + "?snapshot=1", headers=headers).status_code, 403)
        self.access()
        response = self.client.get(url + "?snapshot=1", headers=MODE)
        self.assertEqual(response.status_code, 403, response.text)
        self.assertNotIn("artifacts", response.text)
        self.assertNotIn("events", response.text)

    def test_commit_between_task_and_events_appears_together_on_the_next_poll(self):
        task, url = self.completed()
        store = self.server.store
        tid = task["id"]
        before = store.events(tid)
        with store.db() as con:
            con.execute("PRAGMA journal_mode=WAL")
        read = store.read_events
        called = []

        def commit_after_task(con, key, after):
            self.assertTrue(con.in_transaction)
            with sqlite3.connect(store.db_path) as writer:
                writer.execute("UPDATE tasks SET body=json_set(body,'$.metadata.test_marker',1) WHERE id=?", (key,))
                writer.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)",
                               (key, json.dumps({"kind": "snapshot_probe"})))
            writer.close()
            called.append(key)
            return read(con, key, after)

        with patch.object(store, "read_events", side_effect=commit_after_task):
            page = self.client.get(url + "?snapshot=1", headers=MODE).raise_for_status().json()
        self.assertEqual(called, [tid])
        self.assertNotIn("test_marker", page["task"]["metadata"])
        self.assertEqual(page["events"], before)
        cursor = before[-1]["seq"]
        complete = self.client.get(f"{url}?after={cursor}&snapshot=1", headers=MODE).raise_for_status().json()
        self.assertEqual(complete["task"]["metadata"]["test_marker"], 1)
        self.assertEqual([event["kind"] for event in complete["events"]], ["snapshot_probe"])
