"""Typed fields must survive real submission, validation, approval and replay."""
import unittest

import test_workflow_nodes as cases
from stock_predict_mailer.control.workflow import workflow_issues
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node


class FieldRouteTests(unittest.TestCase):
    setUp = cases.VariableWorkflowTests.setUp
    tearDown = cases.VariableWorkflowTests.tearDown
    access = cases.VariableWorkflowTests.access
    save = cases.VariableWorkflowTests.save
    submit = cases.VariableWorkflowTests.submit
    terminal = cases.VariableWorkflowTests.terminal
    run_flow = cases.VariableWorkflowTests.run_flow
    result = cases.VariableWorkflowTests.result

    def issues(self, graph):
        return workflow_issues({"mode": "custom", "graph": graph, "key": "fields"}, self.server.engine, self.server.store.settings())

    def test_old_control_value_and_explicit_value_have_distinct_meanings(self):
        self.access()
        graph = chain(node("start", "input", fields=[field("value", "text")]),
                      node("end", "output", format="json", fields=[field("legacy", "text"), field("mapped", "text")]))
        graph["edges"] = [dict(graph["edges"][0], input="legacy"), dict(graph["edges"][0], input="mapped", field="value")]
        flow = self.save("两种取值", graph)
        task = self.run_flow(flow, "旧图消息", value="新命名变量")
        self.assertEqual(self.result(task), {"legacy": "旧图消息", "mapped": "新命名变量"})
        self.assertEqual(task["metadata"]["workflow"]["graph"]["edges"], flow["graph"]["edges"])

    def test_optional_output_called_source_obeys_its_own_default(self):
        self.access()
        graph = chain(node("start", "input", fields=[dict(field("score", "number"), required=False)]),
                      node("end", "output", format="json", fields=[dict(field("source", "number"), required=False, default=0)]))
        graph["edges"][0].update(input="source", output="score")
        flow = self.save("同名可选端口", graph)
        self.assertEqual(self.result(self.run_flow(flow, "")), {"source": 0})
        self.assertEqual(self.result(self.run_flow(flow, "", score=3)), {"source": 3})
        del graph["nodes"][1]["data"]["config"]["fields"][0]["default"]
        optional = self.save("不提供可选来源", graph)
        self.assertEqual(self.result(self.run_flow(optional, "")), {})

    def test_output_source_template_and_type_errors_locate_the_affected_row(self):
        self.access()
        first = dict(field("first", "text"), source="start.message")
        for location, second in (
            ("source", dict(field("second", "text"), source="start.removed")),
            ("template", dict(field("second", "text"), template="{{start.removed}}")),
            ("source", dict(field("second", "number"), source="start.message")),
            ("source", dict(field("second", "text"), source="")),
        ):
            with self.subTest(second=second):
                graph = chain(node("start", "input", fields=[]), node("end", "output", format="json", fields=[first, second]))
                issues = self.issues(graph)
                self.assertTrue(any(item.get("node") == "end" and item.get("field") == f"fields.1.{location}"
                                    for item in issues), issues)

    def test_message_errors_use_the_message_index_even_for_same_label(self):
        self.access()
        start = node("start", "input", fields=[])
        messages = [{"role": "system", "mode": "plain", "content": "分析合成样本"},
                    {"role": "user", "mode": "plain", "content": "{{start.missing}}"}]
        model = node("generator", "llm", format="text", messages=messages)
        model["data"]["label"] = start["data"]["label"]
        graph = chain(start, model, node("end", "output", source="generator.value", format="text"))
        issues = self.issues(graph)
        self.assertTrue(any(item.get("node") == "generator" and item.get("field") == "messages.1" for item in issues), issues)
