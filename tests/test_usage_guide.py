"""Guard the in-app guide against changes in the live console and workflow catalog."""
import re
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from stock_predict_mailer.control.workflow import catalog

INDEX = Path(__file__).resolve().parents[1] / "src/stock_predict_mailer/control/web/index.html"


class GuideMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.in_index = False
        self.feed(INDEX.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "nav" and "guide-index" in data.get("class", "").split():
            self.in_index = True
        if self.in_index and tag == "a":
            data["index-link"] = data.get("data-guide-topic")
        self.elements.append(data)

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_index = False

    def values(self, key):
        return [element[key] for element in self.elements if key in element]


class TestUsageGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = GuideMarkup()

    def test_index_and_cross_links_resolve_once(self):
        chapters = self.page.values("data-guide-chapter")
        self.assertEqual(self.page.values("index-link"), chapters)
        self.assertEqual(len(chapters), len(set(chapters)))
        original = {"start", "analysis", "experts", "records", "workflows", "knowledge", "tools",
                    "mail", "settings", "memory", "personalization", "help"}
        self.assertTrue(original.issubset(chapters))
        ids = Counter(self.page.values("id"))
        manual_paths = set()
        for element in self.page.elements:
            if "data-guide-chapter" in element:
                chapter = element["data-guide-chapter"]
            node = element.get("data-guide-node") or element.get("data-guide-variant")
            if node:
                manual_paths.add(f"{chapter}/{node}")
        for element in self.page.elements:
            if "data-guide-chapter" in element:
                self.assertEqual(ids[element["aria-labelledby"]], 1)
            if "data-guide-topic" in element:
                key = element["data-guide-topic"]
                if "/" in key:
                    self.assertIn(key, manual_paths)
                else:
                    self.assertIn(key, chapters)
                self.assertEqual(element["href"], "#overview" if key == "start" else f"#overview/{key}")

    def test_collaboration_chapter_links_to_all_steps_in_standard_mode(self):
        chapter = None
        shortcuts = []
        for element in self.page.elements:
            chapter = element.get("data-guide-chapter", chapter)
            if chapter == "collaboration" and "data-guide-route" in element:
                shortcuts.append((element["data-guide-route"], element.get("data-guide-panel"),
                                  element.get("data-guide-mode")))
        self.assertCountEqual(shortcuts, [
            ("analysis", None, "standard"), ("settings", "roles", None), ("settings", "models", None),
            ("tools", "mcp", None), ("settings", "experts", None),
        ])

    def test_each_executable_node_has_a_single_searchable_entry(self):
        nodes = self.page.values("data-guide-node")
        self.assertCountEqual(nodes, list(catalog()["nodes"]))

    def test_documented_chapter_routes_match_the_guide(self):
        handbook = Path(__file__).resolve().parents[1] / "docs/console-workbench.md"
        guide = handbook.read_text(encoding="utf-8").split("## 使用指引\n", 1)[1].split("\n## ", 1)[0]
        documented = set(re.findall(r"`(#overview(?:/[a-z0-9-]+)?)`", guide))
        chapters = self.page.values("index-link")
        self.assertSetEqual(documented, {"#overview" if key == "start" else f"#overview/{key}" for key in chapters})

    def test_node_manual_covers_triggers_and_both_forms_of_shared_nodes(self):
        library = catalog()
        shared = {key for key, spec in library["nodes"].items() if spec.get("variables") and spec.get("input") != "value"}
        variants = {("variable-" if key == "delivery" else "prediction-") + key for key in shared}
        reviews = {"review-prediction", "review-risk", "review-advice"}
        self.assertCountEqual(self.page.values("data-guide-variant"), [*library["triggers"], *variants, *reviews, "legacy"])
        self.assertIn("nodes", self.page.values("index-link"))
        self.assertEqual(self.page.values("id").count("guide-node-directory"), 1)

    def test_node_help_stays_in_the_console(self):
        for path in ("modules/desktop-workbench.js", "modules/workflow-node-guide.js", "memory.js"):
            with self.subTest(path=path):
                script = (INDEX.parent / path).read_text(encoding="utf-8")
                self.assertNotIn("docs.dify.ai/", script)

    def test_shortcuts_use_real_panels_and_cover_settings(self):
        links = [e for e in self.page.elements if "data-guide-route" in e]
        for route, attribute in (("tools", "data-tools-tab"), ("settings", "data-panel"),
                                 ("personalization", "data-personalization-link"), ("records", "data-record-tab")):
            expected = set(self.page.values(attribute))
            actual = {e["data-guide-panel"] for e in links
                      if e["data-guide-route"] == route and "data-guide-panel" in e}
            self.assertTrue(actual, route)
            self.assertFalse(actual - expected, route)
            if route in {"settings", "personalization", "tools"}:
                self.assertEqual(actual, expected)
