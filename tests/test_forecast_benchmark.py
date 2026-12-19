"""隔离压测本身的计时口径、同步重试上界和回环结果断言。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import benchmark_forecast_review as bench

from stock_predict_mailer.agent_service import forecast_archive
from stock_predict_mailer.control import forecast_views


class ForecastBenchmarkTests(unittest.TestCase):
    def test_nearest_rank_and_median(self):
        result = bench.summary(list(range(20, 0, -1)))
        self.assertEqual((result["n"], result["median_ms"], result["p95_ms"]), (20, 10.5, 19))
        self.assertEqual(result["samples_ms"][0], 20)

    def test_no_endless_refresh_or_partial_counts(self):
        sync = {"needs_sync": True, "synced": 3, "total_records": 10}
        for payload in (sync, {**sync, "items": []}, {**sync, "counts": {}}):
            with self.subTest(payload=payload), patch.object(bench, "request", return_value=(1.0, payload)) as get:
                with self.assertRaises(AssertionError):
                    bench.cold_list(None, None, 10)
                self.assertLessEqual(get.call_count, 2)

    def test_sync_under_artificially_small_budget(self):
        with tempfile.TemporaryDirectory() as folder, bench.console(Path(folder)) as (server, client):
            owner = server.engine.memory.create_owner()
            rows = bench.seed(server.store, owner["owner"], 24)
            with server.store.db() as con:
                self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id GLOB 'task-owner:v1:*' AND body=?",
                                             (owner["owner"],)).fetchone(), (24,))
                self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id GLOB 'forecast-scope:*'").fetchone(), (24,))
            with patch.object(forecast_views, "MAX_READ", 12 * 1024):
                requests, page = bench.cold_list(client, owner, len(rows))
            self.assertGreater(len(requests), 1)
            self.assertEqual(requests[-1]["synced"], len(rows))
            bench.verify("list", page, rows)

    def test_four_readers_keep_production_limit(self):
        limit = forecast_archive.MAX_RECORDS
        report = bench.benchmark(24, 1)
        self.assertEqual(forecast_archive.MAX_RECORDS, limit)
        self.assertEqual(report["counts"], {"pending": 8, "due": 8, "evaluated": 8})
        self.assertEqual(report["denied"], {"other_owner_detail": 403, "professional_mode": 403})
        self.assertTrue(report["cold_http"]["needs_sync"])
        self.assertEqual(report["cold_http"]["list_requests"][-1]["synced"], 24)
        self.assertEqual(set(report["concurrent_http"]), {"summary", "due", "stats", "peer"})
        self.assertEqual(report["warm_http"]["next"]["n"], 1)
        self.assertEqual(report["aggregation_only"]["n"], 1)
        self.assertEqual(report["database_links"]["n"], 1)
        self.assertFalse(report["legacy_links"])

    def test_legacy_benchmark_uses_only_historical_links(self):
        with tempfile.TemporaryDirectory() as folder, bench.console(Path(folder)) as (server, client):
            owner = server.engine.memory.create_owner()
            rows = bench.seed(server.store, owner["owner"], 24, legacy_links=True)
            with server.store.db() as con:
                self.assertFalse(con.execute("SELECT 1 FROM state WHERE id GLOB 'task-owner:v1:*' OR id GLOB 'forecast-scope:*'").fetchone())
            _, page = bench.cold_list(client, owner, len(rows))
            bench.verify("list", page, rows)
            self.assertEqual(bench.measure_links(server.store, owner["owner"], rows, 1)["n"], 1)
