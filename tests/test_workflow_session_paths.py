"""Session writes, temporary aliases and safe previews through the real task APIs."""
import unittest
import uuid

import test_workflow_session as sessions
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow
from test_workflow_chat import MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import edge, node

PRIVATE = "PRIVATE-TURN-SAMPLE"
PUBLIC = "可公开的备注"


def assignment(name, source, kind="text", *, scope="run", operation="overwrite"):
    row = {"name": name, "value_type": kind, "scope": scope, "operation": operation}
    return {**row, "source": source} if source is not None else row


def alias_graph(*, pause=False):
    middle = [node("review", "human", prompt="继续本轮", wait_seconds=60, fields=[])] if pause else []
    return chain(
        node("start", "input", fields=[], session_variables=[{"name": "memo", "type": "text", "default": PRIVATE}]),
        node("copy", "assign", assignments=[assignment("local", "start.memo"), assignment("visible", "start.message")]),
        node("render", "template", template="别名 {{copy.local}}"),
        *middle,
        node("merge", "aggregate", mode="groups", groups=[
            {"name": "content", "type": "text", "sources": ["render.output"]},
            {"name": "public", "type": "text", "sources": ["copy.visible"]}]),
        node("out", "output", format="json", fields=[
            {**field("memo", "text"), "source": "merge.content"},
            {**field("note", "text"), "source": "merge.public"}]),
    )


def append_graph():
    graph = chain(
        node("start", "input", fields=[field("items", "list"), field("other", "list")],
             session_variables=[{"name": "queue", "type": "list", "default": []}]),
        node("write", "assign", assignments=[
            assignment("queue", None, "list", scope="conversation", operation="append"),
            assignment("copy", "start.other", "list")]),
        node("out", "output", format="json", source="write.queue"),
    )
    graph["edges"][0].update(output="items", input="source")
    return graph


def queue_graph():
    batch = [
        node("first", "assign", assignments=[assignment("history", "start.items", "list", scope="conversation", operation="append")]),
        node("check", "human", prompt="确认追加", fields=[], wait_seconds=60),
        node("second", "assign", assignments=[assignment("history", "start.extra", "list", scope="conversation", operation="append")]),
        node("guard", "code", source="start.divisor", expression="1 / value", value_type="number"),
        node("written", "output", source="second.history", format="json"),
    ]
    return {"version": 2, "nodes": [
        node("start", "input", fields=[{**field("items", "list"), "default": []}, {**field("extra", "list"), "default": []},
                                      {**field("divisor", "number"), "default": 1}],
             session_variables=[{"name": "history", "type": "list", "default": ["seed"]}]),
        node("route", "branch", source="start.message", fallback=True, cases=[
            {"id": action, "label": action, "operation": "equals", "match": action} for action in ("add", "reset")]),
        *batch,
        node("reset", "assign", scope="conversation", operation="reset", name="history", value_type="list"),
        node("cleared", "output", source="reset.history", format="json"),
        node("read", "output", source="start.history", format="json"),
    ], "edges": [edge("start", "route"), edge("route", "first", "add"), *chain(*batch)["edges"],
                 edge("route", "read", "default"), edge("route", "reset", "reset"), edge("reset", "cleared")]}


class AssignmentReferenceTests(unittest.TestCase):
    def test_each_missing_invalid_or_incompatible_source_points_to_that_row(self):
        for source in (None, ["invalid"], {}, "", "start.unknown", "start.message"):
            with self.subTest(source=source):
                graph = append_graph()
                graph["nodes"][1]["data"]["config"]["assignments"][1] = assignment("copy", source, "list")
                with self.assertRaises(ServiceError) as caught:
                    workflow.validate_graph(graph, None, None)
                issue = caught.exception.as_dict()["error"]["issues"][0]
                self.assertEqual((issue["node"], issue["field"]), ("write", "assignments.1.source"))


