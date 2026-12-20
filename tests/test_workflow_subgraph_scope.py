"""Exercise local repeat scopes and the shared execution envelope via validated graphs."""
import asyncio
import unittest
from unittest.mock import Mock, patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow, workflow_subgraph, workflow_values
from stock_predict_mailer.control.execution import Progress
from stock_predict_mailer.control.models import Budget
from test_workflow_extended_nodes import calculation_body, chain, field
from test_workflow_nodes import node


def loop_config(**changes):
    body = chain(node("local", "input", fields=[field("state", "object"), field("round", "number")]),
                 node("result", "output", source="local.state", format="json"))
    return {"body": body, "limit": 2, "variables": [{"name": "count", "type": "number", "value": 0}], **changes}


def parent(kind, config):
    return chain(node("start", "input", fields=[field("items", "list"), field("bound", "number")]),
                 node("repeat", kind, **config),
                 node("out", "output", source="repeat.value", format="json"))


def iteration(**changes):
    return parent("iteration", {"body": calculation_body("item", "index", "12 / value"), "limit": 5,
                                "source": "start.items", "on_error": "skip", **changes})


class RepeatScopeTests(unittest.TestCase):
    def invalid(self, cfg, location):
        with self.assertRaises(ServiceError) as caught:
            workflow.validate_graph(parent("loop", cfg), None, None)
        issue = caught.exception.as_dict()["error"]["issues"][0]
        self.assertEqual((issue["node"], issue["field"]), ("repeat", location))

    def test_invalid_initializers_and_duplicate_names_locate_the_exact_row(self):
        first = {"name": "count", "type": "number", "value": 0}
        for second, part in (
            (first, "name"),
            ({**first, "name": "round"}, "name"),
            ({**first, "name": "rounds"}, "name"),
            ({**first, "name": "value"}, "name"),
            ({**first, "name": "other", "type": "unknown"}, "type"),
            ({**first, "name": "other", "value": False}, "value"),
            ({"name": "other", "type": "number", "source": []}, "source"),
            ({"name": "other", "type": "number", "source": "local.round"}, "source"),
        ):
            with self.subTest(second=second):
                self.invalid(loop_config(variables=[first, second]), "variables.1." + part)

    def test_condition_locations_use_the_repeat_editor_not_synthetic_branch_names(self):
        rule = {"source": "local.count", "operation": "gte", "match": 1}
        for other, path in (
            ({**rule, "source": "local.unknown"}, "conditions.1.source"),
            ({"source": "local.round", "operation": "gte", "compare_ref": "local.unknown"}, "conditions.1.compare_ref"),
            ({"source": "local.round", "operation": "gte", "compare_ref": "start.absent"}, "conditions.1.compare_ref"),
            ({**rule, "match": False}, "conditions.1"),
            ({"source": "local.count", "operation": "empty"}, "conditions.1"),
            ({"source": "start.bound", "operation": "equals", "match": False}, "conditions.1"),
        ):
            with self.subTest(other=other):
                self.invalid(loop_config(conditions=[rule, other]), path)

    def test_child_rejects_outer_fields_even_when_node_ids_overlap(self):
        cfg = loop_config()
        entry, result = cfg["body"]["nodes"]
        entry["id"] = cfg["body"]["edges"][0]["source"] = "start"
        result["data"]["config"]["source"] = "start.bound"
        self.invalid(cfg, "body")
        result["data"]["config"]["source"] = "start.state"
        workflow.validate_graph(parent("loop", cfg), None, None)
        entry["data"]["config"]["session_variables"] = [{"name": "stash", "type": "number", "default": 0}]
        self.invalid(cfg, "body")

    def test_only_external_references_are_requested_from_the_parent(self):
        cfg = loop_config(variables=[{"name": "count", "type": "number", "source": "start.bound"}], conditions=[
            {"source": "local.count", "operation": "equals", "compare_ref": "local.round"},
            {"source": "local.round", "operation": "gt", "compare_ref": "start.bound"},
            {"source": "start.items", "operation": "empty"},
        ])
        specs = list(workflow_subgraph.reference_specs(cfg, ()))
        self.assertEqual(specs, [("start.bound", "number", "variables.0.source"),
                                 ("start.bound", "number", "conditions.1.compare_ref"),
                                 ("start.items", "any", "conditions.2.source")])
        self.assertEqual(list(workflow_subgraph.repeat_references(cfg)), [(ref, kind) for ref, kind, _ in specs])

    def test_flatten_error_does_not_direct_users_to_parallelism(self):
        with self.assertRaises(ServiceError) as caught:
            workflow.validate_graph(iteration(flatten="yes"), None, None)
        issue = caught.exception.as_dict()["error"]["issues"][0]
        self.assertEqual((issue["node"], issue["field"]), ("repeat", "flatten"))


class RepeatExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def execute(self, raw, items, *, debug=None, steps=30, after_event=None):
        graph, order = workflow.validate_graph(raw, None, None, debug=debug)
        budget = Budget({"timeout_seconds": 60, "budget_usd": 0, "max_steps": steps}, asyncio.Event())
        self.events = []

        def append(_tid, event):
            self.events.append(event)
            if after_event:
                after_event(event, budget)

        store = Mock()
        store.append_event.side_effect = append
        budget.progress = Progress(store, "run", budget)
        return await workflow_values.run(
            None, {"graph": graph, "debug": debug, "order": order},
            {"message": "outer", "parameters": {"items": items, "bound": 1}},
            {"reasoning_effort": "extreme"}, budget, budget.progress,
        )

    def rounds(self):
        return [event for event in self.events if event["kind"] == "workflow_subgraph_round"]

    async def test_missing_optional_initializer_identifies_its_row_before_entering_the_child(self):
        cfg = loop_config(variables=[{"name": "floor", "type": "number", "value": 0},
                                     {"name": "count", "type": "number", "source": "start.optional"}])
        raw = parent("loop", cfg)
        raw["nodes"][0]["data"]["config"]["fields"].append(field("optional", "number", required=False))
        with self.assertRaises(workflow_values.FieldError) as caught:
            await self.execute(raw, [])
        exc = caught.exception
        self.assertEqual((exc.code, exc.node, exc.field), ("WORKFLOW_VARIABLE_MISSING", "repeat", "variables.1.source"))
        failure, = (event for event in self.events if event["kind"] == "node_result" and event["status"] == "failed")
        self.assertEqual((failure["step"], failure["field"]), ("repeat", "variables.1.source"))
        self.assertFalse(self.rounds())

    async def test_zero_round_and_fixed_loop_keep_only_declared_state(self):
        for stop, count, reason in ((0, 0, "condition"), (3, 2, "limit")):
            cfg = loop_config(conditions=[{"source": "local.round", "operation": "gte", "match": stop}])
            result = await self.execute(parent("loop", cfg), [])
            self.assertEqual(result["workflow_outputs"][0]["value"], {"count": 0})
            self.assertEqual(len(self.rounds()), count)
            event = next(item for item in self.events if item["kind"] == "workflow_subgraph_stop")
            self.assertEqual((event["rounds"], event["reason"]), (count, reason))

    async def test_parent_named_local_can_initialize_a_variable_without_shadowing_the_loop(self):
        cfg = loop_config(variables=[{"name": "count", "type": "number", "source": "local.bound"}],
                          conditions=[{"source": "local.round", "operation": "gte", "match": 1}])
        graph = parent("loop", cfg)
        graph["nodes"][0]["id"] = graph["edges"][0]["source"] = "local"
        result = await self.execute(graph, [])
        self.assertEqual(result["workflow_outputs"][0]["value"], {"count": 1})
        self.assertEqual(len(self.rounds()), 1)

    async def test_non_boolean_stop_and_iteration_limit_report_the_correct_controls(self):
        graph = parent("loop", {"source": "start.bound", "until": "state", "limit": 3,
                                 "body": calculation_body("state", "round", "value")})
        for raw, field_name in ((graph, "until"), (iteration(limit=1), "limit")):
            with self.subTest(field=field_name):
                with self.assertRaises(ServiceError):
                    await self.execute(raw, [1, 2])
                error = next(item for item in self.events if item["kind"] == "node_result" and item["step"] == "repeat")
                self.assertEqual(error.get("field"), field_name)
                self.assertFalse(self.rounds())

    async def test_invalid_item_does_not_reuse_prior_output_or_swallow_step_limit(self):
        result = await self.execute(iteration(on_error="null"), [3, 0, 4])
        self.assertEqual(result["workflow_outputs"][0]["value"], [4, None, 3])
        self.assertNotIn("output", self.rounds()[1])
        with self.assertRaises(ServiceError) as caught:
            await self.execute(iteration(on_error="null"), [1, 2], steps=3)
        self.assertEqual(caught.exception.code, "STEP_LIMIT")
        self.assertEqual([event["status"] for event in self.rounds()], ["failed"])

    async def test_cancellation_during_last_child_is_not_reported_as_a_completed_debug(self):
        original = workflow_subgraph.RoundProgress.emit

        def cancel_at_output(child, event, **data):
            original(child, event, **data)
            if event == "node_result" and data["step"] == "output":
                child.budget.cancelled.set()

        with patch.object(workflow_subgraph.RoundProgress, "emit", cancel_at_output), self.assertRaises(ServiceError) as caught:
            await self.execute(iteration(), [2], debug="repeat")
        self.assertEqual(caught.exception.code, "CANCELLED")
        self.assertEqual([event["status"] for event in self.rounds()], ["canceled"])

    async def test_expired_budget_after_skipped_item_still_fails_debug(self):
        def expire(event, budget):
            if event["kind"] == "workflow_subgraph_round" and event["status"] == "failed":
                budget.deadline = 0

        with self.assertRaises(ServiceError) as caught:
            await self.execute(iteration(), [0], debug="repeat", after_event=expire)
        self.assertEqual(caught.exception.code, "TASK_TIMEOUT")

    async def test_parallel_stop_joins_the_cancelled_sibling_and_never_starts_a_later_batch(self):
        evaluate = workflow_values.evaluate
        started = asyncio.Event()
        finished = asyncio.Event()

        async def wait_for_sibling(engine, item, request, values, settings, budget, spec, key, *args, **kwargs):
            if key == "compute":
                if values["start.index"] == 1:
                    started.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        finished.set()
                await started.wait()
            return await evaluate(engine, item, request, values, settings, budget, spec, key, *args, **kwargs)

        with patch.object(workflow_values, "evaluate", wait_for_sibling), self.assertRaises(ServiceError) as caught:
            await asyncio.wait_for(self.execute(iteration(parallel=2, on_error="stop"), [0, 2, 3]), timeout=3)
        self.assertEqual(caught.exception.code, "WORKFLOW_EXPRESSION")
        self.assertTrue(finished.is_set())
        self.assertEqual({event["index"]: event["status"] for event in self.rounds()}, {0: "failed", 1: "canceled"})
