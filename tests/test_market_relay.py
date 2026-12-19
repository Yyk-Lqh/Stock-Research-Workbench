"""Display-only quotes and K lines must not outlive their configuration or time."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import test_market_feed as samples
import test_plugins as plugins
from stock_predict_mailer.control.market_feed import SHANGHAI, MarketError, MarketFeed, parse_candles, parse_tencent
from stock_predict_mailer.plugins.builtin.eastmoney import EastmoneySource
from stock_predict_mailer.plugins.builtin.market import TencentSource
from stock_predict_mailer.plugins.doctor import check


class MarketRelayTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 13, 10, tzinfo=SHANGHAI).timestamp()
        self.clock = lambda: self.now
        self.prices = samples.quotes(self.clock)
        self.days = [{"at": f"2026-11-{day}", "open": 10, "close": 11,
                      "high": 12, "low": 9, "volume": 100} for day in (11, 12)]
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tick = 0

    def configure(self, **fields):
        self.tick += 10
        plugins.ReloadTests.write(self.root, fields, tick=self.tick)

    def feed(self, *providers, candles=None):
        return MarketFeed(fetchers=providers, candles=candles or (lambda *args: []), clock=self.clock)

    def test_new_provider_failure_cannot_resurrect_the_previous_snapshot(self):
        self.configure(sources=["market_tencent"])
        with (patch.object(TencentSource, "quotes", side_effect=self.prices),
              patch.object(TencentSource, "candles", return_value=self.days),
              patch.object(EastmoneySource, "quotes", side_effect=OSError)):
            feed = MarketFeed(self.root, clock=self.clock)
            self.assertEqual(feed.payload()["snapshot"]["source"], "腾讯行情")
            self.configure(sources=["market_eastmoney"])
            second = feed.payload()
            self.assertIsNone(second["snapshot"])
            self.assertEqual(second["status"], "unavailable")
            self.assertFalse(feed._candles)

    def test_removing_settings_drops_the_old_chain_and_recovers_after_invalid_edits(self):
        self.configure(sources=["market_eastmoney"], instruments=["sh600519"])
        path = self.root / "market.json"
        with (patch.object(EastmoneySource, "quotes", side_effect=self.prices),
              patch.object(EastmoneySource, "candles", return_value=self.days)):
            feed = MarketFeed(self.root, clock=self.clock)
            self.assertEqual(feed.payload()["snapshot"]["source"], "东方财富行情")
        path.unlink()
        self.assertTrue(feed.sync_config())
        self.assertIsNone(feed.sources)
        self.assertIsNone(feed._snapshot)
        self.assertFalse(feed._candles)
        path.write_text("{", encoding="utf-8")
        self.assertFalse(feed.sync_config())
        self.assertTrue(feed._blocked)
        path.unlink()
        self.assertTrue(feed.sync_config())
        self.assertFalse(feed._blocked)
        self.assertEqual(feed.reload_problem, "")

    def test_rejected_reload_does_not_partially_publish_instruments_or_sources(self):
        self.configure(instruments=["sh600519"], refresh_seconds=17, sources=["market_eastmoney"])
        feed = MarketFeed(self.root, clock=self.clock)
        original = (feed.instruments, feed.refresh_seconds, feed.enabled, feed.sources, feed.fetchers, feed.candles)
        self.configure(instruments=["sz000001"], enabled=False, refresh_seconds=45, sources=["market_bad"])
        self.assertFalse(feed.sync_config())
        self.assertEqual((feed.instruments, feed.refresh_seconds, feed.enabled, feed.sources, feed.fetchers, feed.candles),
                         original)
        (self.root / "market.json").write_text("{", encoding="utf-8")
        self.assertFalse(feed.sync_config())
        self.assertEqual((feed.instruments, feed.refresh_seconds, feed.enabled, feed.sources, feed.fetchers, feed.candles),
                         original)

    def test_disabled_during_query_suppresses_both_returned_quotes_and_subsequent_candles(self):
        self.configure(sources=["market_tencent"])

        def withdraw(*args):
            self.configure(enabled=False)
            return self.prices(*args)

        with (patch.object(TencentSource, "quotes", side_effect=withdraw),
              patch.object(TencentSource, "candles", return_value=self.days) as daily):
            feed = MarketFeed(self.root, clock=self.clock)
            self.assertIsNone(feed.payload()["snapshot"])
            daily.assert_not_called()

    def test_invalid_source_cannot_undo_an_explicit_disable(self):
        self.configure(sources=["market_tencent"])
        with (patch.object(TencentSource, "quotes", side_effect=self.prices) as provider,
              patch.object(TencentSource, "candles", return_value=self.days)):
            feed = MarketFeed(self.root, clock=self.clock)
            self.assertEqual(feed.payload()["status"], "live")
            self.configure(enabled=False, sources=["market_bad"])
            blocked = feed.payload(force=True)
            self.assertEqual(blocked["status"], "unavailable")
            self.assertIsNone(blocked["snapshot"])
            provider.assert_called_once()
            self.configure(enabled=True, sources=["market_tencent"])
            self.assertEqual(feed.payload()["status"], "live")
            self.assertEqual(provider.call_count, 2)

    def test_invalid_source_config_never_passes_the_offline_readiness_check(self):
        for invalid in ("{", "[]", '{"enabled":"false"}', '{"sources":null}', '{"enabled":false,"enabled":true}'):
            with self.subTest(invalid=invalid):
                (self.root / "market.json").write_text(invalid, encoding="utf-8")
                report = check(self.root)
                self.assertFalse(report["ok"])
                self.assertFalse(report["source_chain"])
                with self.assertRaises(ValueError):
                    MarketFeed(self.root)

    def test_stale_history_is_labeled_even_with_fresh_quotes_and_an_independent_chart_provider(self):
        self.configure(sources=["market_tencent", "market_eastmoney"])
        with (patch.object(TencentSource, "quotes", side_effect=OSError),
              patch.object(EastmoneySource, "quotes", side_effect=self.prices),
              patch.object(TencentSource, "candles", side_effect=[self.days, OSError()])):
            feed = MarketFeed(self.root, clock=self.clock)
            first = feed.payload()["snapshot"]
            self.assertEqual((first["source"], first["history_source"]), ("东方财富行情", "腾讯行情"))
            self.assertFalse(first["history_stale"])
            self.now += 601
            second = feed.payload()["snapshot"]
            self.assertEqual(second["session"], "live")
            self.assertTrue(second["history_stale"])
            self.assertEqual(first["history_collected_at"], second["history_collected_at"])
            self.assertNotEqual(first["collected_at"], second["collected_at"])

    def test_early_failed_refresh_stays_stale_and_one_reader_cannot_mutate_the_next(self):
        provider = Mock(side_effect=self.prices)
        feed = self.feed(("行情", provider), candles=lambda *args: self.days)
        snapshot = feed.payload()["snapshot"]
        snapshot["quotes"][0]["last"] = snapshot["candles"][0]["close"] = -1
        provider.side_effect = OSError()
        self.assertEqual(feed.payload(force=True)["status"], "stale")
        following = feed.payload()
        self.assertEqual(following["status"], "stale")
        self.assertGreater(following["snapshot"]["quotes"][0]["last"], 0)
        self.assertGreater(following["snapshot"]["candles"][0]["close"], 0)

    def test_unknown_quotes_cannot_inherit_verified_identity_or_time(self):
        for bad in ({"symbol": "sz000001"}, {"at": datetime(2026, 11, 13, 10)},
                    {"at": datetime.fromtimestamp(self.now + 1, SHANGHAI)}, {"last": True},
                    {"last": 0}, {"last": float("nan")}, {"change_pct": 110}, {"synthetic": True}):
            def incorrect(*args, bad=bad):
                items = self.prices(*args)
                items[0].update(bad)
                return items

            with self.subTest(bad=bad):
                result = self.feed(("错误", incorrect), ("备用", self.prices)).payload()
                self.assertEqual(result["snapshot"]["source"], "备用")
                self.assertTrue(result["snapshot"]["fallback"])
                self.assertEqual(result["snapshot"]["collected_at"], "2026-11-13T10:00:00+08:00")

    def test_uniformly_simulated_quotes_are_never_real(self):
        def simulated(*args):
            return [{**row, "synthetic": True} for row in self.prices(*args)]

        result = self.feed(("模拟", simulated), candles=lambda *args: self.days).payload()["snapshot"]
        self.assertIs(result["demo"], True)
        self.assertFalse(result["candles"])

    def test_oldest_quote_delays_the_batch_and_clock_rollback_discards_future_cache(self):
        def mixed(*args):
            return [self.prices(*args)[0], *samples.quotes(self.clock, -600)(*args)[1:]]

        source = Mock(side_effect=mixed)
        relay = self.feed(("行情", source))
        first = relay.payload()
        self.assertEqual(first["status"], "delayed")
        self.assertEqual(first["snapshot"]["quotes"][1]["observed_at"], "2026-11-13T09:50:00+08:00")
        source.side_effect = OSError()
        self.now -= 3600
        self.assertIsNone(relay.payload()["snapshot"])
        self.assertEqual(source.call_count, 2)

    def test_unusable_candles_leave_quotes_and_never_populate_the_chart(self):
        for change in ({"at": "2026-11-14"}, {"at": "2026-11-11"}, {"symbol": "sh600519"},
                       {"high": 2}, {"close": True}, {"volume": float("nan")}, {"synthetic": True}, {"adjustment": "qfq"}):
            with self.subTest(change=change):
                days = [self.days[0], {**self.days[1], **change}]
                snapshot = self.feed(("行情", self.prices), candles=Mock(return_value=days)).payload()["snapshot"]
                self.assertEqual(len(snapshot["quotes"]), 4)
                self.assertEqual(snapshot["history"], [])
                self.assertEqual(snapshot["candles"], [])

    def test_tencent_code_mismatch_and_duplicate_quotes_are_rejected(self):
        row = samples.tencent_row("sh000001", "上证指数", "3590", "0.3", "20261113100000")
        for malformed in (row.replace("~000001~", "~600519~"), row + row.replace("3590", "3500")):
            with self.subTest(sample=malformed), self.assertRaises(MarketError):
                parse_tencent(malformed, (("sh000001", "测试"),))

    def test_tencent_declared_adjustments_and_invalid_fields(self):
        rows = [[row[k] for k in ("at", "open", "close", "high", "low", "volume")] for row in self.days]
        for field, value in (("day", "none"), ("qfqday", "qfq")):
            result = parse_candles(json.dumps({"data": {"sh600519": {field: rows}}}), "sh600519")
            self.assertTrue(all(row["adjustment"] == value and row["symbol"] == "sh600519" for row in result))
        for broken in ([["2026-11-11extra", *rows[0][1:]], rows[1]], [rows[0], rows[0]],
                       [[*rows[0][:5], True], rows[1]], [rows[1], rows[0]]):
            with self.subTest(rows=broken), self.assertRaises(MarketError):
                parse_candles(json.dumps({"data": {"sh600519": {"day": broken}}}), "sh600519")
        for broken in ([], {"data": []}, {"data": {"sh600519": {"symbol": "sh600520", "day": rows}}}):
            with self.subTest(body=broken), self.assertRaises(MarketError):
                parse_candles(json.dumps(broken), "sh600519")
