"""Incremental snapshots keep the original owner, cutoff and source boundaries."""
import csv
import importlib.util
import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from stock_predict_mailer import dataset_auth, marketdata
from stock_predict_mailer.bars_audit import audit
from stock_predict_mailer.cli import main
from stock_predict_mailer.core import Config, connect
from stock_predict_mailer.data import FIELDS, import_csv, load_snapshot

CUTOFF = "2026-03-24T15:15:00+08:00"


def bar(day="2026-03-23", **fields):
    return {"date": day, "security_id": "SYN001", "open": 100, "high": 105, "low": 98,
            "close": 102, "volume": 10, "available_at": day + "T18:00:00+08:00", "source": "synthetic", **fields}


class BarsFixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cfg = Config(self.root / "isolated")
        self.other = replace(self.cfg, principal="second")

    def csv(self, name, *rows):
        path = self.root / name
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def cli(self, *args):
        config = self.root / "config.toml"
        config.write_text('workspace = "./isolated"\n', encoding="utf-8")
        with redirect_stdout(io.StringIO()) as stream:
            code = main(["legacy", "--config", str(config), *args])
        return code, json.loads(stream.getvalue())


class QualityGateTests(BarsFixture):
    def test_audit_rejects_ohlc_volume_date_and_provenance_that_cannot_enter_a_snapshot(self):
        broken = [bar(close="NaN"), bar(open="inf"), bar(low=101), bar(high=99), bar(volume=-1),
                  bar(volume="-inf"), bar(source="  "), bar(security_id=" "), bar("2026-03-23junk", available_at=CUTOFF)]
        result = audit(self.cfg, self.csv("bad.csv", bar("2026-03-20"), *broken))
        self.assertFalse(result["ok"])
        self.assertEqual(result["rows"], 1)
        self.assertEqual(result["problems"]["bad_rows"], list(range(1, len(broken) + 1)))
        json.dumps(result, allow_nan=False)

    def test_no_valid_rows_still_reports_the_failed_row(self):
        result = audit(self.cfg, self.csv("bad.csv", bar(close="NaN")))
        self.assertFalse(result["ok"])
        self.assertEqual(result["problems"]["bad_rows"], [0])
        self.assertEqual(result["range"], [])

    def test_duplicate_columns_and_nonfinite_thresholds_are_never_silently_ignored(self):
        path = self.csv("duplicate.csv", bar())
        with self.assertRaises(ValueError):
            audit(self.cfg, path, threshold=float("nan"))
        path.write_text("\n".join(f"{line},{extra}" for line, extra in zip(
            path.read_text(encoding="utf-8").splitlines(), ["close", "101"], strict=True)), encoding="utf-8")
        with self.assertRaises(ValueError):
            audit(self.cfg, path)

    def test_unreadable_audit_outputs_a_safe_cli_error(self):
        code, result = self.cli("bars-audit", str(self.root / "PRIVATE-filename.csv"))
        self.assertEqual(code, 2)
        self.assertEqual(result["error"]["code"], "INVALID_BARS")
        self.assertNotIn("PRIVATE", str(result))


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "需要 research 额外依赖（pyarrow）")
class SnapshotIntegrityTests(BarsFixture):
    def setUp(self):
        super().setUp()
        self.base = import_csv(self.cfg, self.csv("base.csv", bar("2026-03-20")), synthetic=True)["snapshot_id"]
        self.extra = self.csv("next.csv", bar())

    def test_auto_selection_and_explicit_base_never_read_another_principals_snapshot(self):
        self.assertIsNone(marketdata.latest_snapshot(self.other))
        with patch.object(marketdata, "load_snapshot", side_effect=AssertionError("must authorize before opening")):
            with self.assertRaises(ValueError):
                marketdata.update_bars(self.other, [self.extra], base=self.base, cutoff=CUTOFF)
            with self.assertRaises(ValueError):
                marketdata.freshness(self.other, self.base, CUTOFF)
        self.assertEqual(marketdata.update_history(self.other), [])
        result = marketdata.update_bars(self.other, [self.extra], cutoff=CUTOFF)
        self.assertIsNone(result["base_snapshot"])
        self.assertEqual(result["total_rows"], 1)
        self.assertEqual(marketdata.latest_snapshot(self.cfg), self.base)
        self.assertEqual(marketdata.latest_snapshot(self.other), result["snapshot_id"])

    def test_revoked_personal_rights_cannot_create_a_new_grant(self):
        dataset_auth.set_authorization(self.cfg, self.base, personal=False)
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)
        self.assertEqual(marketdata.update_history(self.cfg), [])
        self.assertEqual([item.name for item in (self.cfg.workspace / "snapshots").iterdir()], [self.base])

    def test_revoke_after_loading_blocks_publication(self):
        original = marketdata._stage_snapshot

        def revoke_after_staging(*args, **kwargs):
            original(*args, **kwargs)
            dataset_auth.set_authorization(self.cfg, self.base, personal=False)

        with patch.object(marketdata, "_stage_snapshot", side_effect=revoke_after_staging), self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)
        self.assertEqual(marketdata.update_history(self.cfg), [])
        self.assertEqual([item.name for item in (self.cfg.workspace / "snapshots").iterdir()], [self.base])

    def test_concurrent_retries_publish_a_single_complete_snapshot_and_one_receipt(self):
        def append(_):
            return marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)

        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(append, range(4)))
        self.assertEqual(sum(not result["reused"] for result in results), 1)
        self.assertEqual(len({result["update_id"] for result in results}), 1)
        history, = marketdata.update_history(self.cfg)
        self.assertEqual(history["result_snapshot"], results[0]["snapshot_id"])
        manifest, rows = load_snapshot(self.cfg, history["result_snapshot"])
        self.assertTrue(manifest["synthetic"])
        self.assertEqual(len(rows), 2)
        self.assertEqual({item.name for item in (self.cfg.workspace / "snapshots").iterdir()},
                         {self.base, history["result_snapshot"]})

    def test_failed_publish_rolls_back_permissions_and_history(self):
        with patch.object(Path, "rename", side_effect=OSError("fixture publish failure")), self.assertRaises(OSError):
            marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)
        self.assertEqual(marketdata.update_history(self.cfg), [])
        self.assertEqual([item.name for item in (self.cfg.workspace / "snapshots").iterdir()], [self.base])
        with connect(self.cfg) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM dataset_authorizations").fetchone()[0], 1)
        result = marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)
        self.assertEqual(result["total_rows"], 2)

    def test_cli_rejects_late_bars_and_revoked_base_without_writing_sensitive_input(self):
        late = self.csv("PRIVATE-late.csv", bar("2026-03-25"))
        args = ["--base", self.base, "--cutoff", CUTOFF, "--allow-stale", "--allow-audit-problems"]
        code, result = self.cli("update-bars", str(late), *args)
        self.assertEqual(code, 2)
        self.assertEqual(result["error"]["code"], "INVALID_BARS")
        self.assertIn("截止", result["error"]["message"])
        self.assertNotIn("PRIVATE", str(result))
        dataset_auth.set_authorization(self.cfg, self.base, personal=False)
        code, result = self.cli("update-bars", str(self.extra), *args)
        self.assertEqual(code, 2)
        self.assertIn("授权", result["error"]["message"])
        self.assertNotIn(self.base, str(result))
        self.assertEqual(self.cli("update-history"), (0, []))
        with connect(self.cfg) as con:
            runs = con.execute("SELECT status,error FROM runs WHERE task='update-bars'").fetchall()
        self.assertEqual([tuple(row) for row in runs], [("failed", "UpdateError")] * 2)

    def test_cli_success_preserves_the_owner_and_the_snapshot_markers(self):
        code, result = self.cli("update-bars", str(self.extra), "--cutoff", CUTOFF, "--synthetic")
        self.assertEqual(code, 0)
        self.assertTrue(result["synthetic"])
        self.assertEqual(result["base_snapshot"], self.base)
        self.assertFalse(result["authorization"]["platform_training"])
        code, history = self.cli("update-history")
        self.assertEqual(code, 0)
        self.assertEqual([row["result_snapshot"] for row in history], [result["snapshot_id"]])

    def test_legacy_synthetic_marker_is_preserved_without_automatic_platform_or_replay_rights(self):
        created = marketdata.update_bars(self.cfg, [self.extra], cutoff=CUTOFF)
        self.assertTrue(created["synthetic"])
        manifest, rows = load_snapshot(self.cfg, created["snapshot_id"])
        self.assertTrue(manifest["synthetic"])
        self.assertEqual(len(rows), 2)
        self.assertFalse(created["authorization"]["platform_training"])
        self.assertFalse(created["authorization"]["replay_enabled"])
        self.assertTrue(created["authorization"]["personal_training"])
        self.assertEqual(marketdata.update_bars(self.cfg, [self.extra], cutoff=CUTOFF)["status"], "no_change")
        dataset_auth.set_authorization(self.cfg, created["snapshot_id"], personal=False)
        repeated = marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)
        self.assertFalse(repeated["authorization"]["personal_training"])
        self.assertEqual(len(marketdata.update_history(self.cfg)), 1)

    def test_mixing_data_kinds_is_refused_in_both_directions(self):
        alternate = self.csv("alt.csv", bar(source="fixture-declared-ordinary"))
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [alternate], base=self.base, cutoff=CUTOFF)
        ordinary = import_csv(self.cfg, self.csv("plain.csv", bar("2026-03-20", source="fixture-declared-ordinary")))
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [alternate], base=ordinary["snapshot_id"], cutoff=CUTOFF, synthetic=True)
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [self.extra], base=ordinary["snapshot_id"], cutoff=CUTOFF)
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.other, [self.csv("mixed.csv", bar(), bar("2026-03-20", source="other"))], cutoff=CUTOFF)
        self.assertEqual(marketdata.update_history(self.cfg), [])

    def test_late_and_future_updates_are_refused_even_with_stale_override(self):
        for row in (bar("2026-03-25"), bar("2026-03-24"), bar(available_at="2026-03-24T07:15:01+00:00")):
            path = self.csv("late.csv", row)
            with self.subTest(row=row), self.assertRaises(ValueError):
                marketdata.update_bars(self.cfg, [path], base=self.base, cutoff=CUTOFF, allow_stale=True)
        self.assertEqual(marketdata.update_history(self.cfg), [])
        path = self.csv("exact.csv", bar("2026-03-24", available_at="2026-03-24T07:15:00+00:00"))
        created = marketdata.update_bars(self.cfg, [path], base=self.base, cutoff=CUTOFF)
        self.assertEqual(created["stale_days"], 0)

    def test_historical_freshness_excludes_post_cutoff_rows_and_late_backfills(self):
        path = self.csv("history.csv", bar("2026-03-12"), bar("2026-03-20", available_at="2026-03-24T19:00:00+08:00"),
                        bar("2026-03-24"), bar("2026-03-25"))
        archive = import_csv(self.cfg, path, synthetic=True)["snapshot_id"]
        result = marketdata.freshness(self.cfg, archive, CUTOFF)
        self.assertEqual((result["latest_session"], result["stale_days"], result["status"]),
                         ("2026-03-12", 12, "stale"))
        empty = marketdata.freshness(self.cfg, archive, "2026-03-01T00:00:00+08:00")
        self.assertEqual((empty["status"], empty["latest_session"], empty["stale_days"]), ("unavailable", None, None))
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [self.extra], base=archive, cutoff=CUTOFF)

    def test_manifest_changes_do_not_relabel_a_snapshot(self):
        path = self.cfg.workspace / "snapshots" / self.base / "manifest.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**original, "synthetic": False}), encoding="utf-8")
        with self.assertRaises(ValueError):
            marketdata.update_bars(self.cfg, [self.extra], base=self.base, cutoff=CUTOFF)
        with self.assertRaises(ValueError):
            marketdata.freshness(self.cfg, self.base, CUTOFF)
        self.assertEqual(marketdata.update_history(self.cfg), [])


if __name__ == "__main__":
    unittest.main()
