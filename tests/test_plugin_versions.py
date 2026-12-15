"""只在临时工作区验证声明式插件的生命周期。"""
import csv
import json
import unittest
from unittest.mock import patch

import test_control
from stock_predict_mailer.plugins import github
from stock_predict_mailer.plugins.builtin.export import FIELDS
from stock_predict_mailer.plugins.errors import PluginError

PATH = "/api/plugins/declarations/"
PID = "export_sample"


def declaration(**options):
    return json.dumps({"id": PID, "kind": "exporter", "label": "示例导出", "api_version": 1,
                       "export": {"format": "json"}, **options}, ensure_ascii=False)


class PluginVersionTests(unittest.TestCase):
    setUp = test_control.ConsoleAPITests.setUp
    tearDown = test_control.ConsoleAPITests.tearDown

    def preview(self, **request):
        response = self.client.post(PATH + "preview", json=request)
        self.assertEqual(response.status_code, 200, response.text)
        return {**request, "expected": response.json()["expected"]}

    def apply(self, **request):
        response = self.client.post(PATH + "apply", json=request)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def current(self):
        return next(row for row in self.client.get("/api/plugins").json()["plugins"] if row["id"] == PID)

    def test_local_version_lifecycle_and_real_export(self):
        root = self.server.store.root
        with patch.object(github, "_download", side_effect=AssertionError("禁止联网")):
            first = self.preview(action="local", manifest=declaration())
            self.assertFalse((root / "github-plugins.sqlite3").exists())
            self.assertEqual(self.client.post(PATH + "apply", json=first, headers={"X-CSRF-Token": ""}).status_code, 403)
            self.assertTrue(self.apply(**first)["changed"])
            self.assertEqual(self.current()["source"], "local")
            output = root / "result.txt"
            self.assertEqual(github.export(root, PID, [], output)["format"], "json")
            self.assertEqual(output.read_text(encoding="utf-8"), "[]\n")
            second = self.preview(action="local", manifest=declaration(export={"format": "csv", "bom": True}))
            self.assertEqual(self.current()["capabilities"], ["json"])
            self.apply(**second)
            self.assertEqual(self.current()["previous_sha256"], first["expected"]["candidate"])
            self.assertEqual(self.client.post(PATH + "apply", json=second).status_code, 400)
            self.assertEqual(github.export(root, PID, [], output)["format"], "csv")
            self.assertTrue(output.read_bytes().startswith(b"\xef\xbb\xbfdate,"))
            old = self.preview(action="rollback", id=PID)
            self.apply(**self.preview(action="disable", id=PID))
            self.assertFalse(self.current()["available"])
            with self.assertRaises(PluginError):
                github.export(root, PID, [], output)
            self.assertEqual(self.client.post(PATH + "apply", json=old).status_code, 400)
            self.apply(**self.preview(action="rollback", id=PID))
            self.assertIsNone(self.current()["previous_sha256"])
            self.assertFalse(self.current()["available"])
            self.assertEqual(self.client.post(PATH + "preview", json={"action": "rollback", "id": PID}).status_code, 400)
            self.apply(**self.preview(action="enable", id=PID))
            self.assertEqual(github.export(root, PID, [], output)["manifest_sha256"], first["expected"]["candidate"])
            self.assertEqual(self.client.delete("/api/plugins/github/" + PID).status_code, 200)
            self.assertEqual(github.describe(root), [])

    def test_export_impact_uses_effective_defaults_and_reverses_on_rollback(self):
        def inspect(action, **request):
            payload = {"action": action, **request}
            response = self.client.post(PATH + "preview", json=payload)
            self.assertEqual(response.status_code, 200, response.text)
            preview = response.json()
            applied = self.apply(**payload, expected=preview["expected"])
            self.assertEqual(applied["impact"], preview["impact"])
            return preview["impact"]

        def update(**settings):
            return inspect("local", manifest=declaration(export=settings))

        self.assertEqual(update(format="json"), {"level": "install", "changes": []})
        self.assertEqual(update(format="json", indent=0), {"level": "unchanged", "changes": []})
        self.assertEqual(update(format="json", indent=4),
                         {"level": "layout", "changes": [{"field": "indent", "before": 0, "after": 4}]})
        self.assertEqual(update(format="csv"),
                         {"level": "reader", "changes": [{"field": "format", "before": "json", "after": "csv"}]})
        self.assertEqual(update(format="csv", delimiter=",", bom=False)["level"], "unchanged")
        self.assertEqual(update(format="csv", delimiter="\t", bom=True), {"level": "reader", "changes": [
            {"field": "delimiter", "before": ",", "after": "\t"}, {"field": "bom", "before": False, "after": True}]})
        self.assertEqual(inspect("disable", id=PID)["level"], "disable")
        self.assertEqual(inspect("rollback", id=PID), {"level": "reader", "changes": [
            {"field": "delimiter", "before": "\t", "after": ","}, {"field": "bom", "before": True, "after": False}]})
        self.assertFalse(self.current()["available"])
        self.assertEqual(inspect("enable", id=PID)["level"], "enable")
        self.assertEqual(inspect("enable", id=PID)["level"], "unchanged")

    def test_preview_tracks_real_csv_bytes_and_leaves_old_exports_untouched(self):
        root = self.server.store.root
        old, updated, restored = [root / name for name in ("first.csv", "second.csv", "restored.csv")]
        row = {key: "合成资料" if key == "source" else "0" for key in FIELDS}
        self.apply(**self.preview(action="local", manifest=declaration(export={"format": "csv"})))
        github.export(root, PID, [row], old)
        baseline = old.read_bytes()
        candidate = self.preview(action="local", manifest=declaration(export={"format": "csv", "delimiter": ";", "bom": True}))
        self.assertEqual(self.current()["manifest_sha256"], candidate["expected"]["current"])
        self.apply(**candidate)
        github.export(root, PID, [row], updated)
        self.assertTrue(updated.read_bytes().startswith(b"\xef\xbb\xbfdate;"))
        with updated.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(list(csv.DictReader(stream, delimiter=";")), [row])
        self.apply(**self.preview(action="rollback", id=PID))
        github.export(root, PID, [row], restored)
        self.assertEqual(old.read_bytes(), baseline)
        self.assertEqual(restored.read_bytes(), baseline)

    def test_origin_pin_and_candidate_changed_after_preview(self):
        with patch.object(github, "_download", return_value=declaration().encode()) as download:
            installed = github.install(self.server.store.root, "https://github.com/example/export")
            self.assertEqual(self.client.post(PATH + "preview", json={"action": "local", "manifest": declaration()}).status_code, 400)
            download.return_value = declaration(label="新版").encode()
            candidate = self.preview(action="update", id=PID)
            download.return_value = declaration(label="另一个版本").encode()
            self.assertEqual(self.client.post(PATH + "apply", json=candidate).status_code, 400)
            self.assertEqual(self.current(), installed)
            self.apply(**self.preview(action="update", id=PID))
            self.assertEqual(self.current()["label"], "另一个版本")
            self.assertTrue(all(call.args == ("example/export",) for call in download.call_args_list))
            download.return_value = declaration(id="export_other").encode()
            self.assertEqual(self.client.post(PATH + "preview", json={"action": "update", "id": PID}).status_code, 400)

    def test_refuse_unknown_fields_oversize_and_unpinned_changes(self):
        for manifest in (declaration(api_version=2), declaration(python="main.py"), declaration(id="export_csv"),
                         declaration() + " " * 8192, '{"id":"a","id":"b"}', declaration(export={"format": "json", "path": "x"})):
            with self.subTest(size=len(manifest)):
                self.assertEqual(self.client.post(PATH + "preview", json={"action": "local", "manifest": manifest}).status_code, 400)
        self.assertEqual(self.client.post(PATH + "apply", json={"action": "local", "manifest": declaration()}).status_code, 400)
        self.assertFalse(github.describe(self.server.store.root))
