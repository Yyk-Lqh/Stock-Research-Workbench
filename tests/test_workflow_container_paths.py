"""Local-only container runs, with real child scopes, Jinja rendering and parent receipts."""
import asyncio
import json
import unittest
from unittest.mock import Mock, patch

import test_workflow_subgraph_scope as repeat
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow, workflow_llm, workflow_values
from stock_predict_mailer.control.execution import Progress
from stock_predict_mailer.control.models import Budget
from stock_predict_mailer.control.workflow_session import Turn
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node


def render_body(text, item_type="object"):
    return chain(
        node("here", "input", fields=[field("item", item_type), field("index", "number")]),
        node("convert", "template", mode="jinja2", template=text,
             bindings=[{"name": "row", "source": "here.item"}, {"name": "pos", "source": "here.index"}]),
        node("done", "output", source="convert.output", format="text"),
    )


def counter_loop(**changes):
    body = chain(
        node("here", "input", fields=[field("state", "object"), field("round", "number")]),
        node("update", "code", source="here.state", value_type="object",
             expression='{"count": value["count"] + 1, "internal": "not a local"}'),
        node("done", "output", source="update.value", format="json"),
    )
    return repeat.parent("loop", repeat.loop_config(
        body=body,
        variables=[{"name": "count", "type": "number", "source": "start.bound"},
                   {"name": "approved", "type": "boolean", "value": False}],
        **changes,
    ))


