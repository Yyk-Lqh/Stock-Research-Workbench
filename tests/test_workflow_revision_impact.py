"""Static impact is directional, bounded, and limited to visible historical fields."""
import unittest
from copy import deepcopy

from stock_predict_mailer.control.workflow_revision_impact import analyze
from test_workflow_nodes import classification, edge, node


def graph(*consumers):
    return {"version": 2, "nodes": [
        node("start", "input", fields=[]),
        node("read", "tool", binding="m:read", source="start.message", contracts={"m:read": "old"},
             outputs=[{"name": "score", "path": ["facts", 0, "score"]}]), *consumers],
        "edges": [edge("start", "read"), *(edge("read", item["id"]) for item in consumers)]}


def compare(before, rows=()):
    after = deepcopy(before)
    after["nodes"][1]["data"]["config"]["contracts"]["m:read"] = "new"
    return analyze(before, after, rows)


class ImpactTests(unittest.TestCase):
    def test_mapped_arguments_aliases_and_whole_object(self):
        before = graph(
            node("mapped", "tool", bindings=[{"name": "a", "source": "read.value", "path": "facts[0].score"}]),
            node("named", "tool", arguments={"a": {"source": "read.value", "path": ["price"]},
                                             "b": {"source": "read.value", "path": ["PRIVATE"]}}),
            node("alias", "template", template="{{read.score}}"),
            node("raw", "output", source="read.value"),
            node("other", "tool", arguments={"a": {"source": "read.value", "path": ["unchanged"]}}))
        row = {"binding": "m:read", "nodes": ["read"], "status": "partial", "field_diff": {"changes": [
            {"name": "facts", "side": "output", "before": {}, "after": None},
            {"name": "price", "side": "output", "before": {}, "after": {}},
            {"name": "unchanged", "side": "input", "before": {}, "after": None}]}}
        report = compare(before, [row])
        self.assertFalse(report["incomplete"])
        self.assertNotIn("PRIVATE", str(report))
        causes = {item["node"]: item["causes"][0] for item in report["targets"]}
        self.assertEqual(causes["mapped"]["fields"], [{"name": "facts", "change": "removed"}])
        self.assertEqual(causes["alias"], causes["mapped"])
        self.assertEqual(causes["named"]["fields"], [{"name": "price", "change": "changed"}])
        self.assertTrue(causes["raw"]["whole"])
        self.assertEqual(causes["other"], {"source": "read", "relation": "reference"})
        self.assertNotIn("facts", str(compare(before, [{**row, "status": "denied"}])))

    def test_control_only_and_bound_port_override(self):
        before = graph(node("plain", "template", template="constant"),
                       node("bound", "output", source="start.message"))
        before["edges"][-1]["input"] = "source"
        plain, bound = compare(before)["targets"]
        self.assertEqual(plain["causes"][0]["relation"], "route")
        self.assertEqual(bound["causes"][0]["relation"], "reference")

    def test_branch_nonadjacent_and_indirect(self):
        before = classification()
        after = deepcopy(before)
        after["nodes"][0]["data"]["config"]["fields"][0]["default"] = 7
        targets = {t["node"]: t for t in analyze(before, after, [])["targets"]}
        self.assertFalse(targets["route"]["conditional"])
        self.assertTrue(targets["quote"]["conditional"])
        self.assertEqual(targets["quote"]["causes"][0]["relation"], "reference")
        self.assertEqual(targets["reply"]["causes"][0]["relation"], "indirect")
        self.assertTrue(targets["reply"]["conditional"])

    def test_links_follow_target_edge_order_and_keep_parallel_exits(self):
        before = classification()
        after = deepcopy(before)
        after["nodes"][0]["data"]["config"]["fields"][0]["default"] = 8
        after["edges"][2]["target"] = "quote"
        after["edges"].insert(1, edge("missing", "route", "PRIVATE"))
        after["edges"].append(edge("route", "gone"))
        result = analyze(before, after, [])
        self.assertEqual(result["links"], ["plain", None, "classifier", "classifier",
                                           "plain", "plain", "plain", None])
        self.assertTrue(result["incomplete"])
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("missing", str(result))

    def test_link_categories_do_not_expose_draft_conditions_or_labels(self):
        for kind, config, category in [
            ("branch", {"cases": []}, "branch"),
            ("tool", {"on_error": {"mode": "branch"}}, "error"),
            ("human", {"actions": [{"id": "PRIVATE"}]}, "human"),
            ("forecast", {}, "condition"),
        ]:
            with self.subTest(kind=kind):
                after = {"nodes": [node("start", "input"), node("gate", kind, **config), node("out", "output")],
                         "edges": [edge("start", "gate"), edge("gate", "out", "PRIVATE")]}
                if category == "condition":
                    after["edges"][1]["condition"] = "PRIVATE"
                before = deepcopy(after)
                before["nodes"][1]["data"]["config"]["x"] = True
                result = analyze(before, after, [])
                self.assertEqual(result["links"], ["plain", category])
                self.assertTrue(result["targets"][0]["conditional"])
                self.assertNotIn("PRIVATE", str(result))

    def test_rewire_without_changed_source_retains_current_entry_only(self):
        before = classification()
        after = deepcopy(before)
        after["edges"][-1] = edge("quote", "reply")
        impact = analyze(before, after, [])
        target, = impact["targets"]
        self.assertEqual((target["node"], target["rewired"], target["causes"]), ("reply", True, []))
        self.assertEqual(impact["links"][-1], "plain")
        self.assertEqual(len(impact["links"]), len(after["edges"]))

    def test_replacement_does_not_traverse_deleted_path(self):
        before = graph(node("a", "template", template="a"), node("b", "template", template="b"))
        before["nodes"].append(node("out", "output", source="b.value"))
        before["edges"].append(edge("b", "out"))
        after = deepcopy(before)
        after["nodes"][1]["data"]["config"]["retry"] = 1
        after["edges"][2] = edge("start", "b")
        a, b, out = analyze(before, after, [])["targets"]
        self.assertTrue(b["rewired"])
        self.assertEqual(b["causes"], [])
        self.assertEqual(out["causes"], [{"source": "b", "relation": "reference"}])
        self.assertEqual(a["causes"][0]["source"], "read")

    def test_disabled_prediction_passes_state_but_variable_draft_is_incomplete(self):
        before = graph(node("out", "output", source="read.value"))
        before["nodes"][1]["data"]["enabled"] = False
        after = deepcopy(before)
        after["nodes"][0]["data"]["config"]["extra"] = True
        self.assertEqual(analyze(before, after, []), {"targets": [], "incomplete": True})
        for item in (before, after):
            del item["nodes"][0]["data"]["config"]["fields"]
            item["edges"][1]["condition"] = "tool_ready"
        target, = analyze(before, after, [])["targets"]
        self.assertEqual(target["node"], "out")
        self.assertTrue(target["conditional"])
        self.assertEqual(analyze(before, after, [])["links"], ["plain", "condition"])
        self.assertEqual(target["causes"], [{"source": "start", "relation": "indirect"}])
        self.assertEqual(compare(before)["targets"], [])
        after["nodes"][0] = before["nodes"][0]
        after["nodes"][1]["data"]["enabled"] = True
        self.assertEqual(analyze(after, before, [])["targets"][0]["causes"],
                         [{"source": "read", "relation": "state"}])

    def test_cosmetic_edits_and_default_values(self):
        before = classification()
        after = deepcopy(before)
        after["nodes"][0]["data"].update(label="changed", detail="note", enabled=True, failurePolicy="stop")
        after["nodes"][1]["position"]["x"] += 10
        after["edges"][0].update(id="new", condition="always", input="value")
        self.assertEqual(analyze(before, after, []), {"targets": [], "incomplete": False})

    def test_cycles_dangling_edge_and_invalid_references(self):
        before = graph(node("out", "output", fields=[None]))
        before["edges"].extend([edge("out", "read"), edge("lost", "out")])
        report = compare(before)
        self.assertTrue(report["incomplete"])
        self.assertEqual([t["node"] for t in report["targets"]], ["out"])
        self.assertNotIn("lost", str(report))
