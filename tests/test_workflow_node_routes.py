"""Exercise branch typing, stable route IDs and owner-only human continuation."""
import unittest
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import test_workflow_extended_nodes as extended
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow, workflow_branch, workflow_wiring
from test_workflow_branch_node import graph as branch_graph
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import field
from test_workflow_nodes import edge, node


def routed_graph(kind):
    cases = []
    for name, term in (("market", "行情"), ("filing", "财报")):
        rule = ({"match": term, "description": term + "分类"} if kind == "classifier" else
                {"conditions": [{"operation": "contains", "match": term}]})
        cases.append({"id": name, "label": term, **rule})
    paths = ("market", "filing", "default")
    return {"version": 2, "nodes": [
        node("start", "input", fields=[]),
        node("route", kind, source="start.message", cases=cases, fallback=True),
        *[node(name, "template", template=name + " / {{route.label}}") for name in paths],
        node("merge", "aggregate", mode="exclusive", value_type="text", empty="omit",
             sources=[name + ".value" for name in paths]),
        node("out", "output", format="text", source="merge.value"),
    ], "edges": [edge("start", "route"), *[edge("route", name, name) for name in paths],
                 *[edge(name, "merge") for name in paths], edge("merge", "out")]}


def approval_graph():
    return {"version": 2, "nodes": [
        node("start", "input", fields=[]),
        node("review", "human", prompt="确认 {{start.message}}", channel="webapp", wait_seconds=60,
             actions=[{"id": "approve", "label": "通过", "style": "primary"},
                      {"id": "return", "label": "退回", "style": "default"}],
             fields=[field("note", "text")]),
        node("done", "output", format="text", source="review.__action_id"),
        node("late", "output", format="text", source="review.__action_id"),
    ], "edges": [edge("start", "review"), edge("review", "done", "value"), edge("review", "late", "timeout")]}