class ContainerPathTests(unittest.IsolatedAsyncioTestCase):
    execute = repeat.RepeatExecutionTests.execute
    rounds = repeat.RepeatExecutionTests.rounds

    async def test_list_child_templates_and_aggregate_keep_input_order_when_second_finishes_first(self):
        body = render_body("{{ pos }} · {% if row == 0 %}零{% else %}{{ row|workflow_json }}{% endif %}", "number")
        graph = chain(
            node("start", "input", fields=[field("items", "list"), field("bound", "number")]),
            node("pick", "list", source="start.items", pipeline={
                "item_type": "number", "filter": {"field": "value", "operator": "ge", "value": 0},
                "sort": {"field": "value", "order": "desc"}, "selection": {"mode": "top", "count": 3}}),
            node("each", "iteration", source="pick.result", body=body, parallel=2, limit=3, on_error="stop"),
            node("collect", "aggregate", mode="object", empty="error",
                 entries=[{"name": port, "source": "each." + port} for port in ("value", "processed", "skipped")]),
            node("out", "output", source="collect.output", format="json"),
        )
        release = asyncio.Event()
        evaluate = workflow_values.evaluate

        async def delay_first(engine, item, request, scope, settings, budget, spec, key, *args, **kwargs):
            if key == "convert" and scope["here.index"] == 0:
                await asyncio.wait_for(release.wait(), timeout=3)
            return await evaluate(engine, item, request, scope, settings, budget, spec, key, *args, **kwargs)

        def finish(event, budget):
            if event["kind"] == "workflow_subgraph_round" and event["index"] == 1:
                release.set()

        with patch.object(workflow_values, "evaluate", delay_first):
            result = await self.execute(graph, [0, -3, 1, 2], after_event=finish)
        self.assertEqual(result["workflow_outputs"][0]["value"],
                         {"value": ["0 · 2", "1 · 1", "2 · 零"], "processed": 3, "skipped": 0})
        self.assertEqual([event["index"] for event in self.rounds()], [1, 0, 2])
        self.assertEqual(self.rounds()[0]["input_summary"], {"item": {"type": "number"}, "index": 1})
        empty = await self.execute(graph, [])
        self.assertEqual(empty["workflow_outputs"][0]["value"], {"value": [], "processed": 0, "skipped": 0})
        self.assertEqual(self.rounds(), [])

    async def test_failed_template_has_child_and_parent_locations_without_the_lookup_value(self):
        body = render_body("第 {{ pos }} 项\n{{ row[row.key] }}")
        items = [{"key": "x", "x": 0}, {"key": "PRIVATE_LOOKUP"}, {"key": "y", "y": False}]
        result = await self.execute(repeat.iteration(body=body, on_error="null"), items)
        self.assertEqual(result["workflow_outputs"][0]["value"], ["第 0 项\n0", None, "第 2 项\nFalse"])
        failed = self.rounds()[1]
        self.assertEqual((failed["child_node"], failed["child_field"]), ("convert", "template"))
        self.assertEqual(failed["nodes"][-1]["field"], "template")
        self.assertEqual(failed["code"], "WORKFLOW_TEMPLATE")
        self.assertIn("第 2 行", failed["reason"])
        self.assertNotIn("PRIVATE_LOOKUP", json.dumps(failed))
        self.assertNotIn("output", failed)
        with self.assertRaises(workflow_values.FieldError) as caught:
            await self.execute(repeat.iteration(body=body, on_error="stop"), items)
        self.assertEqual((caught.exception.node, caught.exception.field), ("repeat", "body"))
        self.assertIn("第 2 项", caught.exception.message)
        self.assertNotIn("PRIVATE_LOOKUP", caught.exception.message)
        self.assertEqual(len(self.rounds()), 2)
        outer = next(row for row in self.events if row["kind"] == "node_result" and row["step"] == "repeat")
        self.assertEqual(outer["field"], "body")

    async def test_iteration_input_mismatch_points_to_source_and_cannot_echo_raw_items(self):
        with self.assertRaises(workflow_values.FieldError) as caught:
            await self.execute(repeat.iteration(on_error="stop"), [1, "PRIVATE_ITEM"])
        self.assertEqual((caught.exception.node, caught.exception.field), ("repeat", "source"))
        failed = self.rounds()[-1]
        self.assertEqual(failed["input_summary"], {"item": {"type": "text", "size": 12}, "index": 1})
        self.assertEqual(failed["nodes"], [])
        self.assertNotIn("PRIVATE_ITEM", json.dumps(failed))

    async def test_loop_retains_only_named_state_and_distinguishes_last_condition_from_limit(self):
        for threshold, stop in ((3, "condition"), (4, "limit")):
            graph = counter_loop(conditions=[{"source": "local.count", "operation": "gte", "match": threshold},
                                             {"source": "local.approved", "operation": "equals", "match": False}])
            result = await self.execute(graph, [])
            self.assertEqual(result["workflow_outputs"][0]["value"], {"count": 3, "approved": False})
            self.assertEqual([row["output"]["count"] for row in self.rounds()], [2, 3])
            self.assertNotIn("internal", json.dumps(self.rounds()))
            self.assertEqual(self.rounds()[1]["input_summary"], {"state": {"type": "object", "size": 2}, "round": 1})
            final = next(row for row in self.events if row["kind"] == "workflow_subgraph_stop")
            self.assertEqual((final["rounds"], final["reason"]), (2, stop))

    async def test_loop_type_failure_locates_variable_without_publishing_next_state(self):
        graph = counter_loop()
        graph["nodes"][1]["data"]["config"]["body"]["nodes"][1]["data"]["config"]["expression"] = '{"count": False}'
        with self.assertRaises(workflow_values.FieldError) as caught:
            await self.execute(graph, [], debug="repeat")
        self.assertEqual((caught.exception.node, caught.exception.field), ("repeat", "variables.0"))
        self.assertEqual([(item["status"], item["code"]) for item in self.rounds()], [("failed", "WORKFLOW_VALUE")])
        self.assertNotIn("output", self.rounds()[0])
        self.assertNotIn("workflow_subgraph_stop", [row["kind"] for row in self.events])

    async def test_legacy_loop_type_and_expression_errors_point_to_source_and_until(self):
        for source, expression, path in (("start.items", "state == 1", "source"),
                                         ("start.bound", "state[0] == 0", "until")):
            graph = repeat.parent("loop", {"source": source, "limit": 2, "until": expression,
                                           "body": repeat.calculation_body("state", "round", "value")})
            with self.subTest(source=source):
                with self.assertRaises(workflow_values.FieldError) as caught:
                    await self.execute(graph, [])
                self.assertEqual((caught.exception.node, caught.exception.field), ("repeat", path))
                self.assertFalse(self.rounds())

    async def test_cancellation_at_stop_event_cannot_report_completed_debug(self):
        def cancel(event, budget):
            if event["kind"] == "workflow_subgraph_stop":
                budget.cancelled.set()

        with self.assertRaises(ServiceError) as caught:
            await self.execute(counter_loop(), [], debug="repeat", after_event=cancel)
        self.assertEqual(caught.exception.code, "CANCELLED")

    async def test_debug_matches_actual_jinja_with_alias_and_explicit_reference(self):
        text = ('{% for n in rows %}{% if not loop.first %} / {% endif %}{{ n|workflow_json }}'
                '{% else %}空{% endfor %} · {{ vars["start.bound"] }}')
        graph = chain(node("start", "input", fields=[field("items", "list"), field("bound", "number")]),
                      node("convert", "template", mode="jinja2", template=text,
                           bindings=[{"name": "rows", "source": "start.items"}]),
                      node("out", "output", format="text", source="convert.output"))
        for items, expected in (([False, 0, "<a>&", {"price": 0}], 'false / 0 / <a>& / {"price": 0} · 1'), ([], "空 · 1")):
            with self.subTest(items=items):
                debug = await self.execute(graph, items, debug="convert")
                result = await self.execute(graph, items)
                self.assertEqual(result["workflow_outputs"][0]["value"], expected)
                self.assertEqual(debug["summary"]["convert.output"], expected)
                self.assertEqual(debug["summary"]["convert.value"], expected)

    async def test_loop_cancellation_between_rounds_cannot_start_another_round(self):
        def cancel(event, budget):
            if event["kind"] == "workflow_subgraph_round":
                budget.cancelled.set()

        with self.assertRaises(ServiceError) as caught:
            await self.execute(counter_loop(), [], debug="repeat", after_event=cancel)
        self.assertEqual(caught.exception.code, "CANCELLED")
        self.assertEqual(len(self.rounds()), 1)
        self.assertNotIn("workflow_subgraph_stop", [row["kind"] for row in self.events])

    async def test_round_receipts_do_not_republish_session_content_or_document_ids(self):
        document_id = "a" * 32
        body = render_body("记录 {{ row }}", "text")
        result = await self.execute(repeat.iteration(body=body), [document_id, "Bearer PRIVATE_CREDENTIAL"])
        self.assertEqual(result["workflow_outputs"][0]["value"][0], f"记录 {document_id}")
        self.assertNotIn(document_id, json.dumps(self.rounds()))
        self.assertNotIn("PRIVATE_CREDENTIAL", json.dumps(self.rounds()))
        graph = repeat.iteration(source="start.saved", body=body)
        graph["nodes"][0]["data"]["config"]["session_variables"] = [{"name": "saved", "type": "list", "default": []}]
        normalized, order = workflow.validate_graph(graph, None, None)
        session = Turn({}, {"saved": ["PRIVATE_SESSION"]}, None, {"start.saved"})
        budget = Budget({"timeout_seconds": 30, "budget_usd": 0, "max_steps": 12}, asyncio.Event())
        self.events = []
        store = Mock()
        store.append_event.side_effect = lambda _, event: self.events.append(event)
        budget.progress = Progress(store, "run", budget)
        result = await workflow_values.run(None, {"graph": normalized, "order": order, "debug": None},
                                           {"message": "", "parameters": {"items": [], "bound": 0}},
                                           {"reasoning_effort": "extreme"}, budget, budget.progress, session=session)
        self.assertEqual(result["workflow_outputs"][0]["value"], ["记录 PRIVATE_SESSION"])
        self.assertNotIn("PRIVATE_SESSION", json.dumps(self.rounds()))
        self.assertEqual(self.rounds()[0]["input_summary"]["item"], {"protected": True})


