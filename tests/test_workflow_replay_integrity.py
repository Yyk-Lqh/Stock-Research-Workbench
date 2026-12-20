"""Saved revision integrity and privacy of the professional run timeline."""
import asyncio
import json
import threading
import unittest
import uuid
from unittest.mock import patch

import test_workflow_extended_nodes as extended
import test_workflow_llm as llm
import test_workflow_mapping as mapping
import test_workflow_nodes as variables
import test_workflow_revision_runs as history
from stock_predict_mailer.agent_service.analysis import identity
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_chat, workflow_list, workflow_values
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import calculation_body, chain, field
from test_workflow_nodes import classification, edge, node


def ratio_node(strategy):
    return node("compute", "code", program="def main(item):\n    return {'result': 12 / item}",
                bindings=[{"name": "item", "source": "start.item"}], fields=[field("result", "number")],
                retry={"count": 1, "delay_ms": 0}, on_error=strategy)


def iteration():
    body = chain(node("start", "input", fields=[field("item", "number"), field("index", "number")]),
                 ratio_node({"mode": "default", "output": {"result": 0}}),
                 node("output", "output", format="json", source="compute.result"))
    return chain(node("start", "input", fields=[field("items", "list")]),
                 node("each", "iteration", source="start.items", body=body, limit=8, parallel=2, on_error="null"),
                 node("output", "output", source="each.value", format="json"))