class RouteValidationTests(unittest.TestCase):
    def test_replacing_a_route_with_the_same_label_keeps_the_missing_port_visible(self):
        for kind in ("classifier", "branch", "human"):
            with self.subTest(kind=kind):
                graph = approval_graph() if kind == "human" else routed_graph(kind)
                config = graph["nodes"][1]["data"]["config"]
                if kind == "human":
                    graph["edges"][1]["output"] = "approve"
                    route = config["actions"][0]
                else:
                    route = config["cases"][0]
                old_id = route["id"]
                route["id"] = "replacement"
                with self.assertRaises(ServiceError) as caught:
                    workflow.validate_graph(graph, None, None)
                issue = caught.exception.as_dict()["error"]["issues"][0]
                self.assertEqual((issue["code"], issue["edge_index"], issue["output"]), ("PORT", 1, old_id))

    def test_wired_source_and_reference_are_validated_together(self):
        for source, op, compared in (("count", "equals", "message"), ("count", "not_equals", "message"),
                                     ("message", "contains", "minimum")):
            with self.subTest(source=source, operation=op):
                graph = branch_graph()
                graph["edges"][0].update(output=source, input="source")
                conditions = graph["nodes"][1]["data"]["config"]["cases"][0]["conditions"]
                conditions[1] = {"operation": op, "compare_ref": f"start.{compared}"}
                with self.assertRaises(ServiceError) as caught:
                    workflow.validate_graph(graph, None, None)
                issue = caught.exception.as_dict()["error"]["issues"][0]
                self.assertEqual((issue["node"], issue["field"], issue["edge_index"]), ("branch", "cases.if_case.1", 0))
                self.assertEqual(issue["code"], "TYPE")

    def test_wired_source_does_not_override_explicit_conditions(self):
        graph = branch_graph()
        graph["edges"][0].update(output="count", input="source")
        rule = graph["nodes"][1]["data"]["config"]["cases"][0]["conditions"][1]
        rule.update(operation="equals")
        del rule["source"]
        workflow.validate_graph(graph, None, None)
        rule.update(source="start.message", operation="contains", compare_ref="start.optional_text")
        workflow.validate_graph(graph, None, None)

    def test_timeout_cannot_wire_an_unsubmitted_field(self):
        graph = approval_graph()
        graph["edges"][-1].update(field="note", input="source")
        with self.assertRaises(ServiceError) as caught:
            workflow.validate_graph(graph, None, None)
        issue = caught.exception.as_dict()["error"]["issues"][0]
        self.assertEqual((issue["node"], issue["edge_index"], issue["code"]), ("late", 2, "VARIABLE_PATH"))
        graph["edges"][-1]["field"] = "__action_id"
        workflow.validate_graph(graph, None, None)

    def test_partial_action_draft_returns_a_diagnostic_instead_of_raising(self):
        graph = approval_graph()
        graph["nodes"][1]["data"]["config"]["actions"] = [{}]
        graph["edges"][1].update(output="approve", input="source")
        issues, *_ = workflow_wiring.topology(graph, workflow.NODES, workflow.CONDITIONS)
        self.assertTrue(any(issue.get("edge_index") == 1 for issue in issues))

    def test_timeout_cannot_reference_an_unsubmitted_field(self):
        graph = approval_graph()
        graph["nodes"][-1]["data"]["config"]["source"] = "review.note"
        with self.assertRaises(ServiceError) as caught:
            workflow.validate_graph(graph, None, None)
        issue = caught.exception.as_dict()["error"]["issues"][0]
        self.assertEqual((issue["node"], issue["code"]), ("late", "VARIABLE_PATH"))

    def test_distinct_actions_are_exclusive_but_a_shared_exit_overlaps_each_submission(self):
        graph = approval_graph()
        graph["nodes"].pop()
        graph["edges"][1:] = [{**edge("review", "done", port), "field": "__action_id", "input": "source"}
                              for port in ("approve", "return", "timeout")]
        workflow.validate_graph(graph, None, None)
        graph["edges"][2]["output"] = "value"
        with self.assertRaises(ServiceError) as caught:
            workflow.validate_graph(graph, None, None)
        issues = caught.exception.as_dict()["error"]["issues"]
        self.assertEqual({i["edge_index"] for i in issues if i["code"] == "SINGLE_INPUT"}, {1, 2})

    def test_short_circuit_skips_unavailable_operands_without_recording_input_values(self):
        cfg = branch_graph()["nodes"][1]["data"]["config"]
        cfg["cases"][0]["logic"] = "or"
        recorder = Mock()
        selected = workflow_branch.select(cfg, {"start.message": "预测 PRIVATE"}, "branch", recorder)
        self.assertEqual(selected, "if_case")
        event = recorder.emit.call_args.kwargs
        self.assertEqual(event["skipped_cases"], ["elif_case"])
        self.assertEqual(event["checks"][0]["skipped_conditions"], 1)
        self.assertEqual(len(event["checks"][0]["conditions"]), 1)
        self.assertNotIn("PRIVATE", str(event))

    def test_missing_comparison_variable_reports_the_exact_condition(self):
        cfg = branch_graph()["nodes"][1]["data"]["config"]
        with self.assertRaises(ServiceError) as caught:
            workflow_branch.select(cfg, {"start.message": "预测", "start.count": 1}, "branch", Mock())
        self.assertEqual(caught.exception.code, "WORKFLOW_VARIABLE_MISSING")
        self.assertEqual(caught.exception.as_dict()["error"]["issues"][0]["field"], "cases.if_case.1")


