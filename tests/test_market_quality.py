"""日线质量、来源切换和事前可用时间均在临时库和本地适配器中核实。"""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from stock_predict_mailer.agent_service.contracts import ServiceError, instant, utcnow
from stock_predict_mailer.control import market_quality, workflow_stock
from stock_predict_mailer.core import write_json
from stock_predict_mailer.plugins.builtin import eastmoney, market

CUTOFF = datetime.fromisoformat("2026-03-24T15:15:00+08:00")


def bar(day, close, **fields):
    return {"at": day, "close": close, "symbol": "600519.SH", "unit": "CNY", "synthetic": True,
            "adjustment": "none", "observed_at": day + "T15:00:00+08:00", "available_at": day + "T15:10:00+08:00", **fields}


def source(rows, label="隔离日线"):
    fetch = Mock(side_effect=rows) if isinstance(rows, Exception) else Mock(return_value=rows)
    return SimpleNamespace(manifest=SimpleNamespace(capabilities=["bars", "candles"], label=label), bars=fetch, candles=fetch)


class MarketQualityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="round2-quality-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rows = [bar("2026-03-20", 100), bar("2026-03-23", 101), bar("2026-03-24", 102)]

    def read(self, *adapters, cutoff=CUTOFF):
        names = ["market_tencent", "market_eastmoney"][:len(adapters)]
        write_json(self.root / "market.json", {"sources": names})
        with patch.object(workflow_stock.registry, "resolve", side_effect=adapters):
            return workflow_stock.daily_bars(self.root, "sh600519", 3, as_of=cutoff, approved_sources=tuple(names))

    def test_cutoff_is_inclusive_and_late_availability_never_substitutes_previous_date(self):
        provider = source([*self.rows[:2], {**self.rows[-1], "available_at": CUTOFF.isoformat()}, bar("2026-03-25", 9999)])
        early = self.read(provider, cutoff=CUTOFF - timedelta(microseconds=1))
        self.assertEqual(early["closes"], [("2026-03-20", 100), ("2026-03-23", 101)])
        self.assertEqual(early["as_of"], "2026-03-23")
        self.assertEqual((early["quality"]["excluded_future"], early["quality"]["excluded_unavailable"]), (1, 1))
        self.assertNotIn("9999", str(early["observations"]))
        result = self.read(provider)
        self.assertEqual(result["closes"][-1], ("2026-03-24", 102))
        self.assertIs(result["synthetic"], True)
        self.assertEqual(result["unit"], "CNY")
        self.assertEqual((result["basis"], result["adjustment"], result["symbol"]), ("不复权", "none", "600519.SH"))
        self.assertEqual(result["observed_at"], "2026-03-24T07:00:00+00:00")
        self.assertEqual(instant(result["available_at"]), CUTOFF)
        self.assertTrue(CUTOFF < instant(result["collected_at"]) <= utcnow())
        self.assertEqual(result["observations"][-1], {"at": "2026-03-24", "close": 102,
                                                       "observed_at": result["observed_at"], "available_at": result["available_at"]})
        self.assertNotIn("symbol_unknown", result["quality"]["issues"])

    def test_target_day_caps_request_and_prices_but_preserves_actual_availability_cutoff(self):
        target = date(2025, 11, 13)
        rows = [bar("2025-11-11", 101), bar("2025-11-12", 102),
                bar("2025-11-13", 103, available_at=CUTOFF.isoformat()), bar("2025-11-14", 1e6), *self.rows]
        provider = source(rows)
        write_json(self.root / "market.json", {"sources": ["market_tencent"]})
        with patch.object(workflow_stock.registry, "resolve", return_value=provider):
            result = workflow_stock.daily_bars(self.root, "600519.SH", 2, as_of=CUTOFF, through=target)
            self.assertEqual(provider.bars.call_args.args[:3], ("sh600519", target - timedelta(days=59), target))
            self.assertEqual(result["closes"], [("2025-11-11", 101), ("2025-11-12", 102), ("2025-11-13", 103)])
            self.assertEqual(instant(result["available_at"]), CUTOFF)
            self.assertEqual((result["quality"]["excluded_future"], result["quality"]["lag_days"]), (4, 0))
            self.assertNotIn("1000000", str(result))
            result = workflow_stock.daily_bars(self.root, "600519.SH", 2, as_of=CUTOFF-timedelta(seconds=1), through=target)
            self.assertEqual(result["as_of"], "2025-11-12")
            self.assertEqual((result["quality"]["excluded_unavailable"], result["quality"]["lag_days"]), (1, 1))
            pre_close = CUTOFF - timedelta(minutes=16)
            result = workflow_stock.daily_bars(self.root, "600519.SH", 2, as_of=pre_close, through=date(2026, 4, 30))
            self.assertEqual(provider.bars.call_args.args[2], date(2026, 3, 23))
            self.assertEqual(result["as_of"], "2026-03-23")

    def test_through_requires_a_plain_date_and_an_aware_as_of_before_dispatch(self):
        with patch.object(workflow_stock.registry, "resolve") as provider:
            for cutoff, through in ((None, CUTOFF.date()), (CUTOFF, CUTOFF), (CUTOFF, "2026-03-24"),
                                    (CUTOFF.replace(tzinfo=None), CUTOFF.date()), (CUTOFF, False)):
                with self.subTest(cutoff=cutoff, through=through), self.assertRaises(ValueError):
                    workflow_stock.daily_bars(self.root, "sh600519", 2, as_of=cutoff, through=through)
            provider.assert_not_called()

    def test_typeless_legacy_data_is_display_only_and_input_is_not_mutated(self):
        rows = [{"at": "2026-03-23", "close": 7}, {"at": "2026-03-24", "close": 9}]
        result = self.read(source(rows))
        self.assertEqual(result["data_kind"], "历史收盘")
        self.assertEqual(result["closes"], [("2026-03-23", 7), ("2026-03-24", 9)])
        self.assertIsNone(result["synthetic"])
        self.assertIsNone(result["available_at"])
        self.assertIsNone(result["unit"])
        self.assertTrue({"availability_unknown", "symbol_unknown", "synthetic_unknown", "unit_unknown"}
                        <= set(result["quality"]["issues"]))
        self.assertTrue(all(set(r) == {"at", "close"} for r in rows))
        self.rows[0].pop("symbol")
        self.assertIn("symbol_unknown", self.read(source(self.rows))["quality"]["issues"])

    def test_wrong_security_flags_units_and_non_comparable_prices_never_mix(self):
        for bad in ({"symbol": "sz000001"}, {"security_id": "sh.600520"}, {"subject": "600519.SZ"},
                    {"symbol": "60.0519.SH"}, {"market": 0}, {"market": True}, {"exchange": "sz"}, {"code": "000001"},
                    {"instrument_type": "index"}, {"instrument_type": "bond"}, {"currency": "USD"},
                    {"synthetic": False}, {"synthetic": 1}, {"unit": "USD"}, {"adjustment": "qfq"},
                    {"adjustment": "hfq"}, {"basis": "前复权"}, {"price_basis": "wrong"},
                    {"observed_at": "2026-03-24T14:59:59+08:00"}, {"available_at": "2026-03-24T15:10:00"},
                    {"available_at": "2026-03-24T14:00:00+08:00"}, {"close": 0}, {"close": True}, {"close": float("nan")},
                    {"close": float("inf")}, {"low": 105}, {"high": 100}, {"volume": -1}, {"at": "20260324"}):
            with self.subTest(bad=bad):
                result = self.read(source([*self.rows[:2], {**self.rows[-1], **bad}]))
                self.assertEqual(result["status"], "unavailable")
                self.assertNotIn("closes", result)

    def test_a_share_filter_matches_board_and_exchange_together(self):
        for ticker in ("SH600519", "601398.SH", "603000.SH", "605001.SH", "688001.SH", "sz000001",
                       "001001.SZ", "002001.SZ", "003001.SZ", "300001.SZ", "301001.SZ"):
            with self.subTest(ticker=ticker):
                self.assertTrue(market_quality.is_a_share(ticker))
        for ticker in ("sh000001", "sz399001", "110001.SH", "123001.SZ", "900901.SH", "200001.SZ",
                       "510300.SH", "830001.BJ", "600519.SZ", "000001", "600519", "600519.SH extra", None):
            with self.subTest(ticker=ticker):
                self.assertFalse(market_quality.is_a_share(ticker))

    def test_explicit_aliases_bind_to_one_exchange_and_unit_cannot_be_inferred_from_other_rows(self):
        rows = [dict(row) for row in self.rows]
        rows[0].pop("symbol")
        rows[0].update(security_id="sh.600519", unit="元")
        rows[1].pop("symbol")
        rows[1].update(code="600519", market=1, unit="RMB")
        rows[2].update(instrument_type="a_share", exchange="sh", unit="人民币")
        result = self.read(source(rows))
        self.assertEqual((result["unit"], result["quality"]["issues"]), ("CNY", []))
        rows[0].pop("unit")
        result = self.read(source(rows))
        self.assertIsNone(result["unit"])
        self.assertIn("unit_unknown", result["quality"]["issues"])

    def test_adapter_failure_tries_only_the_authorized_chain_and_leaks_no_exception_details(self):
        for error in (market.TencentError("private-token"), eastmoney.EastmoneyError("private-token"), OSError("private-token")):
            first, second = source(error), source(self.rows, "备用日线")
            with self.subTest(error=type(error)):
                result = self.read(first, second)
                first.bars.assert_called_once()
                second.bars.assert_called_once()
                self.assertEqual((result["status"], result["source"], result["fallback"]), ("ok", "备用日线", True))
                self.assertEqual(len(result["quality"]["fallback_reasons"]), 1)
                self.assertNotIn("private-token", str(result))
                self.assertIs(result["synthetic"], True)

    def test_unavailable_result_preserves_exclusion_reason_without_returning_future_values(self):
        result = self.read(source([self.rows[1], {**self.rows[-1], "close": 9999, "available_at": "2026-03-24T18:00:00+08:00"}]))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["quality"]["excluded_unavailable"], 1)
        self.assertNotIn("9999", str(result))

    def test_cap_and_conflict_handling_and_explicit_halts(self):
        rows = [bar((CUTOFF.date()-timedelta(days=i)).isoformat(), 100+i) for i in range(25)]
        result = self.read(source([{**rows[0], "suspended": True}, *rows[1:], rows[1]]))
        self.assertEqual(result["closes"], [(r["at"], r["close"]) for r in rows[20:0:-1]])
        self.assertEqual([r["at"] for r in result["observations"]], [r[0] for r in result["closes"]])
        self.assertEqual(result["quality"]["excluded_suspended"], 1)
        self.assertEqual(result["quality"]["duplicate_rows"], 1)
        for rows in ([*self.rows, {**self.rows[0], "suspended": True}],
                     [{**self.rows[0], "suspended": True}, *self.rows]):
            self.assertEqual(self.read(source(rows))["status"], "unavailable")
        broken = source([*self.rows, {**self.rows[-1], "close": 999}])
        replacement = self.read(broken, source(self.rows[:2]))
        self.assertTrue(replacement["fallback"])
        self.assertEqual(replacement["as_of"], "2026-03-23")
        self.assertNotIn("999", str(replacement["closes"]))

    def test_non_prediction_candles_keep_adjustment_but_cannot_pollute_historical_input(self):
        rows = [{**r, "adjustment": "hfq", "symbol": "SH600519", "synthetic": False} for r in self.rows]
        result = self.read(source(rows), cutoff=None)
        self.assertEqual((result["adjustment"], result["basis"]), ("hfq", "后复权"))
        self.assertIs(result["synthetic"], False)
        self.assertEqual(self.read(source(rows))["status"], "unavailable")

    def test_revoked_chain_blocks_dispatch_to_fallback(self):
        def withdraw(*args):
            write_json(self.root / "market.json", {"sources": ["market_tencent"]})
            raise OSError()

        first, second = source(self.rows), source(self.rows)
        first.bars.side_effect = withdraw
        with self.assertRaisesRegex(ServiceError, "重新授权"):
            self.read(first, second)
        second.bars.assert_not_called()

    def test_revoked_chain_blocks_even_a_successful_response(self):
        def withdraw(*args):
            write_json(self.root / "market.json", {"enabled": False})
            return self.rows

        first = source(self.rows)
        first.bars.side_effect = withdraw
        with self.assertRaisesRegex(ServiceError, "重新授权"):
            self.read(first)

    def test_real_parser_error_falls_back_without_claiming_unverified_rows(self):
        write_json(self.root / "market.json", {"sources": ["market_tencent", "market_eastmoney"]})
        primary = json.dumps({"data": {"sh600519": {"symbol": "sz000001", "day": []}}})
        backup = json.dumps({"data": {"code": "600519", "market": 1, "fqt": 0, "klines": RelayContractTests.east}})
        with patch.object(market, "_get", return_value=primary) as first, patch.object(eastmoney, "_get", return_value=backup) as second:
            result = workflow_stock.daily_bars(self.root, "600519.SH", 3, as_of=CUTOFF)
        first.assert_called_once()
        second.assert_called_once()
        self.assertEqual((result["source"], result["fallback"]), ("东方财富行情", True))
        self.assertEqual(result["closes"], [("2026-03-23", 120), ("2026-03-24", 124)])
        self.assertEqual(result["quality"]["fallback_reasons"], ["provider_error"])
        self.assertEqual(result["quality"]["issues"], ["availability_unknown", "synthetic_unknown", "unit_unknown"])
        self.assertEqual((result["unit"], result["synthetic"], result["available_at"]), (None, None, None))


