"""Offline data-mart regressions. All CSV rows are synthetic."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from mcp_server import datamart_core as core
from mcp_server import datamart_servers, quality, relative_core

DAY = "2025-04-18"
BAR_HEADER = "股票代码,日期,收盘\n"


class DatamartPointInTimeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.dataset = core.DATASETS["big"]
        self.features = self.root / core.ARTIFACTS["features"][0]
        self.predictions = self.root / "预测_涨_相对_fixture.csv"
        self.enterContext(patch.dict(os.environ, {
            self.dataset.env: str(self.root),
            core.DATASETS["small"].env: str(self.root / "small"),
            "STOCK_PREDICT_MAILER_DATAMART_RELATIVE_DIR": str(self.root),
        }))
        self.enterContext(patch.object(quality, "utc_now", return_value=datetime(2025, 4, 22, tzinfo=timezone.utc)))

    def bars(self, code="000001", **options):
        return json.loads(core.read_bars(self.dataset, code, **options))

    def test_cross_section_keeps_only_the_latest_observed_day(self):
        self.features.write_text(BAR_HEADER + "000002,2025-04-17,19\n000001,2025-04-18,10\n"
                                 "000001,2025-04-17,11\n000003,2025-04-18,30\n000004,2025-04-23,49\n",
                                 encoding="utf-8-sig")
        result = json.loads(core.latest_cross_section(self.dataset, top=1))
        self.assertEqual((result["as_of"], result["total"], result["returned"]), (DAY, 2, 1))
        self.assertEqual(result["missing_on_latest_date"], 1)
        self.assertEqual(result["items"], [{"股票代码": "000001", "日期": DAY, "收盘": 10}])
        self.assertFalse(result["historical_pool_verified"])
        self.assertFalse(result["point_in_time_verified"])

    def test_dates_are_sorted_and_numeric_csv_identifiers_recover_leading_zeroes(self):
        self.features.write_text(BAR_HEADER + "1,2025-04-18,10\n1,2025-04-16,9\n1,2025-04-17,11\n"
                                 "1,2025-04-23,77\n", encoding="utf-8-sig")
        result = self.bars(limit=2)
        self.assertEqual((result["latest"], result["matched"]), (DAY, 3))
        self.assertEqual([row["收盘"] for row in result["rows"]], [11, 10])
        self.assertEqual(result["rows"][0]["股票代码"], "000001")
        self.assertEqual(self.bars(end="2025-04-17")["latest"], "2025-04-17")
        for values in ({"start": "2025-04-19", "end": DAY}, {"end": "2025-4-8"}):
            self.assertEqual(self.bars(**values)["error"]["code"], "INVALID_ARGUMENT")

    def test_exchange_is_part_of_identity_and_ambiguous_queries_fail(self):
        self.features.write_text(BAR_HEADER + "sz.000001,2025-04-18,10\nsh.000001,2025-04-18,30\n",
                                 encoding="utf-8")
        self.assertEqual(self.bars()["error"]["code"], "AMBIGUOUS_SECURITY")
        self.assertEqual(self.bars("000001.SZ")["rows"][0]["收盘"], 10)
        self.assertEqual(self.bars("SH.000001")["rows"][0]["收盘"], 30)
        self.assertEqual(json.loads(core.latest_cross_section(self.dataset))["total"], 2)

    def test_conflicts_are_not_replaced_or_hidden_by_fallback(self):
        self.features.write_text(BAR_HEADER + "000001,2025-04-18,10\n000001,2025-04-18,12\n", encoding="utf-8")
        for call in (core.latest_cross_section, lambda dataset: core.read_bars(dataset, "000001")):
            result = json.loads(datamart_servers._first_ok("auto", call))
            self.assertEqual(result["error"]["code"], "DATA_CONFLICT")

    def test_older_conflict_does_not_depend_on_file_order_for_current_cross_section(self):
        rows = ["000001,2025-04-17,10", "000001,2025-04-17,12", "000001,2025-04-18,13"]
        for order in (rows, reversed(rows)):
            self.features.write_text(BAR_HEADER + "\n".join(order), encoding="utf-8")
            self.assertEqual(json.loads(core.latest_cross_section(self.dataset))["items"][0]["收盘"], 13)
            self.assertEqual(self.bars()["error"]["code"], "DATA_CONFLICT")

    def test_empty_series_falls_back_with_source_trace(self):
        self.features.write_text(BAR_HEADER + "000002,2025-04-18,10\n", encoding="utf-8")
        small = self.root / "small"
        small.mkdir()
        (small / self.features.name).write_text(BAR_HEADER + "000001,2025-04-18,20\n", encoding="utf-8")
        result = json.loads(datamart_servers._first_ok("auto", lambda dataset: core.read_bars(dataset, "000001")))
        self.assertEqual((result["dataset"], result["matched"]), ("small", 1))
        self.assertEqual(result["attempts"][0]["dataset"], "big")

    def test_non_finite_values_and_invalid_dates_do_not_enter_a_series(self):
        for row in ("000001,2025-04-18,NaN", "000001,2025-04-18,-inf", "000001,2025-02-30,10"):
            with self.subTest(row=row):
                self.features.write_text(BAR_HEADER + row + "\n", encoding="utf-8")
                self.assertEqual(self.bars()["error"]["code"], "INVALID_DATA")
                self.assertEqual(json.loads(core.latest_cross_section(self.dataset))["error"]["code"], "INVALID_DATA")

    def test_duplicate_headers_and_training_labels_are_not_reported_as_observations(self):
        self.features.write_text("股票代码,日期,收盘,收盘\n000001,2025-04-18,10,15\n", encoding="utf-8")
        self.assertEqual(self.bars()["error"]["code"], "INVALID_DATA")
        self.assertEqual(json.loads(core.latest_cross_section(self.dataset))["error"]["code"], "INVALID_DATA")
        self.features.write_text("股票代码,日期,收盘,下周收益,下月收益,涨_相对\n"
                                 "000001,2025-04-18,10,0.62,0.72,1\n", encoding="utf-8")
        expected = [{"股票代码": "000001", "日期": DAY, "收盘": 10}]
        self.assertEqual(self.bars()["rows"], expected)
        self.assertEqual(json.loads(core.latest_cross_section(self.dataset))["items"], expected)

    def test_empty_pool_fallback_does_not_expose_missing_file_paths(self):
        small = self.root / "small"
        small.mkdir()
        (small / self.features.name).write_text(BAR_HEADER + "sz000001,2025-04-18,20\n", encoding="utf-8")
        result = json.loads(datamart_servers._first_ok("auto", lambda dataset: core.read_bars(dataset, "000001.SZ")))
        self.assertNotIn(str(self.root), str(result))
        self.assertEqual(result["rows"][0]["股票代码"], "sz.000001")
        self.assertEqual(result["attempts"][0]["error"]["code"], "ARTIFACT_MISSING")

    def test_weekly_conflicts_do_not_disappear_in_display_rounding(self):
        self.predictions.write_text("股票代码,日期,概率,周收益\n000001,2025-04-18,0.8,0.0310021\n"
                                    "000001,2025-04-18,0.8,0.0310022\n", encoding="utf-8")
        self.assertEqual(json.loads(relative_core.listing("all"))["error"]["code"], "INVALID_DATA")

    def test_declared_availability_limits_historical_series_and_latest_cross_section(self):
        header = "股票代码,日期,收盘,available_at\n"
        self.features.write_text(header + "000001,2025-04-17,10,2025-04-17T15:10:00+08:00\n"
                                 "000001,2025-04-18,11,2025-04-18T16:00:00Z\n"
                                 "000001,2025-04-21,12,2025-04-22T00:00:01Z\n", encoding="utf-8")
        self.assertEqual(self.bars(end=DAY)["latest"], "2025-04-17")
        self.assertEqual(self.bars(end="2025-04-19")["latest"], DAY)
        self.assertEqual(json.loads(core.latest_cross_section(self.dataset))["as_of"], DAY)
        for at in ("", "2025-04-18", "2025-04-17T15:00:00+08:00"):
            with self.subTest(at=at):
                self.features.write_text(header + f"000001,2025-04-18,10,{at}\n", encoding="utf-8")
                self.assertEqual(self.bars()["error"]["code"], "INVALID_DATA")

    def test_week_in_progress_does_not_leak_cross_section_from_later_trading_day(self):
        rows = ["000001,2025-04-11,1,0.6,0.01", "000001,2025-04-16,2,0.8,0.04", "000002,2025-04-18,2,0.9,0.09"]
        for order in (rows, reversed(rows)):
            self.predictions.write_text("股票代码,日期,周序,概率,周收益\n" + "\n".join(order), encoding="utf-8")
            result = json.loads(relative_core.listing("all", as_of="2025-04-16"))
            self.assertEqual(result["observed_date"], "2025-04-11")
            self.assertEqual(result["items"][0]["probability"], .6)
            self.assertEqual(json.loads(relative_core.listing("all", as_of=DAY))["observed_date"], DAY)

    def test_a_completed_week_with_late_release_is_not_used_for_a_partial_ranking(self):
        self.predictions.write_text("股票代码,日期,概率,周收益,available_at\n"
                                    "000001,2025-04-18,0.8,0.04,2025-04-18T15:00:00+08:00\n"
                                    "000002,2025-04-18,0.9,0.09,2025-04-22T12:00:00+08:00\n", encoding="utf-8")
        result = json.loads(relative_core.listing("all", as_of="2025-04-21"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "INCOMPLETE_WEEK")
        self.assertNotIn("items", result)

    def test_historical_week_never_uses_future_labels_or_current_pool(self):
        (self.root / core.ARTIFACTS["universe"][0]).write_text("股票代码,股票名称\n000001,未来改名\n", encoding="utf-8")

        def result(label):
            self.predictions.write_text(
                "股票代码,日期,周序,概率,下周收益,周收益\n"
                f"000001,2025-04-18,1,0.8,{label},0.02\n000002,2025-04-25,2,0.7,0.12,0.40\n", encoding="utf-8")
            return json.loads(relative_core.listing("all", as_of=DAY))

        first = result(0.91)
        self.assertEqual(first, result(-0.33))
        self.assertEqual(first["items"][0]["weekly_return"], 0.02)
        self.assertNotIn("未来改名", str(first))
        self.assertFalse(first["historical_pool_verified"])
        self.assertFalse(first["point_in_time_verified"])

    def test_legacy_prediction_has_no_known_weekly_return(self):
        self.predictions.write_text("股票代码,日期,周序,概率,下周收益\n000001,2025-04-18,1,0.8,0.91\n", encoding="utf-8")
        result = json.loads(relative_core.listing("all"))
        self.assertIsNone(result["items"][0]["weekly_return"])

    def test_invalid_scores_are_never_ranked(self):
        for score in ("nan", "inf", "-0.1", "1.1", "", "bad"):
            with self.subTest(score=score):
                self.predictions.write_text("股票代码,日期,周序,概率,下周收益\n"
                                            f"000001,2025-04-18,1,{score},0.91\n", encoding="utf-8")
                result = json.loads(relative_core.listing("avoid"))
                self.assertEqual(result["error"]["code"], "INVALID_DATA")
