"""Empty, mixed and equal-key lists through typed workflow validation and execution."""
import unittest
from unittest.mock import Mock

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow, workflow_list, workflow_values, workflow_wiring
from stock_predict_mailer.control.execution import Progress
from stock_predict_mailer.control.models import Budget
from test_workflow_list_node import field, pipeline_graph
from test_workflow_nodes import edge, node


def graph(pipeline, outputs, *, wired=None):
    raw = pipeline_graph([field("items", "list")], {"source": "start.items", "pipeline": pipeline}, outputs)
    for name, record in (wired or {}).items():
        raw["edges"].append({**edge("list", "out", record), "input": name})
    return raw


def warnings(raw):
    checked, _ = workflow.validate_graph(raw, None, None)
    issues, *_ = workflow_wiring.topology(checked, workflow.NODES, workflow.CONDITIONS, strict=True)
    return [issue for issue in issues if issue["code"] == "OPTIONAL_RECORD"]


class ListBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def execute(self, raw, items, *, engine=None, **request):
        checked, order = workflow.validate_graph(raw, None, None)
        store = Mock()
        self.events = []
        store.append_event.side_effect = lambda tid, item: self.events.append(item)
        budget = Budget({"timeout_seconds": 30, "max_steps": 20, "budget_usd": 0})
        budget.progress = Progress(store, "run", budget)
        result = await workflow_values.run(
            engine, {"graph": checked, "debug": None, "order": order},
            {"message": "", "parameters": {"items": items}, **request},
            {"reasoning_effort": "extreme"}, budget, budget.progress,
        )
        return result["workflow_outputs"][0]["value"]

    def test_only_scalar_records_can_be_absent(self):
        for config in ({"pipeline": {"item_type": "number"}}, {"operation": "filter"}, {"operation": "slice"}, {"operation": "sort"}):
            for name in ("first_record", "last_record"):
                self.assertTrue(workflow_list.optional_output(config, name))
            for name in ("value", "result"):
                self.assertFalse(workflow_list.optional_output(config, name))
        self.assertTrue(workflow_list.optional_output({"operation": "item"}, "value"))
        self.assertFalse(workflow_list.optional_output({"operation": "item"}, "first_record"))

    async def test_empty_records_keep_explicit_null_for_any_but_use_typed_defaults(self):
        pipeline = {"item_type": "number", "selection": {"mode": "nth", "count": 2}}
        raw = graph(pipeline, [
            field("items", "list", source="list.result"),
            field("optional", "number", source="list.first_record", required=False),
            {**field("fallback", "number", source="list.last_record"), "default": -1},
            field("nullable", "any", source="list.last_record"),
            field("wire", "number", required=False),
            {**field("wire_fallback", "number"), "default": -2},
        ], wired={"wire": "first_record", "wire_fallback": "last_record"})
        self.assertFalse(warnings(raw))
        self.assertEqual(await self.execute(raw, [2]), {"items": [], "fallback": -1, "nullable": None, "wire_fallback": -2})
        self.assertEqual(await self.execute(raw, [2, 0]), {
            "items": [0], "optional": 0, "fallback": 0, "nullable": 0, "wire": 0, "wire_fallback": 0,
        })

    async def test_required_records_warn_before_execution_and_fail_only_when_empty(self):
        pipeline = {"item_type": "number", "filter": {"field": "value", "operator": "ge", "value": 0}}
        for wired in (False, True):
            with self.subTest(wired=wired):
                raw = graph(pipeline, [field("price", "number", source=None if wired else "list.first_record")],
                            wired={"price": "first_record"} if wired else None)
                self.assertEqual(await self.execute(raw, [0, 2]), {"price": 0})
                with self.assertRaises(ServiceError) as caught:
                    await self.execute(raw, [-1])
                self.assertEqual(caught.exception.code, "WORKFLOW_VALUE")
                error = next(evt for evt in self.events if evt["kind"] == "node_result" and evt["step"] == "out")
                self.assertEqual(error.get("field"), "price" if wired else "fields.0.source")
                self.assertRegex(error["reason"], "首项|首条|第一|列表")
                self.assertTrue(any(issue["node"] == "out" and issue["severity"] == "warning" for issue in warnings(raw)))

    async def test_empty_collections_always_deliver_their_list_ports(self):
        raw = graph({"item_type": "text"}, [field(name, "list", source="list." + name) for name in ("result", "value")])
        self.assertEqual(await self.execute(raw, []), {"result": [], "value": []})
        self.assertFalse(warnings(raw))

    async def test_group_and_exclusive_merges_warn_about_empty_records_without_rejecting_valid_runs(self):
        for grouped in (True, False):
            for wired in (True, False):
                with self.subTest(grouped=grouped, wired=wired):
                    if grouped:
                        config = {"mode": "groups", "groups": [
                            {"name": "price", "type": "number", "sources": ["list.last_record"]},
                        ]}
                    else:
                        config = {"mode": "exclusive", "value_type": "number", "empty": "omit",
                                  "sources": [] if wired else ["list.last_record"]}
                    raw = graph({"item_type": "number"}, [
                        field("price", "number", source="merge.price" if grouped else "merge.value"),
                    ])
                    raw["nodes"].insert(2, node("merge", "aggregate", **config))
                    link = edge("list", "merge")
                    if wired:
                        # An old aggregate wire must not supersede a group-specific reference.
                        link.update(output="first_record" if grouped else "last_record", input="sources")
                    raw["edges"][1:] = [link, edge("merge", "out")]
                    issues = warnings(raw)
                    self.assertEqual(len(issues), 1, issues)
                    issue = issues[0]
                    self.assertEqual((issue["severity"], issue["node"]), ("warning", "merge"))
                    self.assertIn("list.last_record", issue["message"])
                    if grouped:
                        self.assertEqual(issue["field"], "groups.0")
                    elif wired:
                        self.assertEqual((issue["input"], issue["edge_index"]), ("sources", 1))
                    else:
                        self.assertEqual(issue["field"], "sources")
                    self.assertEqual(await self.execute(raw, [3, 0]), {"price": 0})
                    with self.assertRaises(ServiceError) as caught:
                        await self.execute(raw, [])
                    self.assertEqual(caught.exception.code, "WORKFLOW_VALUE")
                    failed = next(evt for evt in self.events if evt["kind"] == "node_result" and evt["status"] == "failed")
                    self.assertEqual(failed["step"], "merge")

    async def test_explicit_null_and_falsy_records_keep_their_original_json_types(self):
        raw = graph({"item_type": "any"}, [
            field("first", "any", source="list.first_record"),
            field("last", "any", source="list.last_record"),
            field("all", "list", source="list.value"),
        ])
        self.assertFalse(warnings(raw))
        for values in ([None, False], ["", 0], [{}, []]):
            with self.subTest(values=values):
                result = await self.execute(raw, values)
                self.assertEqual(result, {"first": values[0], "last": values[-1], "all": values})
                self.assertIs(type(result["first"]), type(values[0]))
                self.assertIs(type(result["last"]), type(values[-1]))

    async def test_legacy_item_and_sort_keep_scalar_and_type_contracts(self):
        raw = pipeline_graph([field("items", "list")], {"source": "start.items", "operation": "item", "start": -1},
                             [field("last", "any", source="list.value", required=False)])
        self.assertFalse(warnings(raw))
        self.assertIsNone((await self.execute(raw, []))["last"])
        self.assertIs((await self.execute(raw, [3, False]))["last"], False)
        raw["nodes"][1]["data"]["config"] = {"source": "start.items", "operation": "sort", "order": "asc"}
        with self.assertRaises(ServiceError) as caught:
            await self.execute(raw, [0, False])
        self.assertEqual(caught.exception.code, "WORKFLOW_VALUE")
        sorted_values = (await self.execute(raw, [2, 1.0, 1, 2.0]))["last"]
        self.assertEqual([type(value) for value in sorted_values], [float, int, int, float])

    async def test_top_n_does_not_allow_oversized_inputs(self):
        raw = graph({"item_type": "number", "selection": {"mode": "top", "count": 1}},
                    [field("items", "list", source="list.result")])
        self.assertEqual(await self.execute(raw, list(range(200))), {"items": [0]})
        with self.assertRaises(workflow_values.FieldError) as caught:
            await self.execute(raw, list(range(201)))
        self.assertEqual((caught.exception.code, caught.exception.field), ("WORKFLOW_VALUE", "source"))

    async def test_mixed_filter_then_stable_sort_then_selection_reaches_iteration_in_order(self):
        items = [False, 0, 2.0, 1, 2, "2", None, 1.0, True, -1]
        pipeline = {
            "item_type": "any", "filter": {"field": "value", "operator": "ge", "value": 0},
            "sort": {"field": "value", "order": "desc"}, "selection": {"mode": "top", "count": 4},
        }
        raw = graph(pipeline, [field("selected", "list", source="list.result"), field("computed", "list", source="each.value")])
        raw["nodes"].insert(2, node("each", "iteration", source="list.result", expression="item + index", limit=8, on_error="stop"))
        raw["edges"][1:] = [edge("list", "each"), edge("each", "out")]
        result = await self.execute(raw, items)
        self.assertEqual(result, {"selected": [2.0, 2, 1, 1.0], "computed": [2, 3, 3, 4]})
        self.assertEqual([type(item) for item in result["selected"]], [float, int, int, float])
        event = next(item for item in self.events if item["kind"] == "workflow_list")
        self.assertEqual((event["input_count"], event["filtered_count"], event["output_count"]), (10, 5, 4))
        self.assertEqual(items, [False, 0, 2.0, 1, 2, "2", None, 1.0, True, -1])

    async def test_tied_file_metadata_keeps_original_order_and_owner(self):
        refs = [letter * 32 for letter in "bac"]
        engine = Mock()
        engine.knowledge.document.return_value = {"filename": "record.txt", "metadata": {}, "status": "ready"}
        raw = graph({"item_type": "file", "sort": {"field": "extension", "order": "desc"}},
                    [field("files", "file_list", source="list.result"), field("first", "file", source="list.first_record")])
        result = await self.execute(raw, refs, engine=engine, _knowledge_owner="owner")
        self.assertEqual(result, {"files": refs, "first": refs[0]})
        self.assertEqual([call.args for call in engine.knowledge.document.call_args_list], [("owner", ref) for ref in refs])
        engine.knowledge.original.assert_not_called()

    async def test_mixed_types_are_not_coerced_and_errors_locate_the_item_without_its_value(self):
        for pipeline, items, path in (
            ({"item_type": "number"}, [0, False], "source"),
            ({"item_type": "text"}, ["", 0], "source"),
            ({"item_type": "boolean"}, [False, 1], "source"),
            ({"item_type": "any", "sort": {"field": "value", "order": "asc"}}, [0, "PRIVATE"], "pipeline.sort"),
            ({"item_type": "any", "sort": {"field": "value", "order": "desc"}}, [1, True], "pipeline.sort"),
            ({"item_type": "any", "sort": {"field": "value", "order": "asc"}}, [0, {"PRIVATE": 1}], "pipeline.sort"),
        ):
            with self.subTest(pipeline=pipeline, items=items):
                raw = graph(pipeline, [field("items", "list", source="list.result")])
                with self.assertRaises(workflow_values.FieldError) as caught:
                    await self.execute(raw, items)
                error = caught.exception
                self.assertEqual((error.code, error.field), ("WORKFLOW_VALUE", path))
                self.assertIn("第 2 项", error.message)
                self.assertNotIn("PRIVATE", error.message)
                self.assertFalse(any(item["kind"] == "workflow_list" for item in self.events))

    async def test_missing_filter_reference_locates_the_comparison_even_for_empty_input(self):
        raw = graph({"item_type": "number", "filter": {"field": "value", "operator": "ge", "ref": "start.threshold"}},
                    [field("items", "list", source="list.result")])
        raw["nodes"][0]["data"]["config"]["fields"].append(field("threshold", "number", required=False))
        with self.assertRaises(ServiceError) as caught:
            await self.execute(raw, [])
        self.assertEqual(caught.exception.code, "WORKFLOW_VARIABLE_MISSING")
        error = next(evt for evt in self.events if evt["kind"] == "node_result" and evt["step"] == "list")
        self.assertEqual(error.get("field"), "pipeline.filter.ref")
