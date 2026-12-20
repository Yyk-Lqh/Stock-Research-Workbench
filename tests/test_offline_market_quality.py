"""Synthetic daily-bar and stock catalog fixtures. No network or configured workspace."""
import csv
import hashlib
import importlib.util
import math
import statistics
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from stock_predict_mailer import dataset_auth
from stock_predict_mailer.bars_audit import audit, csv_rows
from stock_predict_mailer.bars_fetch import SHANGHAI, FetchError, collect, parse_symbols, read_symbols, run
from stock_predict_mailer.calendar import action_map, import_actions, market_context
from stock_predict_mailer.contracts import draft_contract, prepare_rows, validate_contract
from stock_predict_mailer.core import Config, connect
from stock_predict_mailer.data import FIELDS, import_csv, load_snapshot, validate_rows
from stock_predict_mailer.marketdata import UpdateError, update_bars, update_history
from stock_predict_mailer.research import feature_rows, label_rows

FIRST = date(2026, 11, 16)
LAST = date(2026, 11, 20)
NOW = datetime(2026, 11, 20, 15, 10, tzinfo=SHANGHAI)
SYMBOLS = ("sh.600519", "sz.000001")


def quote(**updates):
    return dict({"at": LAST.isoformat(), "open": 11., "close": 10., "low": 9., "high": 12., "volume": 100},
                **updates)


def daily(day, symbol=SYMBOLS[0], **updates):
    return dict({"date": day, "security_id": symbol, "source": "sample", "available_at": day + "T18:00:00+08:00",
                 "open": 10., "close": 10., "high": 11., "low": 9., "volume": 100}, **updates)


class LocalFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = Config(self.root)
        self.path = self.root / "sample.csv"

    def write(self, rows):
        with self.path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return self.path