class TemplateValueTests(unittest.TestCase):
    def render(self, template, **variables):
        bindings = {key: "start." + key for key in variables}
        scope = {bindings[key]: value for key, value in variables.items()}
        return workflow_llm.render_message(template, "jinja2", scope, "convert", "template", Mock(), bindings=bindings)

    def test_json_fields_and_user_loop_variables_are_not_internal_template_objects(self):
        text = ("{% for self in rows %}{{ loop.index0 }}·{{ loop['index'] }}·{{ self.loop }}·{{ self.self }}·"
                "{{ loop.first }}·{{ loop.last }}·{{ loop.length }}{% endfor %}")
        self.assertEqual(self.render(text, rows=[{"self": "<b>&</b>", "loop": False}]), "0·1·False·<b>&</b>·True·True·1")
        for expression in ("{{ self }}", "{% for row in rows %}{{ loop }}{% endfor %}"):
            with self.subTest(expression=expression):
                with self.assertRaises(workflow_values.FieldError) as caught:
                    self.render(expression, rows=[0])
                self.assertEqual((caught.exception.code, caught.exception.field), ("WORKFLOW_TEMPLATE", "template"))
                self.assertNotIn("Context", caught.exception.message)

    def test_undefined_and_size_errors_are_actionable_without_runtime_data(self):
        with self.assertRaises(workflow_values.FieldError) as missing:
            self.render("item\n{{ row[field] }}", row={}, field="PRIVATE_FIELD")
        self.assertIn("第 2 行", missing.exception.message)
        self.assertIn("字段", missing.exception.message)
        self.assertNotIn("PRIVATE_FIELD", missing.exception.message)
        with self.assertRaises(workflow_values.FieldError) as too_big:
            self.render("{% for item in rows %}{{ title }}{% endfor %}", title="甲" * 1001, rows=[1, 2, 3, 4])
        self.assertIn("输出", too_big.exception.message)
        self.assertIn("12 KB", too_big.exception.message)
        self.assertNotIn("甲", too_big.exception.message)
        self.assertEqual(self.render("{% for item in rows %}{{ title }}{% endfor %}", title="甲" * 1000,
                                     rows=[1, 2, 3, 4]), "甲" * 4000)
