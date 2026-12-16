"""Offline coverage, basis and session checks for market review."""
import unittest
from datetime import datetime
from unittest.mock import patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_breadth as breadth

UP = "600001.SH,2025-11-25,10,2025-11-26,10.5,不复权,样例甲"
FLAT = "000002.SZ,2025-11-25,8,2025-11-26,8.00,不复权,样例乙"
DOWN = "920003.BJ,2025-11-25,9,2025-11-26,8,不复权,样例丙"


def run_sample(*rows, **changes):
    fields = {"universe": "600001.sh，000002.SZ\n920003.BJ", "previous": "2025-11-25",
              "session": "2025-11-26", "basis": "不复权", "quotes": "\n".join([breadth.HEADER, *rows])}
    return breadth.review(**{**fields, **changes}, key="review")


class DailyReviewTests(unittest.TestCase):
    def test_prices_dates_and_source_line_are_explicit_in_universe_order(self):
        result = run_sample(DOWN, UP.replace("样例甲", '"公告,甲"'), FLAT)
        self.assertEqual(result["status"], "complete")
        self.assertEqual([r["line"] for r in result["valid"]], [3, 4, 2])
        self.assertEqual(result["valid"][0]["source"], "公告,甲")
        self.assertEqual([r["change_pct"] for r in result["valid"]], [5, 0, -11.1111])
        self.assertEqual(result["counts"], {"up": 1, "down": 1, "flat": 1})

    def test_exclusions_are_per_member_and_unlisted_rows_never_fill_gaps(self):
        result = run_sample(UP, UP.lower(), DOWN, DOWN.replace("920003.BJ", "000008.SZ"), FLAT.replace("000002.SZ", "bad"))
        self.assertEqual(result["missing"], ["000002.SZ"])
        self.assertEqual([r["line"] for r in result["excluded"][0]["rows"]], [2, 3])
        self.assertEqual(result["excluded_count"], 1)
        self.assertEqual([r["reason"] for r in result["outside"]], ["不在清单", "代码无效"])
        self.assertEqual(result["valid_count"], 1)
        self.assertEqual(result["counts"], {"up": 0, "down": 1, "flat": 0})
        self.assertEqual(result["valid_count"] + result["missing_count"] + result["excluded_count"], result["expected"])

    def test_invalid_records_are_not_treated_as_flat_or_missing_members(self):
        for old, new, reason in (
            ("11-25", "11-24", "收盘日期不一致"), ("11-26", "11-27", "收盘日期不一致"),
            ("不复权", "", "复权口径不同或未知"), ("不复权", "前复权", "复权口径不同或未知"),
            ("样例甲", "—", "缺少来源"), (",10,", ",0,", "收盘价无效"), ("10.5", "", "缺少收盘价"),
            ("10.5", "-1", "收盘价无效"), ("10.5", "NaN", "收盘价无效"), ("10.5", "1e4", "收盘价无效"),
        ):
            with self.subTest(new=new):
                result = run_sample(UP.replace(old, new), universe="600001.SH")
                self.assertEqual(result["excluded"][0]["reason"], reason)
                self.assertFalse(result["missing"])
                self.assertIsNone(result["counts"])
                self.assertEqual(result["status"], "unavailable")

    def test_spreadsheet_with_empty_last_cell_and_bom(self):
        data = "\ufeff" + "\r\n".join([breadth.HEADER, DOWN, UP.replace("样例甲", "")]).replace(",", "\t")
        result = run_sample(quotes=data)
        self.assertEqual(result["excluded"][0]["reason"], "缺少来源")
        self.assertEqual(result["valid_count"], 1)

    def test_direction_is_not_computed_from_rounded_percentages(self):
        result = run_sample(UP.replace(",10,", ",1000,").replace("10.5", "1000.000001"),
                            FLAT.replace("8.00", "7.999999"))
        self.assertEqual(result["counts"], {"up": 1, "flat": 0, "down": 1})

    def test_reject_invalid_scope_session_or_sheet(self):
        for updates in ({"universe": ""}, {"universe": "600001.SH 600001.sh"}, {"universe": "600001"},
                        {"previous": "2025-11-26"}, {"session": "2025-11-22"}, {"previous": "2025-11-23"},
                        {"session": "2025-11-31"}, {"session": "20251126"}, {"basis": "未知"},
                        {"quotes": "代码,其他"}, {"quotes": breadth.HEADER + "\n" + UP + ",extra"},
                        {"quotes": breadth.HEADER + "\n" + (UP + "\n") * 17}):
            with self.subTest(updates=updates), self.assertRaises(ServiceError) as error:
                run_sample(UP, **updates)
            self.assertEqual(error.exception.code, "WORKFLOW_VALUE")

    def test_current_session_cutoff_uses_shanghai_local_time(self):
        with patch.object(breadth, "datetime") as clock:
            clock.now.return_value = datetime(2025, 11, 26, 14, 59, tzinfo=breadth.SHANGHAI)
            with self.assertRaisesRegex(ServiceError, "尚未收盘"):
                run_sample(UP)
            clock.now.assert_called_once_with(breadth.SHANGHAI)
            clock.now.return_value = datetime(2025, 11, 26, 15, tzinfo=breadth.SHANGHAI)
            self.assertEqual(run_sample(UP)["valid_count"], 1)