class RelayContractTests(unittest.TestCase):
    east = ["2026-03-23,110,120,120,110,100", "2026-03-24,120,124,124,120,100"]

    def test_eastmoney_checks_returned_symbol_and_exchange_before_using_any_price(self):
        for parser in (eastmoney.parse_candles, eastmoney.parse_bars):
            data = {"code": "600519", "market": 1, "klines": self.east}
            self.assertEqual(parser(json.dumps({"data": data}), "sh600519")[0]["symbol"], "sh600519")
            for mismatch in ({"code": "000001"}, {"market": 0}, {"market": True}, {"code": None}):
                with self.subTest(parser=parser.__name__, **mismatch), self.assertRaises(eastmoney.EastmoneyError):
                    parser(json.dumps({"data": {**data, **mismatch}}), "sh600519")
        with self.assertRaises(eastmoney.EastmoneyError):
            eastmoney.parse_bars(json.dumps({"data": {"klines": self.east, "fqt": 1}}), "sh600519")

    def test_relays_reject_invalid_ohlc_booleans_dates_and_malformed_roots(self):
        for item in ("2026-03-23,1,0,2,0,100", "2026-03-23,1,1,2,0,100", "2026-03-23extra,1,1,2,1,100"):
            with self.subTest(row=item), self.assertRaises(eastmoney.EastmoneyError):
                eastmoney.parse_bars(json.dumps({"data": {"klines": [item]}}), "sh600519")
        for item in (["2026-03-23", True, 1, 2, 1, 100], ["2026-03-23", 1, 1, 2, 1, False],
                     ["2026-03-23extra", 1, 1, 2, 1, 100]):
            with self.subTest(row=item), self.assertRaises(market.TencentError):
                market.parse_bars(json.dumps({"data": {"sh600519": {"day": [item]}}}), "sh600519")
        for payload in ([], {"data": []}, {"data": {"sh600519": [1]}}, {"data": {"sh600519": {"day": 5}}}):
            with self.subTest(payload=payload), self.assertRaises(market.TencentError):
                market.parse_bars(json.dumps(payload), "sh600519")
