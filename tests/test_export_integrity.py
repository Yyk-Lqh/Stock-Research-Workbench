"""Atomic local exports with an independently selected plugin workspace."""
import csv
import importlib.util
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import test_plugins as fixtures
from stock_predict_mailer.cli import main
from stock_predict_mailer.core import Config
from stock_predict_mailer.data import import_csv
from stock_predict_mailer.plugins import github, registry
from stock_predict_mailer.plugins.builtin.export import FIELDS, DeclarativeExporter
from stock_predict_mailer.plugins.errors import PluginError
from test_plugin_versions import PID, declaration


class ProtectedExportTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)
        self.plugins = self.base / "plugins"
        self.plugins.mkdir()
        self.output = self.base / "export.txt"
        self.output.write_bytes(b"previous good export")
        self.install(action="local", manifest=declaration())

    def install(self, **body):
        preview = github.change(self.plugins, body, apply=False)
        return github.change(self.plugins, {**body, "expected": preview["expected"]}, apply=True)

    def test_cannot_replace_metadata_or_database_sidecars(self):
        for name in ("control.sqlite3", "state.sqlite3-wal", "control-development.key", "market.json",
                     "forecasts/evaluations/receipt.json", "snapshots/input/source.csv", "private-knowledge/source.txt"):
            with self.subTest(name=name):
                target = self.plugins / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"fixture sentinel")
                with self.assertRaises(PluginError):
                    github.export(self.plugins, PID, [], target)
                self.assertEqual(target.read_bytes(), b"fixture sentinel")

    def test_another_manifest_cannot_supply_this_export_or_rollback(self):
        other = declaration(id="different_export", export={"format": "csv"}).encode()
        with sqlite3.connect(self.plugins / "github-plugins.sqlite3") as db:
            db.execute("UPDATE plugins SET manifest=? WHERE id=?", (other, PID))
        db.close()
        with self.assertRaises(PluginError):
            github.export(self.plugins, PID, [], self.output)
        with self.assertRaises(PluginError):
            self.install(action="local", manifest=declaration(label="新版本"))
        self.assertEqual(self.output.read_bytes(), b"previous good export")
        broken, = github.describe(self.plugins)
        self.assertEqual(broken["id"], PID)
        self.assertFalse(broken["available"])
        self.assertTrue(broken["problems"])

    def test_disable_update_or_remove_while_preparing_prevents_publish(self):
        original = DeclarativeExporter.export
        for action in ("disable", "update", "remove"):
            with self.subTest(action=action):
                self.install(action="local", manifest=declaration())
                self.install(action="enable", id=PID)

                def change(plugin, rows, path, *, action=action):
                    result = original(plugin, rows, path)
                    if action == "disable":
                        self.install(action="disable", id=PID)
                    elif action == "update":
                        self.install(action="local", manifest=declaration(export={"format": "csv"}))
                    else:
                        github.remove(self.plugins, PID)
                    return result

                self.output.write_bytes(b"previous good export")
                with patch.object(DeclarativeExporter, "export", change), self.assertRaises(PluginError):
                    github.export(self.plugins, PID, [], self.output)
                self.assertEqual(self.output.read_bytes(), b"previous good export")
                self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["export.txt", "plugins"])

    def test_output_changed_by_a_second_writer_is_preserved(self):
        original = DeclarativeExporter.export

        def replace(plugin, rows, path):
            self.output.write_bytes(b"second result")
            return original(plugin, rows, path)

        with patch.object(DeclarativeExporter, "export", replace), self.assertRaises(PluginError):
            github.export(self.plugins, PID, [], self.output)
        self.assertEqual(self.output.read_bytes(), b"second result")


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "需安装 research 额外依赖")
class SnapshotExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "data"
        self.config = self.base / "private-config.toml"
        self.config.write_text('workspace = "./data"\nprincipal = "owner"\n', encoding="utf-8")
        self.output = self.base / "export.txt"
        self.output.write_bytes(b"old")
        path = self.base / "source.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(fixtures.ExporterTests.ROWS)
        self.snapshot = import_csv(Config(self.root), path, synthetic=True)["snapshot_id"]

    def execute(self, target, *, code=2, options=()):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(["legacy", "--config", str(self.config), "dataset-export", self.snapshot,
                       *options, "--output", str(target)])
        self.assertEqual(rc, code, err.getvalue())
        if rc:
            self.assertNotIn(str(self.base), err.getvalue())
            self.assertNotIn("private-config", err.getvalue())
            self.assertFalse(out.getvalue())
            return json.loads(err.getvalue())["error"]
        return json.loads(out.getvalue())

    def test_owner_record_required_before_export(self):
        self.config.write_text('workspace = "./data"\nprincipal = "other"\n', encoding="utf-8")
        self.assertEqual(self.execute(self.output)["code"], "PERMISSION_DENIED")
        self.assertEqual(self.output.read_bytes(), b"old")

    def test_plugin_workspace_and_data_workspace_are_both_protected(self):
        plugins = self.base / "plugins"
        plugins.mkdir()
        request = {"action": "local", "manifest": declaration()}
        expected = github.change(plugins, request, apply=False)["expected"]
        github.change(plugins, {**request, "expected": expected}, apply=True)
        options = ("--plugin-workspace", str(plugins), "--plugin", PID)
        for folder in (self.root, plugins):
            with self.subTest(folder=folder.name):
                config = folder / "market.json"
                config.write_bytes(b"fixture sentinel")
                self.execute(config, options=options)
                self.assertEqual(config.read_bytes(), b"fixture sentinel")
        done = self.execute(self.output, options=options, code=0)
        self.assertEqual(done["manifest_sha256"], expected["candidate"])
        self.assertEqual(done["path"], str(self.output))
        self.assertTrue(done["synthetic"])
        self.assertEqual(json.loads(self.output.read_bytes()), fixtures.ExporterTests.ROWS)

    def test_snapshot_metadata_mismatch_is_rejected(self):
        path = self.root / "snapshots" / self.snapshot / "manifest.json"
        metadata = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**metadata, "synthetic": False}), encoding="utf-8")
        self.execute(self.output)
        self.assertEqual(self.output.read_bytes(), b"old")

    def test_cli_does_not_clobber_input_config_or_known_internal_files(self):
        for target in (self.root / "snapshots" / self.snapshot / "source.csv", self.config):
            with self.subTest(name=target.name):
                before = target.read_bytes()
                self.execute(target)
                self.assertEqual(target.read_bytes(), before)

    def test_encoding_failure_does_not_truncate_a_previous_export(self):
        def partial(rows, path):
            path.write_bytes(b"truncated")
            raise OSError("private-config")

        with patch.object(registry.exporter("csv"), "export", partial):
            self.execute(self.output)
        self.assertEqual(self.output.read_bytes(), b"old")

    def test_authorization_removal_during_render_blocks_publish(self):
        exporter = registry.exporter("csv")
        render = exporter.export

        def revoke(rows, path):
            result = render(rows, path)
            with sqlite3.connect(self.root / "state.sqlite3") as con:
                con.execute("DELETE FROM dataset_authorizations WHERE owner='owner'")
            con.close()
            return result

        with patch.object(exporter, "export", revoke):
            self.assertEqual(self.execute(self.output)["code"], "PERMISSION_DENIED")
        self.assertEqual(self.output.read_bytes(), b"old")

    def test_receipt_identifies_synthetic_snapshot_and_final_output(self):
        for kind in ("csv", "json", "parquet"):
            with self.subTest(kind=kind):
                done = self.execute(self.output, code=0, options=("--format", kind))
                self.assertEqual(done["snapshot_id"], self.snapshot)
                self.assertTrue(done["synthetic"])
                self.assertEqual(done["path"], str(self.output))
                self.assertEqual(done["rows"], len(fixtures.ExporterTests.ROWS))
                self.assertGreater(self.output.stat().st_size, len(b"old"))