class SessionPathTests(unittest.TestCase):
    setUp = sessions.WorkflowSessionTests.setUp
    tearDown = sessions.WorkflowSessionTests.tearDown
    access = sessions.WorkflowSessionTests.access
    save = sessions.WorkflowSessionTests.save
    submit = sessions.WorkflowSessionTests.submit
    terminal = sessions.WorkflowSessionTests.terminal
    waiting = sessions.WorkflowSessionTests.waiting
    restart_console = sessions.WorkflowSessionTests.restart_console
    events = sessions.WorkflowSessionTests.events
    result = sessions.WorkflowSessionTests.result
    payload = staticmethod(sessions.WorkflowSessionTests.payload)
    turn = sessions.WorkflowSessionTests.turn

    def debug(self, graph, step, **parameters):
        response = self.client.post("/api/tasks", headers=MODE, json={
            "message": PUBLIC, "parameters": parameters,
            "workflow": {"mode": "custom", "graph": graph, "key": uuid.uuid4().hex, "debug": step},
        })
        self.assertEqual(response.status_code, 202, response.text)
        task = self.terminal(response.json()["id"])
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        return task["artifacts"][0]["parts"][0]["data"]["summary"]

    def summaries(self, task):
        return [e for e in self.events(task) if e.get("kind") == "node_result" or "input_summary" in e]

    def test_temporary_aliases_and_grouped_values_are_private_only_in_inspection(self):
        self.access()
        graph = alias_graph()
        flow = self.save("本轮别名和会话来源", graph)
        task = self.turn(flow, PUBLIC)
        self.assertEqual(self.result(task), {"memo": "别名 " + PRIVATE, "note": PUBLIC})
        events = self.summaries(task)
        self.assertNotIn(PRIVATE, str(events))
        merge = next(e["summary"] for e in events if e["kind"] == "node_result" and e["step"] == "merge")
        self.assertEqual(merge["public"], PUBLIC)
        debug = self.debug(graph, "merge")
        self.assertNotIn(PRIVATE, str(debug))
        self.assertEqual(debug["copy.visible"], PUBLIC)
        self.assertEqual(debug["merge.public"], PUBLIC)

    def test_resume_reconstructs_protected_aliases_before_the_next_preview(self):
        key = self.access()
        flow = self.save("恢复后保护中间值", alias_graph(pause=True))
        tid = self.submit(flow, self.payload(flow, PUBLIC))
        pending = self.waiting(tid)
        self.restart_console(key)
        response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
            "node": "review", "request_id": pending["request_id"], "values": {}})
        self.assertEqual(response.status_code, 202, response.text)
        task = self.terminal(tid)
        self.assertEqual(self.result(task)["memo"], "别名 " + PRIVATE)
        after = [event for event in self.summaries(task) if event["seq"] > pending["seq"]]
        self.assertNotIn(PRIVATE, str(after))

    def test_file_identifiers_stay_out_of_inspection_without_erasing_document_evidence(self):
        owner = self.server.engine.memory.owner(self.access())
        knowledge = self.server.engine.knowledge
        document = knowledge.upload(owner, "turn-evidence.txt", b"Approved fixture text.", None)
        self.assertEqual(knowledge.process_one()["status"], "ready")
        graph = chain(
            node("start", "input", fields=[field("files", "file_list")]),
            node("extract", "document", mode="list", source="start.files"),
            node("out", "output", format="json", source="extract.source"),
        )
        flow = self.save("文件证据摘要", graph)
        business_number = "f" * 32
        task = self.turn(flow, business_number, files=[document["id"]])
        self.assertEqual(self.result(task)[0]["id"], document["id"])
        evidence = str(self.summaries(task))
        self.assertNotIn(document["id"], evidence)
        self.assertIn("turn-evidence.txt", evidence)
        self.assertIn(business_number, evidence)
        debug = self.debug(graph, "extract", files=[document["id"]])
        self.assertNotIn(document["id"], str(debug))
        self.assertEqual(debug["extract.source"][0]["filename"], "turn-evidence.txt")

    def grant_tool(self):
        binding = self.f.mcp()["id"] + ":get_context"
        settings = self.server.store.settings()
        settings["agents"]["main"]["tools"] = [binding]
        self.server.store.save_settings(settings)
        return binding

    def test_legacy_text_file_reference_is_hidden_from_the_entry_onward(self):
        owner = self.server.engine.memory.owner(self.access())
        knowledge = self.server.engine.knowledge
        document = knowledge.upload(owner, "legacy.txt", b"Historical fixture.", None)
        self.assertEqual(knowledge.process_one()["status"], "ready")
        for wired in (False, True):
            with self.subTest(wired=wired):
                graph = chain(node("start", "input", fields=[field("record", "text")]),
                              node("extract", "document", source="start.message" if wired else "start.record"),
                              node("out", "output", format="json", source="extract.source"))
                if wired:
                    graph["edges"][0].update(input="source", output="record")
                task = self.turn(self.save("历史文档引用", graph), "c" * 32, record=document["id"])
                self.assertEqual(self.result(task)["id"], document["id"])
                summary = str(self.summaries(task))
                self.assertNotIn(document["id"], summary)
                self.assertIn("c" * 32, summary)

    def test_tool_echo_of_session_source_is_not_revealed_by_debug_or_trace(self):
        self.access()
        binding = self.grant_tool()
        graph = chain(
            node("start", "input", fields=[],
                 session_variables=[{"name": "lookup", "type": "object", "default": {"subject": PRIVATE}}]),
            node("read", "tool", binding=binding, source="start.lookup"),
            node("out", "output", format="json", source="read.value"),
        )
        task = self.turn(self.save("工具返回会话内容", graph), PUBLIC)
        self.assertEqual(self.result(task)["subject"], PRIVATE)
        self.assertNotIn(PRIVATE, str(self.summaries(task)))
        debug = self.debug(graph, "read")
        self.assertNotIn(PRIVATE, str(debug))
        self.assertEqual(debug["start.message"], PUBLIC)

    def test_first_append_accepts_a_wire_and_an_explicit_source_wins(self):
        self.access()
        graph = append_graph()
        flow = self.save("首行追加", graph)
        task = self.turn(flow, "", items=[1], other=[2])
        self.assertEqual(self.result(task), [1])
        rules = next(row["rules"] for row in self.events(task) if row["kind"] == "workflow_assign")
        self.assertEqual(rules, [
            {"name": "queue", "scope": "conversation", "type": "list", "operation": "append", "source": "start.items"},
            {"name": "copy", "scope": "run", "type": "list", "operation": "overwrite", "source": "start.other"},
        ])
        self.assertEqual(self.result(self.turn(flow, "", items=[3], other=[4])), [1, 3])
        graph["nodes"][1]["data"]["config"]["assignments"][0]["source"] = "start.other"
        explicit = self.save("首行明确引用", graph)
        task = self.turn(explicit, "", items=[1], other=[2])
        self.assertEqual(self.result(task), [2])
        rules = next(row["rules"] for row in self.events(task) if row["kind"] == "workflow_assign")
        self.assertEqual(rules[0]["source"], "start.other")

    def test_argument_preview_masks_only_real_file_fields_and_cannot_read_saved_session_values(self):
        self.access()
        binding = self.grant_tool()
        sid = binding.partition(":")[0]
        discovery = self.client.post(f"/api/mcp/{sid}/test", json={}).raise_for_status().json()
        self.client.post(f"/api/mcp/{sid}/tool-review", json={
            "tools": ["get_context"], "discovery_token": discovery["discovery_token"]}).raise_for_status()
        graph = chain(
            node("start", "input", fields=[field("file", "file"), field("files", "file_list")],
                 session_variables=[{"name": "memo", "type": "text", "default": PRIVATE}]),
            node("read", "tool", binding=binding, arguments={"subject": {"template": "{{start.message}} {{start.file}} {{start.files}}"}}),
        )
        a, b = uuid.uuid4().hex, uuid.uuid4().hex
        public_id = "d" * 32
        request = {"binding": binding, "node": "read", "graph": graph,
                   "request": {"message": public_id, "parameters": {"file": a, "files": [b]}}}
        url = "/api/workflows/tools/arguments"
        preview = self.client.post(url, headers=MODE, json=request).raise_for_status().json()
        self.assertEqual(preview["errors"], [])
        self.assertIn(public_id, preview["arguments"]["subject"])
        self.assertNotIn(a, str(preview))
        self.assertNotIn(b, str(preview))
        graph["nodes"][1]["data"]["config"]["arguments"] = {"subject": {"source": "start.memo"}}
        pending = self.client.post(url, headers=MODE, json=request).raise_for_status().json()
        self.assertEqual(pending["pending"], ["start.memo"])
        self.assertIsNone(pending["arguments"])
        self.assertNotIn(PRIVATE, str(pending))

    def test_inactive_private_branch_does_not_hide_public_exclusive_merge(self):
        self.access()
        graph = {"version": 2, "nodes": [
            node("start", "input", fields=[], session_variables=[{"name": "memo", "type": "text", "default": PRIVATE}]),
            node("route", "branch", source="start.message", fallback=True,
                 cases=[{"id": "read", "label": "读取会话", "operation": "equals", "match": "read"}]),
            node("secret", "assign", name="alias", source="start.memo", value_type="text"),
            node("public", "assign", name="alias", source="start.message", value_type="text"),
            node("merge", "aggregate", mode="exclusive", sources=["secret.alias", "public.alias"], empty="omit", value_type="text"),
            node("out", "output", source="merge.value", format="text"),
        ], "edges": [edge("start", "route"), edge("route", "secret", "read"), edge("route", "public", "default"),
                     edge("secret", "merge"), edge("public", "merge"), edge("merge", "out")]}
        flow = self.save("本轮的实际分支", graph)
        for message, expected in (("read", PRIVATE), (PUBLIC, PUBLIC)):
            task = self.turn(flow, message)
            self.assertEqual(self.result(task), expected)
            events = self.summaries(task)
            self.assertNotIn(PRIVATE, str(events))
            merge = next(e["summary"] for e in events if e["kind"] == "node_result" and e["step"] == "merge")
            self.assertEqual(merge["value"], "（会话变量）" if message == "read" else PUBLIC)

    def test_interrupted_session_cannot_commit_a_value_different_from_the_executed_assignment(self):
        key = self.access()
        flow = self.save("检查点一致性", sessions.session_graph(pause=True))
        tid = self.submit(flow, self.payload(flow, "write", amount=13))
        pending = self.waiting(tid)
        engine = self.server.engine
        item = engine.pauses.get(tid)
        with engine.lock, self.server.store.db() as con:
            state = engine.pauses._open(item.checkpoint)
            state["runner"]["session_variables"]["changes"]["current"]["value"] = 99
            con.execute("UPDATE workflow_pauses SET checkpoint=? WHERE task=?", (engine.pauses._seal(state), tid))
        self.restart_console(key)
        response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
            "node": "check", "request_id": pending["request_id"], "values": {}})
        self.assertEqual(response.status_code, 202, response.text)
        task = self.terminal(tid)
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_CHECKPOINT_INVALID")
        self.assertEqual(self.result(self.turn(flow)), 0)

    def test_consecutive_writes_commit_once_after_resume_or_discard_the_entire_turn(self):
        key = self.access()
        flow = self.save("分两次追加并确认", queue_graph())

        def add(*, restart=False, cancel=False, temporary=False, **parameters):
            payload = self.payload(flow, "add", **parameters)
            if temporary:
                payload["conversation"] = False
            tid = self.submit(flow, payload)
            pending = self.waiting(tid)
            if restart:
                self.restart_console(key)
            if cancel:
                self.client.post(f"/api/tasks/{tid}/cancel", headers=MODE, json={}).raise_for_status()
            else:
                self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json={
                    "node": "check", "request_id": pending["request_id"], "values": {}}).raise_for_status()
            return self.terminal(tid)

        committed = add(restart=True, items=[0], extra=[False])
        self.assertEqual(self.result(committed), ["seed", 0, False])
        changes = [e for e in self.events(committed) if e["kind"] == "workflow_session" and "name" in e]
        self.assertEqual([(e["step"], e["status"]) for e in changes],
                         [("first", "staged"), ("second", "staged"), ("second", "committed")])
        self.assertIsNone(changes[0]["previous_step"])
        self.assertEqual(changes[1]["previous_step"], "first")
        self.assertEqual(changes[1]["value_type"], "list")
        self.assertEqual(changes[2]["revision"], changes[1]["revision"] + 1)
        self.assertNotIn("seed", str(changes))
        failed = add(items=[1], extra=[2], divisor=0)
        self.assertEqual(failed["metadata"]["error"]["code"], "WORKFLOW_EXPRESSION")
        canceled = add(items=[3], cancel=True)
        self.assertEqual(canceled["status"]["state"], "canceled")
        temporary = add(items=[4], extra=[5], temporary=True)
        self.assertEqual(self.result(temporary), ["seed", 4, 5])
        for task in (failed, canceled, temporary):
            self.assertFalse(any(e["kind"] == "workflow_session" and e.get("status") == "committed" for e in self.events(task)))
        read = self.turn(flow)
        self.assertEqual(self.result(read), ["seed", 0, False])
        self.assertFalse(any(e["kind"] == "workflow_session" and "operation" in e for e in self.events(read)))
        self.assertEqual(self.result(self.turn(flow, "reset")), ["seed"])
        self.assertEqual(self.result(self.turn(flow)), ["seed"])

    def test_child_assignment_is_local_even_when_it_shares_the_parent_session_name(self):
        self.access()
        body = chain(node("start", "input", fields=[field("item", "number"), field("index", "number")]),
                     node("copy", "assign", assignments=[assignment("memo", "start.item", "number")]),
                     node("out", "output", source="copy.memo", format="json"))
        graph = chain(
            node("start", "input", fields=[field("items", "list")],
                 session_variables=[{"name": "memo", "type": "number", "default": 23}]),
            node("each", "iteration", body=body, source="start.items", limit=5, on_error="null"),
            node("out", "output", format="json", fields=[{**field("items", "list"), "source": "each.value"},
                                                        {**field("outer", "number"), "source": "start.memo"}]),
        )
        flow = self.save("子图同名变量", graph)
        for items in ([1, 2], [4]):
            task = self.turn(flow, items=items)
            self.assertEqual(self.result(task), {"items": items, "outer": 23})
            self.assertFalse(any(e["kind"] == "workflow_session" and "operation" in e for e in self.events(task)))
        body["nodes"][1]["data"]["config"]["assignments"][0]["scope"] = "conversation"
        with self.assertRaises(ServiceError):
            workflow.validate_graph(graph, None, None)

    def test_session_lookup_cannot_change_flow_or_owner(self):
        token = self.access()
        memory = self.server.engine.memory
        first = self.save("隔离 A", sessions.session_graph())
        second = self.save("隔离 B", sessions.session_graph())
        task = self.turn(first, "write", amount=1234)
        self.assertEqual(self.result(task), 1234)
        cid = task["metadata"]["request"]["conversation_id"]
        owner = memory.owner(token)
        self.assertEqual(memory.read_workflow_variables(owner, cid, first["id"])[1]["current"]["value"], 1234)
        for identity, flow in ((owner, second), (memory.owner(self.access()), first)):
            with self.assertRaises(ServiceError) as caught:
                memory.read_workflow_variables(identity, cid, flow["id"])
            self.assertIn(caught.exception.code, ("NOT_FOUND", "FORBIDDEN"))
