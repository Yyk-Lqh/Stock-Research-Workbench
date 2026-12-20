"""The sample preview and saved workflow share the same restricted template renderer."""
import json
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import test_workflow_nodes as fixture
from stock_predict_mailer.control import workflow_llm
from test_workflow_chat import MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node

ENDPOINT = "/api/workflows/template/preview"


class TemplatePreviewTests(unittest.TestCase):
    setUp = fixture.VariableWorkflowTests.setUp
    tearDown = fixture.VariableWorkflowTests.tearDown
    access = fixture.VariableWorkflowTests.access
    save = fixture.VariableWorkflowTests.save
    submit = fixture.VariableWorkflowTests.submit
    terminal = fixture.VariableWorkflowTests.terminal
    run_flow = fixture.VariableWorkflowTests.run_flow
    result = fixture.VariableWorkflowTests.result

    def preview(self, template, **samples):
        return self.client.post(ENDPOINT, headers=MODE, json={"template": template, **samples})

    def assert_issue(self, response, location, *, line=None):
        self.assertEqual(response.status_code, 400)
        problem = response.json()["error"]["issues"][0]
        self.assertEqual((problem["node"], problem["field"]), ("template", location))
        if line is not None:
            self.assertEqual(problem["line"], line)
            self.assertIn(f"第 {line} 行", problem["message"])
        return problem

    def test_preview_matches_saved_run_for_loops_aliases_escaping_and_explicit_references(self):
        self.access()
        text = ('{% if visible %}{{ title|escape }}{% endif %} / {{ vars["start.count"] }}\n'
                '{% for row in rows %}{{ loop.index }}.{{ row.name|e }}={{ row.score|workflow_json }};'
                '{% else %}暂无{% endfor %} · {{ title }} · {% raw %}{{保留}}{% endraw %}')
        graph = chain(node("start", "input", fields=[field("items", "list"), field("label", "text"),
                                                     field("visible", "boolean"), field("count", "number")]),
                      node("render", "template", mode="jinja2", template=text, bindings=[
                          {"name": "rows", "source": "start.items"}, {"name": "title", "source": "start.label"},
                          {"name": "visible", "source": "start.visible"}]),
                      node("out", "output", format="text", source="render.output"))
        flow = self.save("预览效果核对", graph)
        rows = [{"name": "A&B", "score": 0}, {"name": "<C>", "score": False}]
        for enabled, items, expected in (
            (True, rows, '&lt;x&gt; / 0\n1.A&amp;B=0;2.&lt;C&gt;=false; · <x> · {{保留}}'),
            (False, [], ' / 0\n暂无 · <x> · {{保留}}'),
        ):
            with self.subTest(enabled=enabled):
                response = self.preview(text, bindings={"visible": enabled, "title": "<x>", "rows": items},
                                        variables={"start.count": 0})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {"value": expected})
                self.assertIn("no-store", response.headers["cache-control"])
                self.assertIn("application/json", response.headers["content-type"])
                task = self.run_flow(flow, "", items=items, visible=enabled, label="<x>", count=0)
                self.assertEqual(self.result(task), response.json()["value"])

    def test_sample_only_preview_never_reads_task_state_or_dispatches_external_calls(self):
        self.access()
        engine, store = self.server.engine, self.server.store

        def counts():
            tables = ("tasks", "task_events", "workflow_definitions", "workflow_pauses", "conversations", "conversation_turns")
            with store.db() as con:
                return [con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in tables]

        before = counts()
        with ExitStack() as stack:
            probes = [stack.enter_context(patch.object(obj, action, side_effect=AssertionError)) for obj, action in (
                (store, "task"), (store, "events"), (store, "settings"), (engine, "submit"),
                (engine.memory, "state"), (engine.memory, "recall"), (engine.knowledge, "answer"),
                (engine.models, "workflow_generate"), (engine.models, "generate"),
                (engine.mcp, "call"), (engine, "notify_many"),
            )]
            text = '{{ vars["first.score"]|workflow_json }}'
            response = self.preview(text, variables={"first.score": {"sample": [0, False, None]}})
            self.assertEqual(response.json(), {"value": '{"sample": [0, false, null]}'})
            missing = self.assert_issue(self.preview(text), "template", line=1)
            self.assertEqual(missing["code"], "WORKFLOW_VARIABLE_MISSING")
            self.assert_issue(self.preview(text, task_id="not-a-lookup"), "template")
            for probe in probes:
                probe.assert_not_called()
        self.assertEqual(counts(), before)

    def test_only_an_authenticated_professional_session_can_preview(self):
        content = {"template": "预览"}
        self.assertEqual(self.client.post(ENDPOINT, headers=MODE, json=content).status_code, 403)
        self.access()
        for headers in ({}, {"X-Analysis-Mode": "standard"}, {"X-Analysis-Mode": "legacy"},
                        {**MODE, "X-Memory-Key": "invalid"}, {**MODE, "X-CSRF-Token": "invalid"}):
            response = self.client.post(ENDPOINT, headers=headers, json=content)
            self.assertEqual(response.status_code, 403)
            self.assertNotIn("预览", response.text)
        self.assertEqual(self.client.get(ENDPOINT, headers=MODE).status_code, 404)
        self.assertEqual(self.preview("预览").json(), {"value": "预览"})

    def test_template_faults_identify_the_source_line_without_echoing_values(self):
        self.access()
        samples = {"row": {}, "column": "private-lookup-key", "rows": [1]}
        for body, reason in (
            ("{% if %}", "语法"), ("{{ missing }}", "未绑定"), ("{{ row[column] }}", "字段"),
            ("{{ vars['a.field'] }}", "a.field"), ("{{ vars[column] }}", "变量键"),
            ("{{ row|upper }}", "无参数"), ("{{ row|escape(1) }}", "无参数"),
            ("{{ row|e(foo=1) }}", "无参数"), ("{{ self|escape }}", "内部对象"),
            ("{% for row in rows %}{{ loop|e }}{% endfor %}", "内部对象"),
            ("{{ 1e999|workflow_json }}", "有限"),
        ):
            with self.subTest(expression=body):
                response = self.preview("标题\n\n" + body, bindings=samples)
                problem = self.assert_issue(response, "template", line=3)
                self.assertIn(reason, problem["message"])
                self.assertNotIn("private-lookup-key", response.text)

    def test_credentials_and_hidden_sample_fields_never_return_in_preview(self):
        self.access()
        marker = "preview-private-sentinel"
        for target, values in (
            ("bindings", {"unused": [{"api_key": marker}]}),
            ("bindings", {"row": {"api.key": marker}}),
            ("bindings", {"row": {"headers": [{"name": "Authorization", "value": marker}]}}),
            ("bindings", {"token": marker}),
            ("bindings", {"row": json.dumps({"password": marker})}),
            ("variables", {"start.cookie": marker}),
            ("variables", {"start.data": {"nested": "Bearer " + marker}}),
        ):
            with self.subTest(target=target):
                response = self.preview("无引用", **{target: values})
                self.assertIn("凭据", self.assert_issue(response, target)["message"])
                self.assertNotIn(marker, response.text)
        for response in (self.preview("Authorization: Basic " + marker),
                         self.preview("{{ key }}={{ val }}", bindings={"key": "api_key", "val": marker})):
            self.assertIn("凭据", self.assert_issue(response, "template")["message"])
            self.assertNotIn(marker, response.text)
        value = {"enabled": False, "environment": "test", "token_count": 0}
        self.assertEqual(self.preview("{{ item|workflow_json }}", bindings={"item": value}).json(),
                         {"value": json.dumps(value)})

    def test_invalid_shapes_duplicate_keys_and_nonfinite_values_are_rejected(self):
        self.access()
        for key, sample in (
            ("bindings", []), ("bindings", {"loop": False}), ("bindings", {"9bad": 0}),
            ("bindings", {f"v{i}": i for i in range(13)}), ("variables", None),
            ("variables", {"start.nested.key": 0}), ("variables", {"bad": 1}),
        ):
            with self.subTest(field=key):
                self.assert_issue(self.preview("ok", **{key: sample}), key)
        for text in (None, [], "", " ", "a" * 4001):
            self.assert_issue(self.preview(text), "template")
        for content in (b'{"template":"x","bindings":{"a":1e999}}', b'{"template":"x","template":"y"}',
                        b'{"template":"x","variables":{"a.a":"\\ud800"}}'):
            response = self.client.post(ENDPOINT, headers={**MODE, "Content-Type": "application/json"}, content=content)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.preview("a" * 4000).json()["value"], "a" * 4000)

    def test_utf8_input_and_output_limits_and_elapsed_time_are_enforced(self):
        self.access()
        length = 12_000 - len(json.dumps({"label": "", "vars": {}}))
        value = "A" * length
        self.assertEqual(self.preview("{{ label }}", bindings={"label": value}).json(), {"value": value})
        self.assertIn("12 KB", self.preview("{{ label }}", bindings={"label": value + "B"}).text)
        self.assert_issue(self.preview("ok", variables={"x.note": "过" * 4000}), "variables")
        loop = "{% for item in rows %}{{ value }}{% endfor %}"
        samples = {"rows": [1, 2, 3, 4], "value": "甲" * 1000}
        self.assertEqual(self.preview(loop, bindings=samples).json(), {"value": "甲" * 4000})
        samples["value"] += "甲"
        problem = self.assert_issue(self.preview(loop, bindings=samples), "template")
        self.assertIn("输出超过 12 KB", problem["message"])
        self.assertNotIn("甲", problem["message"])
        with patch.object(workflow_llm, "time") as clock:
            clock.monotonic.side_effect = [0, .21]
            slow = self.assert_issue(self.preview("输出"), "template")
        self.assertIn("时间上限", slow["message"])
