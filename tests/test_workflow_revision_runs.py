"""Only explicit, owner-bound execution evidence belongs on a saved revision."""
import json
import unittest
from unittest.mock import patch

import test_workflow_nodes
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import classification


class RevisionRunTests(unittest.TestCase):
    setUp = test_workflow_nodes.VariableWorkflowTests.setUp
    tearDown = test_workflow_nodes.VariableWorkflowTests.tearDown
    access = test_workflow_nodes.VariableWorkflowTests.access
    save = test_workflow_nodes.VariableWorkflowTests.save
    submit = test_workflow_nodes.VariableWorkflowTests.submit
    terminal = test_workflow_nodes.VariableWorkflowTests.terminal
    run_flow = test_workflow_nodes.VariableWorkflowTests.run_flow

    def prepare(self):
        self.owner = self.access()
        self.flow = self.save("历史分支", classification())
        self.base = BASE + "/" + self.flow["id"]
        self.url = self.base + "/revisions/" + self.flow["revision"] + "/runs"
        self.task = self.run_flow(self.flow, "行情 PRIVATE_INPUT")
        self.assertEqual(self.task["status"]["state"], "completed")
        self.tid = self.task["id"]
        self.store = self.server.store

    def read(self, path="", code=200):
        with patch.object(self.server.engine, "submit", side_effect=AssertionError), patch.object(
            self.server.engine.mcp, "call", side_effect=AssertionError
        ):
            response = self.client.get(self.url + path, headers=MODE)
        self.assertEqual(response.status_code, code, response.text[:300])
        self.assertNotIn("PRIVATE", response.text)
        return response.json()

    def test_real_branch_skip_and_read_only_projection(self):
        self.prepare()

        def snapshot():
            with self.store.db() as con:
                return [con.execute("SELECT * FROM " + name).fetchall()
                        for name in ("workflow_definitions", "tasks", "task_events", "state")]

        before = snapshot()
        page = self.read()
        run, = page["items"]
        self.assertEqual(set(run), {"id", "state", "timestamp"})
        self.assertEqual((run["id"], run["state"]), (self.tid, "completed"))
        result = self.read("/" + self.tid)
        self.assertEqual(result["revision"], self.flow["revision"])
        self.assertEqual(result["run"], run)
        nodes = result["nodes"]
        self.assertEqual(nodes["quote"], {"state": "completed"})
        self.assertEqual(nodes["filing"], {"state": "skipped"})
        self.assertEqual(nodes["route"]["selected"], [1])
        self.assertEqual(nodes["reply"], {"state": "completed"})
        steps = {row["id"]: row for row in result["trace"]}
        self.assertEqual(steps["quote"]["parents"], ["route"])
        self.assertEqual(steps["report"]["parents"], ["quote"])
        self.assertIsNone(steps["filing"]["order"])
        self.assertIsNone(steps["quote"]["tokens"])
        self.assertIsInstance(steps["quote"]["duration_ms"], int)
        self.assertEqual(before, snapshot())
        # Historical rows lack active_parents. Never guess which edge fired at a join.
        with self.store.db() as con:
            con.execute("UPDATE task_events SET body=json_remove(body,'$.active_parents') WHERE task_id=?", (self.tid,))
        self.assertTrue(all(row["parents"] is None for row in self.read("/" + self.tid)["trace"]))

    def test_trace_counts_only_recorded_usage_and_projects_types_not_content(self):
        self.prepare()
        with self.store.db() as con:
            def emit(kind, key="quote", **fields):
                con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)",
                            (self.tid, json.dumps(dict(kind=kind, step=key, **fields))))

            emit("model", prompt="PRIVATE")
            emit("model_attempt", usage={"total_tokens": 9}, response="PRIVATE")
            emit("model_attempt", usage={"total_tokens": 7})
            emit("model", "reply")
            emit("model_attempt", "reply", usage={"total_tokens": True})
            emit("node_result", summary={"PRIVATE": "PRIVATE", "secret": [1]}, status="completed", code="a PRIVATE")
            emit("step", "report", status="running", active_parents=["quote", "PRIVATE"])
            emit("step", "report", status="completed")
        rows = {row["id"]: row for row in self.read("/" + self.tid)["trace"]}
        self.assertEqual((rows["quote"]["tokens"], rows["quote"]["models"]), (16, 2))
        self.assertEqual(rows["quote"]["shape"], {"string": 1, "array": 1})
        self.assertIsNone(rows["reply"]["tokens"])
        self.assertIsNone(rows["report"]["parents"])

    def test_owner_mode_version_and_deleted_flow(self):
        self.prepare()
        later = self.client.put(self.base, headers=MODE, json={
            "name": "仅改标题", "base_revision": self.flow["revision"], "graph": classification()
        }).raise_for_status().json()
        self.assertEqual(later["graph_version"], self.flow["graph_version"])
        old = self.url
        self.url = self.base + "/revisions/" + later["revision"] + "/runs"
        self.assertEqual(self.read()["items"], [])
        self.read("/" + self.tid, 404)
        self.url = old
        self.assertNotEqual(self.client.get(old, headers={"X-Analysis-Mode": "standard"}).status_code, 200)
        self.access()
        self.read("", 404)
        self.read("/" + self.tid, 404)
        self.client.headers["X-Memory-Key"] = self.owner
        self.client.request("DELETE", self.base, headers=MODE, json={"base_revision": later["revision"]}).raise_for_status()
        self.read("/" + self.tid, 404)

    def test_pagination_no_heuristic_matches_or_unbound_tasks(self):
        self.prepare()
        with self.store.db() as con:
            for index in range(25):
                tid = f"{index:032x}"
                task = {**self.task, "id": tid, "contextId": tid}
                con.execute("INSERT INTO tasks VALUES (?,?)", (tid, json.dumps(task)))
                if index != 24:
                    con.execute("INSERT INTO memory_tasks SELECT ?,owner,conversation FROM memory_tasks WHERE task=?",
                                (tid, self.tid))
            for index, path, value in [(23, "metadata.mode", "standard"), (22, "metadata.workflow.debug", "route"),
                                       (21, "metadata.workflow.flow.revision", None), (20, "contextId", self.tid)]:
                con.execute("UPDATE tasks SET body=json_set(body,?,?) WHERE id=?", ("$." + path, value, f"{index:032x}"))
        page = self.read()
        self.assertEqual([item["id"] for item in page["items"]], [f"{i:032x}" for i in reversed(range(20))])
        second = self.read("?before=" + str(page["next_before"]))
        self.assertEqual([item["id"] for item in second["items"]], [self.tid])
        self.assertIsNone(second["next_before"])
        self.assertEqual(self.read("/" + "0"*32)["nodes"], {})
        for i in range(20, 25):
            self.read("/" + f"{i:032x}", 404)
        for bad in ("?before=0", "?before=2&before=3", "?include=all", "/" + self.tid + "?before=3"):
            self.read(bad, 400)

    def test_call_requires_matching_task_and_terminal_event(self):
        self.prepare()
        other = self.run_flow(self.flow, "财报 PRIVATE_INPUT")
        with self.store.db() as con:
            def log(task, step, state):
                event = {"kind": "tool", "tool": "demo:quote", "step": step, "transport": "mcp",
                         "status": state, "arguments": {"private": "PRIVATE_BODY"}}
                return con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)",
                                   (task, json.dumps(event))).lastrowid

            foreign = log(other["id"], "quote", "completed")
            running = log(self.tid, "quote", "running")
            unknown = log(self.tid, "absent", "failed")
        for event in (foreign, running, unknown):
            self.read(f"/{self.tid}?call={event}", 404)
        self.read(f"?call={foreign}", 400)

    def test_trace_only_proves_resolved_inputs_and_never_returns_values(self):
        from stock_predict_mailer.control.workflow_revision_runs import summarize

        graph = classification()
        graph["nodes"][4]["data"]["type"] = "tool"
        trace = [{"source": "quote.value", "state": "resolved", "path": "PRIVATE"},
                 {"source": "filing.value", "state": "fallback_null"},
                 {"source": "PRIVATE.value", "state": "resolved"},
                 {"mapping": "template", "state": "resolved"}]
        events = [{"kind": "step", "step": "report", "status": "running"},
                  {"kind": "node_result", "step": "report", "status": "failed", "tool_trace": trace},
                  {"kind": "step", "step": "reply", "status": "running"},
                  {"kind": "step", "step": "unknown", "status": "completed"},
                  {"kind": "node_result", "step": "quote", "status": "degraded", "tool_trace": trace}]
        result = summarize(graph, events, "failed")
        self.assertEqual(result["report"], {"state": "failed", "inputs": [
            {"source": "quote", "state": "resolved"}, {"source": "filing", "state": "fallback_null"}]})
        self.assertEqual(result["quote"], {"state": "degraded"})
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("unknown", result)
        self.assertNotIn("reply", result)