class RuntimeRouteTests(unittest.TestCase):
    setUp = extended.ExtendedWorkflowTests.setUp
    tearDown = extended.ExtendedWorkflowTests.tearDown
    access = extended.ExtendedWorkflowTests.access
    save = extended.ExtendedWorkflowTests.save
    submit = extended.ExtendedWorkflowTests.submit
    terminal = extended.ExtendedWorkflowTests.terminal
    waiting = extended.ExtendedWorkflowTests.waiting
    restart_console = extended.ExtendedWorkflowTests.restart_console
    run_flow = extended.ExtendedWorkflowTests.run_flow
    events = extended.ExtendedWorkflowTests.events
    result = extended.ExtendedWorkflowTests.result

    def test_ordered_first_match_default_merge_and_frozen_route_ids(self):
        self.access()
        for kind in ("classifier", "branch"):
            with self.subTest(kind=kind):
                graph = routed_graph(kind)
                flow = self.save(kind + " 有序分流", graph)
                first = self.run_flow(flow, "行情财报")
                self.assertEqual(self.result(first), "market / 行情")
                events = self.events(first)
                self.assertEqual([e["selected"] for e in events if e["kind"] == "branch"], [["market"]])
                self.assertEqual({e["step"] for e in events if e.get("status") == "skipped"}, {"filing", "default"})
                self.assertEqual(self.result(self.run_flow(flow, "财报")), "filing / 财报")
                self.assertEqual(self.result(self.run_flow(flow, "其他")), "default / 默认出口")
                self.assertEqual(self.result(self.run_flow(flow, "")), "default / 默认出口")
                cases = graph["nodes"][1]["data"]["config"]["cases"]
                cases.reverse()
                cases[0]["label"] = "财报复核"
                updated = self.client.put(f"{BASE}/{flow['id']}", headers=MODE, json={
                    "name": flow["name"], "graph": graph, "base_revision": flow["revision"]}).raise_for_status().json()
                self.assertEqual(self.result(self.run_flow(updated, "行情财报")), "filing / 财报复核")
                self.assertEqual(self.result(self.run_flow(updated, "行情")), "market / 行情")
                self.assertEqual(self.result(self.run_flow(updated, "其他")), "default / 默认出口")
                history = self.client.get(f"{BASE}/{flow['id']}/runs/{first['id']}", headers=MODE).raise_for_status().json()
                original = history["task"]["metadata"]["workflow"]["graph"]["nodes"][1]["data"]["config"]["cases"]
                self.assertEqual([(c["id"], c["label"]) for c in original], [("market", "行情"), ("filing", "财报")])
                self.assertEqual(self.result(history["task"]), "market / 行情")

    def test_no_default_never_starts_an_unmatched_path(self):
        self.access()
        for kind in ("classifier", "branch"):
            with self.subTest(kind=kind):
                graph = routed_graph(kind)
                graph["nodes"][1]["data"]["config"]["fallback"] = False
                graph["nodes"] = [n for n in graph["nodes"] if n["id"] != "default"]
                graph["edges"] = [e for e in graph["edges"] if "default" not in (e["source"], e["target"])]
                graph["nodes"][-2]["data"]["config"]["sources"].remove("default.value")
                flow = self.save(kind + " 无默认出口", graph)
                task = self.run_flow(flow, "未命中")
                self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_NO_MATCH")
                self.assertFalse(any(e.get("step") in ("market", "filing", "merge", "out")
                                     and e.get("status") == "completed" for e in self.events(task)))

    def test_missing_optional_wire_does_not_reactivate_saved_source(self):
        self.access()
        graph = routed_graph("branch")
        graph["nodes"][0]["data"]["config"]["fields"] = [field("flag", "boolean", required=False)]
        graph["nodes"][1]["data"]["config"]["cases"] = [
            {"id": "market", "label": "有值", "operation": "exists"},
            {"id": "filing", "label": "无值", "conditions": [{"operation": "not_exists"}]},
        ]
        graph["edges"][0].update(output="flag", input="source")
        flow = self.save("按可选连线判断有无值", graph)
        self.assertEqual(self.result(self.run_flow(flow, "已填文字")), "filing / 无值")
        self.assertEqual(self.result(self.run_flow(flow, "已填文字", flag=False)), "market / 有值")

    def start_review(self, flow):
        tid = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex,
                                 "message": "流程复核", "parameters": {}})
        return tid, self.waiting(tid)

    def test_owner_approval_return_timeout_and_restart(self):
        key = self.access()
        graph = approval_graph()
        graph["edges"][1]["output"] = "approve"
        graph["nodes"].append(node("returned", "output", format="text", source="review.note"))
        graph["edges"].append(edge("review", "returned", "return"))
        flow = self.save("人工操作互斥", graph)
        for action, expected in (("approve", "approve"), ("return", "退回说明"), ("timeout", "timeout")):
            with self.subTest(action=action):
                tid, pending = self.start_review(flow)
                path = f"/api/tasks/{tid}/continue"
                payload = {"node": "review", "request_id": pending["request_id"], "action": action,
                           "values": {"note": "退回说明"}}
                if action == "approve":
                    self.access()
                    self.assertEqual(self.client.post(path, headers=MODE, json=payload).status_code, 403)
                    self.client.headers["X-Memory-Key"] = key
                if action == "return":
                    self.restart_console(key)
                if action == "timeout":
                    self.assertEqual(self.client.post(path, headers=MODE, json=payload).status_code, 400)
                    deadline = datetime.fromtimestamp(pending["expires_at"], UTC)
                    with patch("stock_predict_mailer.control.orchestrator.utcnow", return_value=deadline):
                        self.server.engine.expire_workflow_inputs()
                else:
                    self.assertEqual(self.client.post(path, headers=MODE, json=payload).status_code, 202)
                task = self.terminal(tid)
                self.assertEqual(self.result(task), expected)
                self.assertEqual(self.client.post(path, headers=MODE, json=payload).status_code, 400)
                events = self.events(task)
                self.assertEqual([e["selected"] for e in events if e["kind"] == "branch"], [[action]])
                self.assertEqual(sum(e.get("status") == "needs_input" for e in events), 1)

    def test_explicitly_cleared_optional_default_stays_absent_after_acceptance(self):
        self.access()
        graph = approval_graph()
        graph["nodes"][1]["data"]["config"]["fields"].append(
            {**field("optional", "number", required=False), "default": 10})
        graph["nodes"][2]["data"]["config"].update(format="json", source="review.value")
        flow = self.save("确认可清空默认值", graph)
        tid, waiting = self.start_review(flow)
        payload = {"node": "review", "request_id": waiting["request_id"], "action": "approve",
                   "values": {"note": "确认", "optional": None}}
        self.assertEqual(self.client.post(f"/api/tasks/{tid}/continue", headers=MODE, json=payload).status_code, 202)
        self.assertEqual(self.result(self.terminal(tid)), {"note": "确认"})

    def test_recovery_rejects_a_bound_but_invalid_action_response(self):
        key = self.access()
        flow = self.save("恢复时校验人工表单", approval_graph())
        tid, _ = self.start_review(flow)
        engine = self.server.engine
        pending = engine.pauses.get(tid)
        binding = engine.pauses._reply_binding(pending)
        for values in ({"note": "缺少动作"}, {"@action": "unknown", "note": "未知动作"}, {"@action": "approve"},
                       {"@action": "approve", "note": False}, {"@action": "approve", "note": "确认", "other": 1},
                       {"@action": "approve", "note": "字" * 1400}):
            with self.subTest(action=values.get("@action")):
                response = engine.pauses._seal({"@checkpoint": binding, "values": values})
                with self.assertRaises(ServiceError) as caught:
                    engine.pauses.response(replace(pending, response=response))
                self.assertEqual(caught.exception.code, "WORKFLOW_CHECKPOINT_INVALID")
        with engine.lock, self.server.store.db() as con:
            response = engine.pauses._seal({"@checkpoint": binding, "values": {"@action": "timeout", "note": "未提交的内容"}})
            con.execute("UPDATE workflow_pauses SET response=? WHERE task=?", (response, tid))
        self.restart_console(key)
        task = self.terminal(tid)
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_CHECKPOINT_INVALID")
        self.assertFalse(any(event["kind"] == "branch" for event in self.events(task)))
