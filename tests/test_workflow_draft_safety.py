"""Invalid but editable v2 graphs stay local to their revision and cannot run as a different graph."""
import unittest
from copy import deepcopy
from itertools import pairwise

import test_workflow
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.workflow import catalog, freeze, workflow_issues
from stock_predict_mailer.control.workflow_chat import WorkflowChat
from test_workflow_nodes import edge, node


def diagram(*middle):
    nodes = [node("start", "input", fields=[]), *middle, node("out", "output", format="text", source="start.message")]
    return {"version": 2, "nodes": nodes, "edges": [edge(a["id"], b["id"]) for a, b in pairwise(nodes)]}


class DraftSafetyTests(unittest.TestCase):
    setUp = test_workflow.WorkflowTests.setUp

    def test_a_system_submission_never_silently_runs_a_different_graph(self):
        settings = self.store.settings()
        raw = {"mode": "system", "key": "test"}
        system = catalog()["system"]
        self.assertEqual(freeze(raw, self.engine, settings), freeze({**raw, "graph": system}, self.engine, settings))
        changed = deepcopy(system)
        changed["nodes"][-1]["data"]["enabled"] = False
        for name, graph in (("custom", diagram()), ("edited", changed), ("null", None)):
            with self.subTest(name=name):
                spec = {**raw, "graph": graph}
                with self.assertRaises(ServiceError) as caught:
                    freeze(spec, self.engine, settings)
                self.assertEqual(caught.exception.code, "INVALID_WORKFLOW")
                self.assertIn("自定义", workflow_issues(spec, self.engine, settings)[0]["message"])

    def test_incomplete_graph_cannot_break_other_saved_definitions(self):
        flows = WorkflowChat(self.engine)
        valid = flows.save("owner", {"name": "正常", "graph": diagram()})
        missing = diagram(node("broken", "unknown"))
        del missing["nodes"][1]["data"]["type"]
        missing["nodes"].reverse()  # An incomplete card may precede the entry in storage order.
        human = diagram(node("broken", "human", actions=[{}], fields=[]))
        human["edges"][-1].update(field="__action_value", output="send")
        assignment = diagram(node("broken", "assign", assignments=[{"name": "test", "value_type": "text"}]))
        assignment["edges"][0].update(input="source")
        aggregate = diagram(node("broken", "aggregate", mode="exclusive", value_type="text", empty="omit"))
        for label, graph in (("empty action", human), ("missing assignment", assignment),
                             ("missing sources", aggregate), ("missing type", missing)):
            with self.subTest(label=label):
                raw = {"mode": "custom", "key": "check", "graph": graph}
                errors = workflow_issues(raw, self.engine, self.store.settings())
                self.assertTrue(any(item.get("node") == "broken" for item in errors), errors)
                with self.assertRaises(ServiceError):
                    freeze(raw, self.engine, self.store.settings())
                saved = flows.save("owner", {"name": label, "graph": graph, "draft": True})
                self.assertTrue(saved["draft"])
                self.assertEqual(flows.get("owner", saved["id"])["graph"], graph)
                listed = {item["id"]: item for item in flows.list("owner")["items"]}
                self.assertTrue(listed[valid["id"]]["runnable"])
                self.assertFalse(listed[saved["id"]]["runnable"])
                self.assertEqual(listed[saved["id"]]["revision"], saved["revision"])

    def test_exclusive_sources_can_be_supplied_by_a_real_edge(self):
        graph = diagram(node("collect", "aggregate", mode="exclusive", value_type="text", empty="omit"))
        graph["edges"][0].update(input="sources", output="message")
        graph["nodes"][-1]["data"]["config"]["source"] = "collect.value"
        spec = freeze({"mode": "custom", "key": "wired", "graph": graph}, self.engine, self.store.settings())
        self.assertEqual(spec["order"], ["start", "collect", "out"])
