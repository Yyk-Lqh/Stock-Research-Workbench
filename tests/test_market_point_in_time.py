"""Offline fixtures for ex-dates, missing sessions and input basis declarations."""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from stock_predict_mailer.calendar import (
    action_map,
    adjust_rows,
    certified_sessions,
    import_actions,
    import_calendar,
    market_context,
)
from stock_predict_mailer.contracts import dataset_compatible, prepare_rows, read_contract
from stock_predict_mailer.core import Config, connect
from stock_predict_mailer.data import demo_csv, import_csv, load_snapshot
from stock_predict_mailer.model_registry import train_platform
from stock_predict_mailer.research import feature_rows, label_rows


class MarketPointInTimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = Config(self.root / "state")
        self.contract = read_contract(Path("config/task-demo.json"))
        self.adjusted = {**self.contract, "price_basis": "backward_adjusted"}
        self.days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(36)]
        self.rows = [{
            "date": day, "security_id": symbol, "open": 10, "high": 10, "low": 10, "close": 10,
            "volume": 1, "available_at": day + "T17:00:00+08:00", "source": "synthetic",
        } for day in self.days for symbol in ("SYN000", "SYN001", "SYN002", "SYN003")]
        self.cutoff = self.days[-1] + "T20:00:00+08:00"

    def actions(self, rows=None, source="synthetic"):
        path = self.root / "actions.csv"
        path.write_text("security_id,ex_date,kind,price_factor\n" +
                        (rows or f"SYN001,{self.days[25]},split,0.5\n"), encoding="utf-8")
        return import_actions(self.cfg, path, source)

    def test_import_conflicting_event_is_atomic_and_does_not_rewrite_source(self):
        self.actions()
        self.actions(source="repeat")
        with connect(self.cfg) as con:
            self.assertEqual(con.execute("SELECT source FROM corporate_actions").fetchone()[0], "synthetic")
        with self.assertRaises(ValueError):
            self.actions(f"SYN002,{self.days[22]},split,0.25\nSYN001,{self.days[25]},split,0.25\n")
        self.assertEqual(action_map(self.cfg), {"SYN001": [(self.days[25], 0.5)]})

    def test_action_source_and_ambiguous_calendar_must_be_refused(self):
        with self.assertRaises(ValueError):
            self.actions(source="  ")
        path = self.root / "sessions.csv"
        for header in ("date,date", "date,session"):
            path.write_text(header + "\n2025-01-17,2025-01-18\n", encoding="utf-8")
            with self.subTest(header=header), self.assertRaises(ValueError):
                import_calendar(self.cfg, path, "synthetic")
        self.assertIsNone(certified_sessions(self.cfg, "synthetic"))

    def test_calendar_reports_missing_sessions_without_inventing_holidays(self):
        sessions = [day for day in self.days if day != self.days[16]]
        path = self.root / "sessions.csv"
        path.write_text("session\n" + "\n".join(sessions), encoding="utf-8")
        import_calendar(self.cfg, path, "synthetic")
        rows = [r for r in self.rows if not (r["security_id"] == "SYN001" and r["date"] == self.days[21])]
        features, _ = prepare_rows(rows, self.contract, self.cutoff, sessions=certified_sessions(self.cfg, "synthetic"))
        self.assertEqual({r["security_id"] for r in features}, {"SYN002", "SYN003"})
        self.assertEqual(features[0]["date"], self.days[21])
        with self.assertRaises(ValueError):
            prepare_rows(rows, self.contract, self.cutoff, sessions=[])

    def test_bad_quotes_raise_an_input_error_and_preserve_calendar(self):
        path = self.root / "sessions.csv"
        path.write_text('session\n"2025-01-07\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            import_calendar(self.cfg, path, "synthetic")
        self.assertIsNone(certified_sessions(self.cfg, "synthetic"))

    def test_no_future_action_changes_today_or_a_previous_feature(self):
        plain = prepare_rows(self.rows, self.adjusted, self.cutoff)
        future_actions = {"SYN001": [("2098-01-01", 2.0)]}
        adjusted, meta = adjust_rows(self.rows, future_actions)
        self.assertEqual(adjusted, self.rows)
        self.assertFalse(meta["adjusted"])
        self.assertEqual(prepare_rows(self.rows, self.adjusted, self.cutoff, actions=future_actions), plain)
        actions = {"SYN001": [(self.days[25], 2.0)]}
        features, labels = prepare_rows(self.rows, self.adjusted, self.cutoff, actions=actions)
        prior = [r for r in features if r["date"] < self.days[25]]
        self.assertEqual(prior, [r for r in plain[0] if r["date"] < self.days[25]])
        changed = [r for r in features if r["date"] == self.days[25] and r["security_id"] == "SYN001"]
        self.assertEqual(changed[0]["x"][0], -.5)
        label = next(r for r in labels if r["date"] == self.days[20] and r["security_id"] == "SYN001")
        self.assertEqual(label["gross_return"], -.5)
        self.assertEqual(self.rows[1]["close"], 10)

    def test_matching_adjusted_snapshot_is_never_adjusted_twice(self):
        self.actions()
        for basis in ("backward_adjusted", "forward_adjusted", "total_return"):
            with self.subTest(basis=basis):
                contract = {**self.contract, "price_basis": basis}
                manifest = {"synthetic": True, "provenance": {"price_basis": basis}}
                dataset_compatible(manifest, contract)
                sessions, actions = market_context(self.cfg, contract, manifest)
                self.assertIsNone(actions)
                self.assertIsNone(sessions)
                _, labels = prepare_rows(self.rows, contract, self.cutoff, actions=actions)
                self.assertEqual({r["gross_return"] for r in labels}, {0.0})

    def test_adjustment_requires_a_known_basis_and_applicable_source(self):
        raw = {"synthetic": True, "provenance": {"price_basis": "unadjusted"}}
        with self.assertRaises(ValueError):
            market_context(self.cfg, self.adjusted, raw)
        self.actions()
        _, actions = market_context(self.cfg, self.adjusted, raw)
        self.assertEqual(actions["SYN001"], [(self.days[25], .5)])
        dataset_compatible(raw, self.adjusted, actions=actions)
        for basis in ("forward_adjusted", "total_return"):
            with self.subTest(basis=basis), self.assertRaises(ValueError):
                market_context(self.cfg, {**self.contract, "price_basis": basis}, raw)
        real = {"synthetic": False, "provenance": {"price_basis": "unknown"}}
        with self.assertRaises(ValueError):
            market_context(self.cfg, {**self.adjusted, "market": "CN"}, real)

    def test_unrelated_actions_cannot_justify_unsupported_conversion(self):
        self.actions(f"OTHER,{self.days[25]},split,0.5\n")
        raw = {"synthetic": True, "provenance": {"price_basis": "unadjusted"}}
        with self.assertRaises(ValueError):
            market_context(self.cfg, self.adjusted, raw)
        with self.assertRaises(ValueError):
            dataset_compatible({"synthetic": "false"}, self.contract)

    def test_training_an_adjusted_snapshot_is_unchanged_after_an_action_import(self):
        path = demo_csv(self.root / "adjusted.csv", 100, 6)
        snapshot = import_csv(self.cfg, path, synthetic=True, provenance={
            "price_basis": "backward_adjusted", "volume_unit": "shares"})["snapshot_id"]
        _, bars = load_snapshot(self.cfg, snapshot)
        day = bars[len(bars)//2]["date"]
        cutoff = bars[-1]["date"] + "T20:00:00+08:00"
        first = train_platform(self.cfg, snapshot, self.adjusted, cutoff, confirm_platform_data=True)
        self.actions(f"SYN001,{day},split,0.5\n")
        second = train_platform(self.cfg, snapshot, self.adjusted, cutoff, confirm_platform_data=True)
        self.assertGreater(first["training_rows"], 300)
        self.assertEqual(first["artifact_sha256"], second["artifact_sha256"])
        raw = import_csv(self.cfg, path, synthetic=True, provenance={
            "price_basis": "unadjusted", "volume_unit": "shares"})["snapshot_id"]
        processed = train_platform(self.cfg, raw, self.adjusted, cutoff, confirm_platform_data=True)
        self.assertNotEqual(processed["artifact_sha256"], first["artifact_sha256"])

    def test_zero_volume_and_suspended_rows_cannot_create_features_or_execution_labels(self):
        for status in ({"volume": 0}, {"suspended": True}):
            with self.subTest(status=status):
                rows = [{**row, **status} if row["date"] == self.days[21] and row["security_id"] == "SYN001"
                        else row for row in self.rows]
                features, labels = prepare_rows(rows, self.contract, self.cutoff)
                self.assertEqual([row["date"] for row in features if row["security_id"] == "SYN001"], [self.days[20]])
                self.assertNotIn("SYN001", {row["security_id"] for row in labels})
                legacy = feature_rows(rows, self.cfg)
                self.assertEqual([row["date"] for row in legacy if row["security_id"] == "SYN001"], [self.days[20]])
                self.assertNotIn("SYN001", {row["security_id"] for row in label_rows(rows, legacy, 5)})

    def test_gap_in_legacy_research_never_becomes_a_one_session_return(self):
        rows = [r for r in self.rows if r["date"] != self.days[17] or r["security_id"] != "SYN001"]
        result = feature_rows(rows, self.cfg)
        self.assertNotIn("SYN001", {r["security_id"] for r in result})
        self.assertIn("SYN002", {r["security_id"] for r in result})

    def test_feature_cutoff_does_not_include_a_late_benchmark_as_a_known_session(self):
        rows = [dict(r) for r in self.rows]
        for row in rows:
            if row["security_id"] == "SYN000" and row["date"] == self.days[24]:
                row["available_at"] = self.days[25] + "T18:00:00+08:00"
        features, _ = prepare_rows(rows, self.contract, self.cutoff)
        self.assertNotIn(self.days[24], {r["date"] for r in features})
        certified, _ = prepare_rows(rows, self.contract, self.cutoff, sessions=self.days)
        self.assertIn(self.days[24], {r["date"] for r in certified})