class WorkflowIntegrityTests(unittest.TestCase):
    setUp = variables.VariableWorkflowTests.setUp
    tearDown = variables.VariableWorkflowTests.tearDown
    access = variables.VariableWorkflowTests.access
    save = variables.VariableWorkflowTests.save
    submit = variables.VariableWorkflowTests.submit
    terminal = variables.VariableWorkflowTests.terminal
    run_flow = variables.VariableWorkflowTests.run_flow
    result = variables.VariableWorkflowTests.result
    events = variables.VariableWorkflowTests.events
    prepare = history.RevisionRunTests.prepare
    read = history.RevisionRunTests.read
    waiting = extended.ExtendedWorkflowTests.waiting
    restart_console = extended.ExtendedWorkflowTests.restart_console

    def replay(self, flow, task):
        self.url = f"{BASE}/{flow['id']}/revisions/{flow['revision']}/runs"
        return self.read("/" + task["id"])

    def test_debug_target_not_reached_is_explicit_and_has_no_stale_output(self):
        self.access()
        for message, skipped in (("财报", True), ("行情", False)):
            request = {"message": message, "parameters": {}, "workflow": {
                "mode": "custom", "graph": classification(), "key": uuid.uuid4().hex, "debug": "quote"}}
            response = self.client.post("/api/tasks", headers=MODE, json=request)
            self.assertEqual(response.status_code, 202, response.text)
            task = self.terminal(response.json()["id"])
            debug = task["artifacts"][0]["parts"][0]["data"]
            self.assertTrue(debug["workflow_debug"])
            self.assertEqual(debug.get("skipped", False), skipped)
            if skipped:
                self.assertEqual(debug["reason"], "上游出口未命中")
                self.assertEqual(debug["summary"], {})
            else:
                self.assertIn("quote.value", debug["summary"])

    def test_replay_counts_parallel_subgraph_retries_and_recoveries_without_outputs(self):
        self.access()
        flow = self.save("并行子流程", iteration())
        task = self.run_flow(flow, "PRIVATE_INPUT", items=[3, 0, "PRIVATE_BAD"])
        self.assertEqual(self.result(task), [4, 0, None])
        saved = self.replay(flow, task)
        trace = {row["id"]: row for row in saved["trace"]}
        self.assertEqual(trace["each"]["retries"], 1)
        self.assertEqual(trace["each"]["subgraph"],
                         {"rounds": 3, "completed": 2, "failed": 1, "canceled": 0, "defaults": 1, "stop": None})
        self.assertNotIn("output", trace["each"]["subgraph"])
        # A repeated event or malformed counter must not inflate this run's recovery record.
        with self.server.store.db() as con:
            for i in (1, -1, 8, True, ["PRIVATE"]):
                event = {"kind": "workflow_subgraph_round", "step": "each", "mode": "iteration", "index": i,
                         "nodes": [{"node": "compute", "exit": "default"}], "status": "completed"}
                con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)", (task["id"], json.dumps(event)))
        self.assertEqual(self.replay(flow, task), saved)

    def test_cancel_parallel_batch_drains_started_children_and_skips_later_items(self):
        self.access()
        flow = self.save("并行取消", iteration())
        both_started = threading.Event()
        started, drained = [], []

        async def hold(config, values, budget, progress, key):
            index = values["start.index"]
            started.append(index)
            if len(started) == 2:
                both_started.set()
            try:
                await asyncio.sleep(15)
            finally:
                drained.append(index)

        with patch.object(workflow_values, "execute_code", new=hold):
            tid = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "",
                                     "parameters": {"items": [1, 2, 3, 4]}})
            try:
                self.assertTrue(both_started.wait(8))
            finally:
                self.client.post(f"/api/tasks/{tid}/cancel", headers=MODE, json={}).raise_for_status()
            task = self.terminal(tid)
        self.assertEqual(task["status"]["state"], "canceled")
        self.assertEqual(sorted(started), [0, 1])
        self.assertEqual(sorted(drained), [0, 1])
        saved = self.replay(flow, task)
        self.assertEqual(saved["nodes"]["each"]["state"], "canceled")
        trace = {row["id"]: row for row in saved["trace"]}
        self.assertEqual(trace["each"]["subgraph"],
                         {"rounds": 2, "completed": 0, "failed": 0, "canceled": 2, "defaults": 0, "stop": None})
        self.assertIsNone(trace["output"]["order"])

    def test_empty_iteration_is_distinct_from_missing_round_records(self):
        self.access()
        flow = self.save("空迭代", iteration())
        task = self.run_flow(flow, "PRIVATE_INPUT", items=[])
        self.assertEqual(self.result(task), [])
        saved = self.replay(flow, task)
        each = next(row for row in saved["trace"] if row["id"] == "each")
        self.assertEqual(each["subgraph"],
                         {"rounds": 0, "completed": 0, "failed": 0, "canceled": 0, "defaults": 0, "stop": None})
        with self.server.store.db() as con:
            con.execute("UPDATE task_events SET body=json_remove(body,'$.summary') WHERE task_id=?", (task["id"],))
        old = self.replay(flow, task)
        self.assertNotIn("subgraph", next(row for row in old["trace"] if row["id"] == "each"))

    def test_recovered_tool_empty_output_selects_only_its_explicit_edge(self):
        mapping.ToolMappingTests.prepare(self)
        self.cfg["recovery"] = {"empty": True, "path": "facts", "retries": 1, "interval_ms": 0}
        self.graph["nodes"].append(node("empty", "output", source="fetch.empty", format="json"))
        self.graph["edges"].append(edge("fetch", "empty", "empty"))
        flow = self.save("工具空结果", self.graph)
        with patch.object(self.server.engine.mcp, "call", side_effect=[
                ServiceError("MCP_UNAVAILABLE", "PRIVATE_FAILURE"), {"facts": []}]) as call:
            task = self.run_flow(flow, "PRIVATE_INPUT", ticker="TEST.SZ")
        self.assertEqual(call.call_count, 2)
        self.assertEqual(self.result(task)["code"], "TOOL_EMPTY")
        saved = self.replay(flow, task)
        self.assertEqual(saved["nodes"]["fetch"]["selected"], [2])
        self.assertEqual(saved["nodes"]["out"], {"state": "skipped"})
        trace = next(row for row in saved["trace"] if row["id"] == "fetch")
        self.assertEqual((trace["exit"], trace["retries"], trace["calls"]), ("empty", 1, 2))

    def test_human_resume_after_restart_replays_only_recorded_action(self):
        owner = self.access()
        graph = chain(node("start", "input", fields=[]),
                      node("review", "human", prompt="PRIVATE_PROMPT", fields=[], channel="webapp", wait_seconds=60,
                           actions=[{"id": "accept", "label": "通过", "style": "primary"},
                                    {"id": "decline", "label": "退回", "style": "outline"}]),
                      node("accepted", "output", template="已通过", format="text"))
        graph["edges"][1]["output"] = "accept"
        graph["nodes"].append(node("declined", "output", template="已退回", format="text"))
        graph["edges"].append(edge("review", "declined", "decline"))
        flow = self.save("跨重启分支", graph)
        tid = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": {}})
        pending = self.waiting(tid)
        waiting = self.replay(flow, {"id": tid})["nodes"]["review"]
        self.assertEqual(waiting, {"state": "needs_input"})
        self.restart_console(owner)
        self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
            "node": "review", "request_id": pending["request_id"], "action": "decline", "values": {}}).raise_for_status()
        task = self.terminal(tid)
        self.assertEqual(self.result(task), "已退回")
        saved = self.replay(flow, task)
        self.assertEqual(saved["nodes"]["review"], {"state": "completed", "selected": [2]})
        self.assertEqual(saved["nodes"]["accepted"], {"state": "skipped"})

    def test_model_error_branch_and_default_exit_are_distinct(self):
        self.access()
        for route in ("branch", "default"):
            with self.subTest(route=route):
                rule = {"mode": route, **({"value": "PRIVATE_DEFAULT"} if route == "default" else {})}
                graph = chain(node("start", "input", fields=[]),
                              node("model", "llm", template="测试", format="text", on_error=rule),
                              node("ok", "output", source="model.text", format="text"))
                if route == "branch":
                    graph["nodes"].append(node("fallback", "output", source="model.error", format="json"))
                    graph["edges"].append(edge("model", "fallback", "error"))
                flow = self.save("模型异常", graph)
                with patch.object(self.server.engine.models, "workflow_generate",
                                  side_effect=ServiceError("CALL_TIMEOUT", "PRIVATE_FAILURE")):
                    task = self.run_flow(flow, "PRIVATE_PROMPT")
                self.assertEqual(task["status"]["state"], "completed", task["metadata"])
                saved = self.replay(flow, task)
                model = next(row for row in saved["trace"] if row["id"] == "model")
                if route == "branch":
                    self.assertEqual(saved["nodes"]["model"]["selected"], [2])
                    self.assertEqual(model["exit"], "error")
                else:
                    self.assertEqual(self.result(task), "PRIVATE_DEFAULT")
                    self.assertEqual(model["exit"], "default")
                    self.assertNotIn("selected", saved["nodes"]["model"])

    def test_replay_records_zero_round_loop_and_actual_stop_condition(self):
        self.access()
        graph = chain(node("start", "input", fields=[field("initial", "number")]),
                      node("loop", "loop", source="start.initial", limit=3, until="state >= 4",
                           body=calculation_body("state", "round", "value + 2")),
                      node("output", "output", source="loop.value", format="json"))
        flow = self.save("有界循环", graph)
        for initial, rounds, stop in ((5, 0, "condition"), (0, 2, "condition"), (-9, 3, "limit")):
            with self.subTest(initial=initial):
                task = self.run_flow(flow, "", initial=initial)
                self.assertEqual(self.result(task), initial + 2 * rounds)
                trace = {row["id"]: row for row in self.replay(flow, task)["trace"]}
                summary = trace["loop"]["subgraph"]
                self.assertEqual((summary["rounds"], summary["completed"], summary["stop"]), (rounds, rounds, stop))

    def test_error_edge_and_retries_come_from_recorded_branch_and_attempts(self):
        self.access()
        graph = chain(node("start", "input", fields=[field("item", "number")]), ratio_node({"mode": "branch"}),
                      node("output", "output", source="compute.result", format="json"))
        graph["nodes"].append(node("fallback", "output", source="compute.error", format="json"))
        graph["edges"].append(edge("compute", "fallback", "error"))
        flow = self.save("异常路径", graph)
        for item, selected, exit_name, retries in ((0, 2, "error", 1), (6, 1, "value", 0)):
            with self.subTest(item=item):
                task = self.run_flow(flow, "", item=item)
                self.assertEqual(task["status"]["state"], "completed", task["metadata"])
                saved = self.replay(flow, task)
                self.assertEqual(saved["nodes"]["compute"]["selected"], [selected])
                trace = {row["id"]: row for row in saved["trace"]}
                self.assertEqual((trace["compute"]["exit"], trace["compute"]["retries"]), (exit_name, retries))

    def test_exact_version_requires_matching_frozen_graph_and_ignores_invalid_neighbor(self):
        self.prepare()
        with self.store.db() as con:
            con.execute("UPDATE tasks SET body=json_set(body,'$.metadata.workflow.version',?) WHERE id=?", ("0" * 64, self.tid))
        self.assertEqual(self.read()["items"], [])
        self.read("/" + self.tid, 404)
        with self.store.db() as con:
            con.execute("""UPDATE tasks SET body=json_set(body,'$.metadata.workflow.version',?,
                        '$.metadata.workflow.graph.nodes[0].id','wrong') WHERE id=?""", (self.flow["graph_version"], self.tid))
        self.read("/" + self.tid, 404)
        with self.store.db() as con:
            con.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(self.task), self.tid))
            con.execute("INSERT INTO tasks VALUES (?,?)", ("0" * 32, "{"))
            con.execute("INSERT INTO memory_tasks SELECT ?,owner,conversation FROM memory_tasks WHERE task=?",
                        ("0" * 32, self.tid))
        self.assertEqual([item["id"] for item in self.read()["items"]], [self.tid])
        history_page = self.client.get(self.base + "/runs", headers=MODE)
        self.assertEqual(history_page.status_code, 200, history_page.text[:180])
        self.assertEqual([item["id"] for item in history_page.json()["items"]], [self.tid])
        with self.store.db() as con:
            con.execute("INSERT INTO task_events(task_id,body) VALUES (?,?)", (self.tid, "{"))
        page = self.client.get(self.base + "/runs?node=filing&kind=template", headers=MODE)
        self.assertEqual(page.status_code, 200, page.text[:180])
        self.assertEqual(page.json()["items"], [])

    def test_matching_import_id_cannot_claim_a_task_after_its_owner_binding_is_lost(self):
        self.access()
        flow = self.save("原作者", classification(), import_key="shared-source")
        task = self.run_flow(flow, "行情 PRIVATE_FIRST")
        self.access()
        second = self.save("另一作者", classification(), import_key="shared-source")
        self.assertEqual(flow["id"], second["id"])
        path = f"{BASE}/{second['id']}/runs"
        self.assertEqual(self.client.get(path, headers=MODE).raise_for_status().json()["items"], [])
        with self.server.store.db() as con:
            con.execute("DELETE FROM memory_tasks WHERE task=?", (task["id"],))
        for suffix, status in (("", 200), ("?node=quote&kind=template", 200), ("/" + task["id"], 404)):
            with self.subTest(path=suffix):
                response = self.client.get(path + suffix, headers=MODE)
                self.assertEqual(response.status_code, status)
                self.assertNotIn("PRIVATE_FIRST", response.text)
                if status == 200:
                    self.assertEqual(response.json()["items"], [])

    def test_matching_revision_cannot_claim_a_task_after_reassignment(self):
        self.access()
        published = workflow_chat.utcnow()
        with patch.object(workflow_chat, "utcnow", return_value=published):
            flow = self.save("同源", classification(), import_key="shared-source")
        task = self.run_flow(flow, "行情 PRIVATE_FIRST")
        other = self.server.engine.memory.owner(self.access())
        with patch.object(workflow_chat, "utcnow", return_value=published):
            second = self.save("同源", classification(), import_key="shared-source")
        self.assertEqual(flow["revision"], second["revision"])
        with self.server.store.db() as con:
            con.execute("UPDATE memory_tasks SET owner=? WHERE task=?", (other, task["id"]))
        for scope in ("", f"/revisions/{flow['revision']}"):
            path = f"{BASE}/{second['id']}{scope}/runs"
            page = self.client.get(path, headers=MODE).raise_for_status()
            self.assertEqual(page.json()["items"], [])
            self.assertEqual(self.client.get(path + "/" + task["id"], headers=MODE).status_code, 404)

    def update_title(self):
        return self.client.put(self.base, headers=MODE, json={
            "name": "新版", "base_revision": self.flow["revision"], "graph": classification()
        }).raise_for_status().json()

    def test_broken_latest_is_a_read_only_placeholder_and_restore_uses_only_good_source(self):
        self.prepare()
        latest = self.update_title()["revision"]
        with self.store.db() as con:
            con.execute("UPDATE workflow_definitions SET body=? WHERE revision=?", ("{PRIVATE_BROKEN", latest))
        catalog = self.client.get(BASE, headers=MODE)
        self.assertEqual(catalog.status_code, 200, catalog.text[:180])
        self.assertNotIn("PRIVATE_BROKEN", catalog.text)
        placeholder = next(item for item in catalog.json()["items"] if item["id"] == self.flow["id"])
        self.assertTrue(placeholder["invalid"])
        self.assertFalse(placeholder["runnable"])
        self.assertFalse(placeholder["chat_start"])
        self.assertEqual(placeholder["graph"], {"version": 2, "nodes": [], "edges": []})
        self.assertEqual(placeholder["revision"], latest)
        self.assertEqual(self.client.get(self.base, headers=MODE).status_code, 400)
        for graph in (placeholder["graph"], classification()):
            response = self.client.put(self.base, headers=MODE, json={
                "name": "不可写入", "base_revision": latest, "graph": graph})
            self.assertEqual(response.json()["error"]["code"], "WORKFLOW_REVISION_INVALID")
        old = self.flow["revision"]
        restored = self.client.post(self.base + "/revisions/" + old + "/restore", headers=MODE,
                                    json={"base_revision": latest})
        self.assertEqual(restored.status_code, 201, restored.text[:180])
        self.assertEqual(restored.json()["graph"], self.flow["graph"])
        self.assertEqual(restored.json()["restored_from"], old)
        page = self.client.get(self.base + "/revisions", headers=MODE).raise_for_status().json()["items"]
        self.assertEqual([item["revision"] for item in page], [restored.json()["revision"], latest, old])
        self.assertTrue(page[1]["invalid"])
        self.assertEqual(self.read("/" + self.tid)["run"]["id"], self.tid)

    def test_changed_revision_body_cannot_be_replayed_compared_or_restored(self):
        self.prepare()
        current = self.update_title()
        old = self.flow["revision"]
        with self.store.db() as con:
            con.execute("UPDATE workflow_definitions SET body=json_set(body, '$.name', 'PRIVATE_BROKEN') WHERE revision=?", (old,))
        page = self.client.get(self.base + "/revisions", headers=MODE).raise_for_status()
        self.assertNotIn("PRIVATE_BROKEN", page.text)
        valid, invalid = page.json()["items"]
        self.assertNotIn("invalid", valid)
        self.assertEqual(invalid["revision"], old)
        self.assertTrue(invalid["invalid"])
        self.assertIsNone(invalid["updated_at"])
        steps = (("GET", self.url + "/" + self.tid, None),
                 ("POST", self.base + "/runs", {"revision": old, "key": uuid.uuid4().hex, "message": "", "parameters": {}}),
                 ("GET", self.base + "/revisions/compare-tools?from=" + old + "&to=" + current["revision"], None),
                 ("POST", self.base + "/revisions/" + old + "/restore", {"base_revision": current["revision"]}))
        for method, path, body in steps:
            with self.subTest(path=path):
                response = self.client.request(method, path, headers=MODE, json=body)
                self.assertEqual(response.status_code, 400, response.text[:180])
                self.assertEqual(response.json()["error"]["code"], "WORKFLOW_REVISION_INVALID")
                self.assertNotIn("PRIVATE_BROKEN", response.text)
        with self.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM workflow_definitions").fetchone()[0], 2)

    def test_restore_checks_the_base_again_in_the_write_transaction(self):
        self.prepare()
        current = self.update_title()
        competing = {key: val for key, val in current.items() if key != "revision"}
        competing["name"] = "另一进程完成了保存"
        competing["revision"] = identity(competing)
        freeze = workflow_chat.freeze

        def save_concurrently(*args, **kwargs):
            result = freeze(*args, **kwargs)
            with self.store.db() as con:
                con.execute("""INSERT INTO workflow_definitions SELECT owner, id, ?, graph_version, ?
                               FROM workflow_definitions WHERE revision=?""",
                            (competing["revision"], json.dumps(competing), current["revision"]))
            return result

        with patch.object(workflow_chat, "freeze", side_effect=save_concurrently):
            response = self.client.post(self.base + "/revisions/" + self.flow["revision"] + "/restore",
                                        headers=MODE, json={"base_revision": current["revision"]})
        self.assertEqual(response.json().get("error", {}).get("code"), "WORKFLOW_CONFLICT")
        newest = self.client.get(self.base + "/revisions", headers=MODE).json()["items"]
        self.assertEqual([row["revision"] for row in newest],
                         [competing["revision"], current["revision"], self.flow["revision"]])

    def test_retired_file_is_rejected_on_admission_extraction_and_property_lookup(self):
        token = self.access()
        owner = self.server.engine.memory.owner(token)
        kb = self.server.engine.knowledge
        doc = kb.upload(owner, "withdrawn.txt", b"PRIVATE_RETIRED", {
            "document_date": "2026-10-01", "available_date": "2026-10-01"})
        self.assertEqual(kb.process_one()["status"], "ready")
        did = doc["id"]
        values = chain(node("start", "input", fields=[field("attachment", "file")]),
                       node("document", "document", source="start.attachment"),
                       node("reply", "output", source="document.value", format="text"))
        flow = self.save("文档输入", values)
        self.assertIn("PRIVATE_RETIRED", self.result(self.run_flow(flow, "", attachment=did)))
        kb.retire(owner, did)
        self.assertEqual(kb.document(owner, did)["step"], "retired")
        with self.subTest(path="admission"):
            response = self.client.post(f"{BASE}/{flow['id']}/runs", headers=MODE, json={
                "revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": {"attachment": did}})
            self.assertEqual(response.status_code, 403)
        with self.subTest(path="runtime"):
            values["nodes"][0]["data"]["config"]["fields"][0]["type"] = "text"
            text_flow = self.save("动态引用", values)
            failed = self.run_flow(text_flow, "", attachment=did)
            self.assertEqual(failed["status"]["state"], "failed")
            self.assertEqual(failed["metadata"]["error"]["code"], "FORBIDDEN")
            self.assertNotIn("PRIVATE_RETIRED", json.dumps(self.events(failed)))
        with self.subTest(path="properties"), patch.object(kb, "original", wraps=kb.original) as original:
            with self.assertRaises(ServiceError) as unavailable:
                workflow_list.file_properties(kb, owner, did, {"name", "size"}, "files")
            self.assertEqual(unavailable.exception.code, "FORBIDDEN")
            original.assert_not_called()


