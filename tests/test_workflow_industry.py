"""Deterministic peer selection using only the supplied statement sample."""
import unittest

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.workflow_industry import HEADER, compare

FOCUS = "600001.SH,设备,2025-12-31,合并累计,10,原始公告"
FIRST = "000002.SZ,设备,2025-12-31,合并累计,0,合成甲"
SECOND = "920003.BJ,设备,2025-12-31,合并累计,-3.0001%,合成乙"


def review(*rows, **updates):
    body = {"target": "600001.sh", "period": "2025-12-31", "classification": "合成行业 v2",
            "samples": "\n".join([HEADER, FOCUS, *rows])}
    return compare(**{**body, **updates}, key="compare")


class IndustryTests(unittest.TestCase):
    def test_even_sample_preserves_decimal_precision_zero_and_negative(self):
        result = review(FIRST, SECOND)
        self.assertEqual(result["median_pct"], -1.50005)
        self.assertEqual(result["difference_pp"], 11.50005)
        self.assertEqual(result["peer_count"], 2)
        self.assertEqual(result["peers"][1]["line"], 4)
        self.assertEqual(result["peers"][1]["source"], "合成乙")

    def test_odd_sample_spreadsheet_and_original_row_order(self):
        rows = [HEADER, SECOND, FOCUS, FIRST, "600011.SH,设备,2025-12-31,合并累计,55,合成丙"]
        result = review(samples="\ufeff" + "\r\n".join(rows).replace(",", "\t"))
        self.assertEqual(result["median_pct"], 0)
        self.assertEqual(result["subject"]["line"], 3)
        self.assertEqual([p["symbol"] for p in result["peers"]], ["920003.BJ", "000002.SZ", "600011.SH"])
        self.assertEqual(result["classification"], "合成行业 v2")

    def test_quoted_source_and_historical_row_never_enter_current_counts(self):
        result = review(FIRST.replace("合成甲", '"公告,第 2 页"'), SECOND, FIRST.replace("2025-", "2024-"))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["peers"][0]["source"], "公告,第 2 页")
        self.assertEqual(result["excluded"][0]["reason"], "报告期不同或无效")

    def test_missing_data_units_and_misaligned_members_are_explained(self):
        for row, reason in (
            (SECOND.replace("设备", "材料"), "行业不同"),
            (SECOND.replace("设备", ""), "缺少行业"),
            (SECOND.replace("合并累计", "母公司累计"), "报表口径不同"),
            (SECOND.replace("合并累计", "单季"), "口径未知"),
            (SECOND.replace("-3.0001%", ""), "缺少营收同比"),
            (SECOND.replace("-3.0001%", "NaN"), "同比格式无效"),
            (SECOND.replace("-3.0001%", "4万元"), "同比格式无效"),
            (SECOND.replace("合成乙", "--"), "缺少来源"),
            (SECOND.replace("920003.BJ", "bad"), "证券代码无效"),
        ):
            with self.subTest(row=row):
                result = review(FIRST, row)
                self.assertEqual(result["status"], "insufficient")
                self.assertEqual(result["excluded"][0]["reason"], reason)
                self.assertIsNone(result["median_pct"])
                self.assertIsNone(result["difference_pp"])

    def test_duplicate_target_blocks_result_and_duplicate_peer_removes_both(self):
        invalid = review(FIRST, SECOND, FOCUS)
        self.assertEqual(invalid["status"], "unavailable")
        self.assertIn("重复", invalid["reason"])
        self.assertIsNone(invalid["subject"])
        result = review(FIRST, FIRST.lower(), SECOND)
        self.assertEqual(result["peer_count"], 1)
        self.assertEqual(result["excluded_count"], 2)
        self.assertTrue(all("重复" in row["reason"] for row in result["excluded"]))

    def test_malformed_input_never_becomes_a_partial_comparison(self):
        for update in ({"target": "600001"}, {"period": "2025-09-31"}, {"classification": "  "},
                       {"samples": HEADER}, {"samples": HEADER.replace("%", "元") + "\n" + FIRST},
                       {"samples": HEADER + '\n"unterminated'}, {"samples": HEADER + "\n" + FIRST + ",extra"},
                       {"samples": HEADER + "\n" + (FIRST + "\n") * 17}, {"samples": 5}):
            with self.subTest(update=update), self.assertRaises(ServiceError) as error:
                review(**update)
            self.assertEqual(error.exception.code, "WORKFLOW_VALUE")