class CollectionTests(LocalFiles):
    def test_exchange_on_quoted_csv_disambiguates_same_digits(self):
        self.path.write_text('股票名称,股票代码,交易所\n"样本,指数",000001,SH\n样本股,000001,SZ\n', encoding="utf-8-sig")
        self.assertEqual(read_symbols(self.path), ("sh.000001", "sz.000001"))
        self.path.write_text('code\n"600519.SH"\nSH600519\n000001\n', encoding="utf-8")
        self.assertEqual(read_symbols(self.path), SYMBOLS)
        self.path.write_text("股票代码,市场\n600519,沪深A股\n000001,CN\n", encoding="utf-8")
        self.assertEqual(read_symbols(self.path), SYMBOLS)
        self.assertEqual(parse_symbols("sh.000001,sz.000001,sz.399001,sh.510300"),
                         ("sh.000001", "sz.000001", "sz.399001", "sh.510300"))

    def test_malformed_pool_and_non_ascii_codes_are_rejected(self):
        for text in ("code,exchange\nsh.600519,SZ\n", "code,code\n000001,600519\n",
                     "股票代码,name\n000001,sample,extra\n", 'code,name\n000001,"bad\n'):
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(FetchError):
                read_symbols(self.path)
        with self.assertRaises(FetchError):
            parse_symbols("sh.６００５１９")

    def test_each_response_is_timestamped_after_receipt_and_range_spans_all_symbols(self):
        received = []

        def fetch(symbol, *_):
            received.append(NOW + timedelta(seconds=len(received)))
            return [quote(at=(LAST if symbol == "sh600519" else FIRST).isoformat(),
                          symbol=symbol, adjustment="none")]

        def clock():
            return received[-1] if received else NOW - timedelta(hours=1)

        rows, info = collect(SYMBOLS, FIRST, LAST, clock=clock, fetch=fetch)
        self.assertEqual([r["available_at"] for r in rows], [t.isoformat() for t in received])
        self.assertEqual(info["fetched_at"], received[-1].isoformat())
        self.assertEqual((info["first_date"], info["last_date"]), (FIRST.isoformat(), LAST.isoformat()))
        self.assertEqual({r["source"] for r in validate_rows(rows)}, {"market_eastmoney"})
        self.assertEqual(info["received_at"], dict(zip(SYMBOLS, [t.isoformat() for t in received], strict=True)))
        self.assertTrue(info["adapter_override"])
        self.assertEqual(info["rows_without_declared_identity"], {})

    def test_lazy_source_and_partial_identity_are_recorded_without_claiming_market_verification(self):
        done = []

        def fetch(*_):
            yield quote(at="2026-11-16", symbol="600519.SH")
            yield quote(at="2026-11-17", code="600519")
            yield quote(at="2026-11-18", code="600519", market=1)
            yield quote(at="2026-11-19")
            done.append(True)

        rows, info = collect(SYMBOLS[:1], FIRST, LAST, fetch=fetch,
                             clock=lambda: NOW if done else NOW - timedelta(hours=1))
        self.assertEqual({r["available_at"] for r in rows}, {NOW.isoformat()})
        self.assertEqual(info["rows_without_declared_identity"], {SYMBOLS[0]: 2})

    def test_close_is_shanghai_local_and_tomorrow_is_never_a_daily_bar(self):
        rows, _ = collect(SYMBOLS[:1], FIRST, LAST, clock=lambda: NOW.astimezone(timezone.utc), fetch=lambda *_: [quote()])
        self.assertEqual(rows[0]["available_at"], NOW.isoformat())
        for backfill in (True, False):
            with self.subTest(backfill=backfill), self.assertRaises(FetchError):
                collect(SYMBOLS[:1], FIRST, LAST, assume_session_close=backfill,
                        clock=lambda: NOW - timedelta(days=1), fetch=lambda *_: [quote()])

    def test_backfill_convention_cannot_predate_declared_availability(self):
        declared = "2026-11-17T09:00:00+08:00"
        rows, _ = collect(SYMBOLS[:1], FIRST, LAST, assume_session_close=True, clock=lambda: NOW,
                          fetch=lambda *_: [quote(at=FIRST.isoformat(), available_at=declared)])
        self.assertEqual(rows[0]["available_at"], declared)
        with self.assertRaises(FetchError):
            collect(SYMBOLS[:1], FIRST, LAST, clock=lambda: NOW,
                    fetch=lambda *_: [quote(available_at="2026-11-20T16:00:00+08:00")])

    def test_invalid_numbers_dates_and_provider_declarations_do_not_replace_a_good_file(self):
        self.path.write_bytes(b"previous")
        for change in ({"at": "2026-11-20bad"}, {"high": math.inf}, {"close": math.nan}, {"volume": True},
                       {"volume": -1}, {"volume": 1e308}, {"low": 0}, {"open": "broken"}, {"at": None},
                       {"symbol": "sz000001"}, {"security_id": "600519.SZ"}, {"code": "000001"},
                       {"adjustment": "qfq"}, {"price_basis": "forward_adjusted"}, {"volume_unit": "shares"},
                       {"source": "unrelated"}, {"exchange": "sz"}, {"market": 0}, {"fqt": 1},
                       {"synthetic": True}, {"synthetic": "false"}):
            with self.subTest(change=change), self.assertRaises(FetchError):
                run(SYMBOLS[:1], FIRST, LAST, self.path, clock=lambda: NOW,
                    fetch=lambda *_, change=change: [quote(**change)])
            self.assertEqual(self.path.read_bytes(), b"previous")
            self.assertFalse(Path(str(self.path) + ".provenance.json").exists())

    def test_duplicate_days_discard_one_whole_symbol_in_skip_mode(self):
        def fetch(symbol, *_):
            return [quote()] * (2 if symbol == "sh600519" else 1)

        info = run(SYMBOLS, FIRST, LAST, self.path, clock=lambda: NOW, on_error="skip", fetch=fetch)
        self.assertFalse(info["ok"])
        self.assertEqual(info["failed"][0]["symbol"], SYMBOLS[0])
        rows = csv_rows(self.path.read_bytes())
        self.assertEqual([row["security_id"] for row in rows], [SYMBOLS[1]])
        self.assertEqual(info["csv_sha256"], hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_direct_collection_validates_symbol_sequence_and_timeout_before_fetch(self):
        fetch = Mock(return_value=[quote()])
        for ids, timeout in ((("bad",), 1), ((SYMBOLS[0],) * 2, 1), (SYMBOLS, math.nan), (SYMBOLS, 0)):
            with self.subTest(ids=ids, timeout=timeout), self.assertRaises(FetchError):
                collect(ids, FIRST, LAST, clock=lambda: NOW, timeout=timeout, fetch=fetch)
        fetch.assert_not_called()


class DailyQualityTests(LocalFiles):
    def test_alias_duplicates_and_invalid_scalars_cannot_enter_a_snapshot(self):
        base = daily("2026-11-16")
        for update in ({"security_id": "600519.SH"}, {"security_id": "SH600519"},
                       {"security_id": " "}, {"source": "  "}, {"volume": True}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_rows([base, dict(base, **update)] if update.get("security_id", "").strip()
                              else [dict(base, **update)])
        for symbol in ("sh.000001", "sz.000001", "bj.830001", "demo", "ABC.X"):
            self.assertEqual(validate_rows([daily("2026-11-16", symbol)])[0]["security_id"], symbol)
        report = audit(self.cfg, self.write([base, dict(base, security_id="600519.SH")]))
        self.assertFalse(report["ok"])
        self.assertEqual(report["problems"]["duplicates"], [{"security_id": SYMBOLS[0], "date": "2026-11-16", "count": 2}])

    def test_malformed_csv_rows_cannot_silently_drop_cells(self):
        raw = self.write([daily("2026-11-16")]).read_bytes().rstrip()
        for data in (raw + b",extra\n", raw[:-6] + b'"unterminated\n'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                csv_rows(data)

    def test_report_preserves_problem_totals_beyond_sample_limit(self):
        days = [(FIRST + timedelta(days=i)).isoformat() for i in range(5)]
        panel = [daily(day, "sh.000001", volume=0) for day in days]
        panel += [daily(days[0], s, volume=0) for s in SYMBOLS]
        panel += [daily(days[-1], s, source="another") for s in SYMBOLS]
        summary = audit(self.cfg, self.write(panel), limit=1)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["quality_status"], "warning")
        self.assertEqual(summary["problem_counts"]["missing_sessions"], 6)
        self.assertEqual(summary["problem_counts"]["zero_volume"], 2)
        self.assertEqual(summary["problem_counts"]["mixed_sources"], 2)
        for issue in ("missing_sessions", "zero_volume", "mixed_sources"):
            self.assertEqual(len(summary["problems"][issue]), 1)
            self.assertIn(issue, summary["truncated"])
        self.assertEqual(summary["problems"]["missing_sessions"], {SYMBOLS[0]: [days[1]]})

    def test_invalid_rows_cannot_hide_behind_sample_limit(self):
        panel = [daily("2026-11-16", volume=-1) for _ in range(3)]
        summary = audit(self.cfg, self.write(panel), limit=1)
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["quality_status"], "error")
        self.assertEqual(summary["problem_counts"]["bad_rows"], 3)
        self.assertEqual(summary["problems"]["bad_rows"], [0])
        self.assertIn("bad_rows", summary["truncated"])

    def test_multisession_gap_does_not_count_as_a_single_day_move(self):
        rows = [daily("2026-11-16"), daily("2026-11-17", SYMBOLS[1]),
                daily("2026-11-18", close=14, high=15)]
        report = audit(self.cfg, self.write(rows))
        self.assertEqual(report["large_moves"], [])
        self.assertEqual(report["problem_counts"]["missing_sessions"], 1)
        self.assertEqual(report["problem_counts"]["large_moves"], 0)


class BenchmarkTests(LocalFiles):
    def setUp(self):
        super().setUp()
        self.benchmark = "sh.000001"
        self.ids = (self.benchmark, *SYMBOLS, "sz.300750")
        self.days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(28)]
        self.cutoff = self.days[-1] + "T20:00:00+08:00"
        self.rows = []
        for i, day in enumerate(self.days):
            for j, symbol in enumerate(self.ids):
                level = 50 + (j + 1) * i
                self.rows.append(daily(day, symbol, low=level - 1, open=level, high=level + 2, close=level + 1,
                                       volume=0 if symbol == self.benchmark else (i + 1) * 100))
        self.contract = draft_contract(self.rows, self.benchmark)

    def test_benchmark_and_peers_use_explicit_exchange_identity(self):
        for overlap in ("000001.SH", "SH000001", "600519.SH", "SZ000001"):
            with self.subTest(overlap=overlap), self.assertRaises(ValueError):
                validate_contract({**self.contract, "universe": [*self.contract["universe"], overlap]})
        self.assertEqual(validate_contract(self.contract), self.contract)
        ids = ["bj.830001", "Alpha", "A", "a", "000001"]
        self.assertEqual(validate_contract({**self.contract, "universe": ids})["universe"], sorted(ids))
        self.assertEqual(draft_contract(self.rows, "000001.SH"), self.contract)
        alias_rows = [{**r, "security_id": "SH000001"} if r["security_id"] == self.benchmark else r for r in self.rows]
        self.assertEqual(prepare_rows(alias_rows, self.contract, self.cutoff), prepare_rows(self.rows, self.contract, self.cutoff))

    def test_missing_benchmark_does_not_compress_a_known_peer_session(self):
        rows = [r for r in self.rows if (r["security_id"], r["date"]) != (self.benchmark, self.days[18])]
        features, labels = prepare_rows(rows, self.contract, self.cutoff)
        self.assertFalse(features)
        self.assertFalse(labels)
        certified, _ = prepare_rows(rows, self.contract, self.cutoff, sessions=self.days)
        self.assertTrue(certified)
        self.assertEqual(certified[0]["date"], self.days[20])

    def test_one_missing_benchmark_endpoint_cannot_shift_the_execution_horizon(self):
        rows = [r for r in self.rows if (r["security_id"], r["date"]) != (self.benchmark, self.days[21])]
        features, labels = prepare_rows(rows, self.contract, self.cutoff)
        self.assertTrue(features)
        self.assertFalse([r for r in labels if r["date"] == self.days[20]])

    def test_unrelated_uploaded_days_do_not_modify_the_local_contract(self):
        rows = [r for r in self.rows if r["date"] != self.days[18]]
        expected = prepare_rows(rows, self.contract, self.cutoff)
        self.assertTrue(expected[0])
        self.assertEqual(prepare_rows([*rows, daily(self.days[18], "OTHER")], self.contract, self.cutoff), expected)

    def test_alias_actions_apply_once_to_equities_and_benchmark_and_never_to_adjusted_data(self):
        adjusted = {**self.contract, "price_basis": "backward_adjusted"}
        raw = {"provenance": {"price_basis": "unadjusted"}}
        gap = self.days[25]
        self.path.write_text("security_id,ex_date,kind,price_factor\n"
                             f"600519.SH,{gap},split,0.5\n"
                             f"sz.000001,{gap},split,0.5\n"
                             f"000001.SH,{gap},split,0.8\n"
                             f"SH000001,{gap},split,0.8\n", encoding="utf-8")
        import_actions(self.cfg, self.path, source="synthetic")
        sessions, factors = market_context(self.cfg, adjusted, raw)
        self.assertIsNone(sessions)
        self.assertEqual(factors, {SYMBOLS[0]: [(gap, .5)], SYMBOLS[1]: [(gap, .5)], self.benchmark: [(gap, .8)]})
        _, labels = prepare_rows(self.rows, adjusted, self.cutoff, actions=factors)
        label, = [r for r in labels if r["date"] == self.days[20] and r["security_id"] == SYMBOLS[0]]
        self.assertAlmostEqual(label["gross_return"], 102 / (92 * .5) - 1)
        self.assertAlmostEqual(label["benchmark_return"], 76 / (71 * .8) - 1)
        self.assertEqual(market_context(self.cfg, adjusted, {"provenance": {"price_basis": "backward_adjusted"}}),
                         (None, None))
        self.assertEqual(set(action_map(self.cfg)), {"600519.SH", "sz.000001", "000001.SH", "SH000001"})

    def test_conflicting_alias_factors_refuse_conversion_without_changing_the_original_events(self):
        adjusted = {**self.contract, "price_basis": "backward_adjusted"}
        gap = self.days[25]
        self.path.write_text("security_id,ex_date,kind,price_factor\n"
                             f"600519.SH,{gap},split,0.5\n"
                             f"sh.600519,{gap},split,0.4\n", encoding="utf-8")
        import_actions(self.cfg, self.path, source="synthetic")
        with self.assertRaisesRegex(ValueError, "冲突"):
            market_context(self.cfg, adjusted, {"provenance": {"price_basis": "unadjusted"}})
        self.assertEqual(len(action_map(self.cfg)), 2)

    def test_different_actions_sharing_an_ex_date_are_kept_across_aliases(self):
        gap = self.days[25]
        self.path.write_text("security_id,ex_date,kind,price_factor\n"
                             f"600519.SH,{gap},split,0.5\n"
                             f"sh.600519,{gap},cash_dividend,0.9\n", encoding="utf-8")
        import_actions(self.cfg, self.path, source="synthetic")
        _, actions = market_context(self.cfg, {**self.contract, "price_basis": "backward_adjusted"},
                                    {"provenance": {"price_basis": "unadjusted"}})
        self.assertEqual(actions, {SYMBOLS[0]: [(gap, .9), (gap, .5)]})

    def test_foreign_nontrading_unavailable_and_dirty_peers_cannot_insert_a_session(self):
        gap = self.days[18]
        rows = [r for r in self.rows if r["date"] != gap]
        peers = [*self.contract["universe"], "HK.099999", "bj.830001"]
        contract = {**self.contract, "universe": peers}
        baseline = prepare_rows(rows, contract, self.cutoff)
        self.assertTrue(baseline[0])
        invalid = [daily(gap, "HK.099999"), daily(gap, "bj.830001"), daily(gap, volume=0),
                   daily(gap, volume=math.inf), daily(gap, volume=True), daily(gap, suspended=True),
                   daily(gap, market="HK"), daily(gap, exchange="SZ"), daily(gap, source=" Synthetic "),
                   daily(gap, high=8), daily(gap, source=""), daily(gap, available_at=gap + "T09:00:00+08:00"),
                   daily(gap, available_at=gap + "T20:01:00+08:00")]
        for candidate in invalid:
            with self.subTest(candidate=candidate):
                self.assertEqual(prepare_rows([*rows, candidate], contract, self.cutoff), baseline)
        self.assertNotEqual(prepare_rows([*rows, daily(gap, "sz.000001")], contract, self.cutoff), baseline)

    def test_weekend_and_other_contract_market_do_not_infer_a_mainland_session(self):
        for day, market in ((self.days[17], "CN"), (self.days[18], "custom")):
            contract = {**self.contract, "market": market}
            rows = [r for r in self.rows if r["date"] != day]
            before = prepare_rows(rows, contract, self.cutoff)
            self.assertTrue(before[0])
            self.assertEqual(prepare_rows([*rows, daily(day)], contract, self.cutoff), before)

    def test_equity_benchmark_needs_an_executable_open_even_when_indices_have_no_volume(self):
        _, labels = prepare_rows(self.rows, self.contract, self.cutoff)
        self.assertTrue(labels)
        rows = [{**r, "security_id": "sh.601001"} if r["security_id"] == self.benchmark else r for r in self.rows]
        equity = draft_contract(rows, "sh.601001")
        rows[0]["volume"] = 100
        features, labels = prepare_rows(rows, equity, self.cutoff, sessions=self.days)
        self.assertTrue(features)
        self.assertFalse(labels)

    def test_technical_indicators_and_excess_match_independent_scalar_formulas(self):
        features, labels = prepare_rows(self.rows, self.contract, self.cutoff)
        legacy = feature_rows(self.rows, self.cfg)
        stock = SYMBOLS[0]
        first, = [f for f in features if f["security_id"] == stock and f["date"] == self.days[20]]
        self.assertIn(first, legacy)
        prices = [51 + 2 * i for i in range(21)]
        returns = [math.log(b / a) for a, b in zip(prices[:-1], prices[1:], strict=True)]
        expected = [prices[-1] / prices[i] - 1 for i in (19, 15, 0)] + [statistics.pstdev(returns), 2100 / 1050]
        for actual, reference in zip(first["x"], expected, strict=True):
            self.assertAlmostEqual(actual, reference, places=13)
        label, = [f for f in labels if f["security_id"] == stock and f["date"] == self.days[20]]
        self.assertEqual((label["entry_date"], label["label_end"]), (self.days[21], self.days[26]))
        self.assertAlmostEqual(label["gross_return"], 102 / 92 - 1)
        self.assertAlmostEqual(label["benchmark_return"], 76 / 71 - 1)
        self.assertAlmostEqual(label["y"], 102 / 92 - 76 / 71)

    def test_ambiguous_daily_rows_are_not_last_write_wins(self):
        conflict = {**self.rows[0], "open": 51}
        with self.assertRaises(ValueError):
            prepare_rows([*self.rows, conflict], self.contract, self.cutoff)

    def test_nonfinite_features_and_execution_returns_fail_before_model_training(self):
        for field, start, end in (("close", 0, 20), ("open", 21, 26)):
            rows = [dict(row) for row in self.rows]
            for row in rows:
                if row["security_id"] == SYMBOLS[0] and row["date"] in (self.days[start], self.days[end]):
                    row[field] = 1e-308 if row["date"] == self.days[start] else 1e308
                    row["low"], row["high"] = 1e-308, 1e308
            with self.subTest(field=field, chain="contract"), self.assertRaises(ValueError):
                prepare_rows(rows, self.contract, self.cutoff)
            with self.subTest(field=field, chain="legacy"), self.assertRaises(ValueError):
                label_rows(rows, feature_rows(rows, self.cfg), 5)


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "需要 research 额外依赖")
class IncrementalIdentityTests(LocalFiles):
    cutoff = "2026-11-20T20:00:00+08:00"

    def update(self, *paths, base=None):
        return update_bars(self.cfg, list(paths), base=base, cutoff=self.cutoff, synthetic=True, market="synthetic")

    def test_two_files_cannot_insert_the_same_ticker_and_day_twice(self):
        self.assertIsNone(dataset_auth.record(self.cfg, "0" * 64))
        second = self.root / "second.csv"
        second.write_bytes(self.write([daily("2026-11-20", "600519.SH", close=11)]).read_bytes())
        self.write([daily("2026-11-20")])
        with self.assertRaisesRegex(UpdateError, "more than one file"):
            self.update(self.path, second)
        self.assertEqual(update_history(self.cfg), [])

    def test_first_update_finishes_legacy_replay_migration_before_publication(self):
        legacy = "1" * 64
        with connect(self.cfg) as con:
            con.execute("""CREATE TABLE dataset_authorizations (
                snapshot_id TEXT NOT NULL, owner TEXT NOT NULL,
                personal_training INTEGER NOT NULL, platform_training INTEGER NOT NULL,
                note TEXT NOT NULL DEFAULT '', recorded_at TEXT NOT NULL, PRIMARY KEY (snapshot_id, owner))""")
            con.execute("INSERT INTO dataset_authorizations VALUES (?, ?, 1, 1, '', ?)",
                        (legacy, self.cfg.principal, self.cutoff))
        first = self.update(self.write([daily("2026-11-20")]))
        self.assertEqual(first["status"], "created")
        self.assertEqual(dataset_auth.record(self.cfg, legacy)["replay_enabled"], 1)
        self.assertEqual(first["authorization"]["platform_training"], 0)
        self.assertEqual(first["authorization"]["replay_enabled"], 0)
        self.assertEqual(len(update_history(self.cfg)), 1)

    def test_first_publication_failure_rolls_back_both_grant_and_history_and_can_retry(self):
        path = self.write([daily("2026-11-20")])
        with patch.object(Path, "rename", side_effect=OSError("synthetic rename failure")) as attempt:
            with self.assertRaisesRegex(OSError, "synthetic rename failure"):
                self.update(path)
        attempt.assert_called_once()
        self.assertEqual(list((self.cfg.workspace / "snapshots").iterdir()), [])
        self.assertEqual(update_history(self.cfg), [])
        with connect(self.cfg) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM dataset_authorizations").fetchone()[0], 0)
        self.assertEqual(self.update(path)["status"], "created")
        self.assertEqual(len(update_history(self.cfg)), 1)

    def test_restatement_and_no_change_work_across_aliases_without_resorting_stored_ids(self):
        self.write([daily("2026-11-20", symbol) for symbol in ("sh.600519", "000001.SZ", "sh.000001")])
        snapshot = self.update(self.path)["snapshot_id"]
        original = load_snapshot(self.cfg, snapshot)
        self.assertEqual([r["security_id"] for r in original[1]], ["000001.SZ", "sh.000001", "sh.600519"])
        self.write([daily("2026-11-20", "SH600519")])
        self.assertEqual(self.update(self.path, base=snapshot)["status"], "no_change")
        self.write([daily("2026-11-20", "600519.SH", close=11)])
        with self.assertRaisesRegex(UpdateError, "conflict"):
            self.update(self.path, base=snapshot)
        self.assertEqual(load_snapshot(self.cfg, snapshot), original)
        self.assertEqual(len(update_history(self.cfg)), 1)

    def test_ambiguous_legacy_base_remains_readable_and_cannot_be_extended(self):
        self.write([daily("2026-11-19", symbol) for symbol in ("sh.600519", "600519.SH")])
        with patch("stock_predict_mailer.data.security_key", side_effect=lambda key: key):
            legacy = import_csv(self.cfg, self.path, synthetic=True)["snapshot_id"]
        self.write([daily("2026-11-20")])
        with self.assertRaises(UpdateError):
            self.update(self.path, base=legacy)
        self.assertEqual(len(load_snapshot(self.cfg, legacy)[1]), 2)