class ModelReplayTests(unittest.TestCase):
    setUp = llm.LLMWorkflowTests.setUp
    model = llm.LLMWorkflowTests.model
    access = variables.VariableWorkflowTests.access
    save = variables.VariableWorkflowTests.save
    submit = variables.VariableWorkflowTests.submit
    terminal = variables.VariableWorkflowTests.terminal
    run_flow = variables.VariableWorkflowTests.run_flow
    result = variables.VariableWorkflowTests.result
    read = history.RevisionRunTests.read
    replay = WorkflowIntegrityTests.replay

    def test_retry_and_model_error_port_collision_match_the_executed_graph(self):
        cfg = {"template": "{{start.message}}", "model": self.model("local-retry")["id"], "format": "json",
               "fields": [field("error", "text")], "on_error": {"mode": "branch"},
               "retry": {"count": 1, "interval_ms": 0, "backoff": 1}}
        graph = chain(node("start", "input", fields=[]), node("model", "llm", **cfg),
                      node("ok", "output", source="model.error", format="text"))
        graph["edges"][1]["output"] = "error"
        graph["nodes"].append(node("failed", "output", source="model._llm_error", format="json"))
        graph["edges"].append(edge("model", "failed", "_llm_error"))
        flow = self.save("模型字段重名", graph)
        self.provider.actions[:] = [429, '{"error":"PRIVATE_OK"}', 500, 500]
        for exit_name, selected in (("value", 1), ("error", 2)):
            with self.subTest(exit=exit_name):
                task = self.run_flow(flow, "PRIVATE_INPUT")
                outcome = self.result(task)
                if exit_name == "value":
                    self.assertEqual(outcome, "PRIVATE_OK")
                else:
                    self.assertIn("code", outcome)
                saved = self.replay(flow, task)
                self.assertEqual(saved["nodes"]["model"]["selected"], [selected])
                model = next(row for row in saved["trace"] if row["id"] == "model")
                self.assertEqual((model["exit"], model["retries"], model["models"]), (exit_name, 1, 2))
        self.assertEqual(len(self.provider.requests), 4)