@unittest.skipUnless(importlib.util.find_spec("requests"), "需要 crawler 额外依赖")
class CatalogTests(LocalFiles):
    def setUp(self):
        super().setUp()
        from mcp_server import catalog_crawler

        self.catalog = catalog_crawler
        self.cache = self.root / "cache.json"
        for key, path in (("OUTPUT_FILE", self.path), ("CACHE_FILE", self.cache)):
            ctx = patch.object(self.catalog, key, str(path))
            ctx.start()
            self.addCleanup(ctx.stop)
        self.sample = {"f12": "600519", "f13": 1, "f14": "离线样本", "f2": 1000, "f15": 1100, "f16": 900,
                       "f17": 950, "f18": 890, "f5": 100}

    def collect(self, *pages, total):
        replies = []
        for rows in pages:
            response = Mock()
            response.json.return_value = {"data": {"total": total, "diff": rows}}
            replies.append(response)
        with patch.object(self.catalog.requests, "Session") as session, patch.object(self.catalog, "pause"):
            session.return_value.__enter__.return_value.get.side_effect = replies
            return self.catalog.crawl_catalog(force_refresh=True)

    def test_cross_market_and_impossible_ohlc_do_not_replace_catalog(self):
        self.path.write_bytes(b"previous")
        self.cache.write_bytes(b"previous-cache")
        for update in ({"f13": 0}, {"f13": True}, {"f12": "000001"}, {"f2": 1300}, {"f17": 850}):
            with self.subTest(update=update), self.assertRaises(self.catalog.DataQualityError):
                self.collect([dict(self.sample, **update)], total=1)
            self.assertEqual(self.path.read_bytes(), b"previous")
            self.assertEqual(self.cache.read_bytes(), b"previous-cache")

    def test_repeated_code_with_a_new_quote_cannot_complete_a_page_set(self):
        first, revised = self.sample, dict(self.sample, f2=1001)
        second = dict(self.sample, f12="000001", f13=0)
        result = self.collect([first], [revised, second], total=2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["completeness"], "partial")
        self.assertEqual(result["metadata"]["duplicate_count"], 1)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.cache.exists())

    def test_catalog_preserves_legacy_unknown_venue_and_market_audit_counts(self):
        legacy = dict(self.sample, f12="000002")
        del legacy["f13"]
        result = self.collect([self.sample, dict(self.sample, f12="000001", f13=0), legacy], total=3)
        self.assertTrue(result["ok"])
        self.assertEqual(result["metadata"]["market_counts"], {"sh": 1, "sz": 1, "unverified": 1})
        self.assertFalse(result["metadata"]["market_verified"])
        self.assertEqual(result["metadata"]["price_transform"], "legacy_divide_by_100")
        self.assertFalse(result["metadata"]["price_unit_verified"])

    def test_legacy_complete_cache_with_repeated_rows_or_other_price_basis_cannot_overwrite(self):
        self.collect([self.sample], total=1)
        snapshot = self.catalog.read_json(self.cache)
        self.path.write_bytes(b"previous")
        snapshot["metadata"]["duplicate_count"] = 1
        self.catalog.atomic_json(self.cache, snapshot)
        with patch.object(self.catalog, "_fetch_from_api", side_effect=AssertionError("offline test")):
            result = self.catalog.crawl_catalog()
            self.assertFalse(result["ok"])
            self.assertEqual(result["metadata"]["partial_reason"], "duplicate_codes")
            snapshot["metadata"].update(duplicate_count=0, price_transform="conflicting")
            self.catalog.atomic_json(self.cache, snapshot)
            with self.assertRaises(self.catalog.DataQualityError):
                self.catalog.crawl_catalog()
        self.assertEqual(self.path.read_bytes(), b"previous")
