"""Exercises for comparable observations, threshold equality and frozen template copies."""
import unittest
import uuid
from copy import deepcopy
from datetime import date, datetime
from unittest.mock import patch

import test_workflow_library as library
import test_workflow_research as research
from stock_predict_mailer.agent_service.analysis import identity
from stock_predict_mailer.control import market_quality, workflow_chat
from test_workflow_chat import BASE, MODE

MARKET = "stock_predict_mailer.control.workflow_stock.daily_bars"
BARS = {**research.BARS, "basis": "不复权", "adjustment": "none", "unit": "CNY", "synthetic": True}
SYMBOLS = ["600519.SH", "000001.SZ", "600000.SH"]


def projected_series(symbol, *, step=1, adjustment="none"):
    cutoff = datetime.fromisoformat("2025-11-28T16:00:00+08:00")
    rows = []
    for day in range(1, 29):
        stamp = date(2025, 11, day)
        if stamp.weekday() < 5:
            rows.append({"at": stamp.isoformat(), "symbol": symbol, "close": 100 + len(rows) * step,
                         "synthetic": True, "unit": "CNY", "adjustment": adjustment,
                         "available_at": stamp.isoformat() + "T15:05:00+08:00"})
    result = market_quality.project(rows, symbol, cutoff, cutoff.date(), historical=False, default_adjustment="unknown")
    return {**result, "source": "合成行情", "collected_at": cutoff.isoformat(), "fallback": False}


class ComparableTemplatesTests(unittest.TestCase):
    setUp = library.TemplateLibraryTests.setUp
    tearDown = library.TemplateLibraryTests.tearDown
    access = library.TemplateLibraryTests.access
    submit = library.TemplateLibraryTests.submit
    terminal = library.TemplateLibraryTests.terminal
    result = library.TemplateLibraryTests.result
    events = library.TemplateLibraryTests.events
    catalog = library.TemplateLibraryTests.catalog
    start = library.TemplateLibraryTests.start

    def run_bars(self, flow, bars, **params):
        with patch(MARKET, side_effect=bars) as market:
            task = self.terminal(self.start(flow, **params))
        self.assertEqual(market.call_count, len(bars))
        self.assertEqual(task["status"]["state"], "completed", (flow["id"], task["metadata"].get("error")))
        self.assertFalse(any(event["kind"] in ("mail", "model") for event in self.events(task)))
        return task, research.ResearchWorkflowTests.reply(task), self.result(task)

    def test_side_by_side_comparison_discloses_why_a_pair_is_not_comparable(self):
        self.access()
        flow = self.catalog()["stock-market-snapshot"]
        other = {**BARS, "symbol": SYMBOLS[1], "source": "样例对照",
                 "closes": [("2025-11-25", 100), ("2025-11-26", 100)]}
        for change, reason in [
            ({"symbol": SYMBOLS[0]}, "同一证券"), ({"basis": "前复权", "adjustment": "qfq"}, "复权口径"),
            ({"basis": "未确认复权口径", "adjustment": "unknown"}, "复权口径"),
            ({"unit": None}, "价格单位"), ({"synthetic": False}, "合成与实测"),
            ({"synthetic": None}, "真实性未声明"),
        ]:
            with self.subTest(reason=reason):
                benchmark = "sh600519" if "symbol" in change else SYMBOLS[1]
                _, reply, receipt = self.run_bars(flow, [BARS, {**other, **change}], symbol=SYMBOLS[0],
                                                   benchmark=benchmark, chart=False)
                self.assertIn(reason, reply)
                self.assertIn(reason, receipt["comparison"])
                self.assertIn("样例对照", reply)
                self.assertIn("合成数据", reply)
                self.assertNotIn("强于对照", reply)
                self.assertNotIn("弱于对照", reply)
                self.assertNotIn("涨跌相同", reply)
        _, reply, receipt = self.run_bars(flow, [BARS, other], symbol=SYMBOLS[0], benchmark=SYMBOLS[1], chart=False)
        self.assertIn("强于对照", receipt["comparison"])
        self.assertIn("不复权", reply)
        self.assertIn("合成数据", reply)

    def test_missing_price_units_or_provenance_are_not_invented(self):
        self.access()
        flow = self.catalog()["stock-market-snapshot"]
        _, reply, receipt = self.run_bars(flow, [research.BARS], symbol=SYMBOLS[0], chart=False)
        self.assertIn("单位未声明", reply)
        self.assertNotIn("1490.0 元", reply)
        self.assertIn("真实性未声明", reply)
        self.assertNotIn("benchmark", receipt["quotes"])

    def test_two_full_projected_windows_fit_the_receipt_and_use_the_selected_period(self):
        self.access()
        flow = self.catalog()["stock-market-snapshot"]
        bars = [projected_series(SYMBOLS[0]), projected_series(SYMBOLS[1], step=0)]
        self.assertEqual([len(value["observations"]) for value in bars], [20, 20])
        _, reply, receipt = self.run_bars(flow, bars, symbol=SYMBOLS[0], benchmark=SYMBOLS[1], chart=False)
        self.assertIn("强于对照", reply)
        self.assertEqual(receipt["quotes"]["primary"]["period_change_pct"], 19)
        self.assertEqual(receipt["quotes"]["benchmark"]["period_change_pct"], 0)
        for item in receipt["quotes"].values():
            self.assertEqual(len(item["closes"]), 20)
            self.assertNotIn("observations", item)

    def test_watchlist_does_not_count_mixed_or_unverified_quotes(self):
        self.access()
        flow = self.catalog()["stock-watchlist"]
        bars = [{**BARS, "symbol": symbol} for symbol in SYMBOLS]
        for field, value, reason in (("synthetic", False, "合成与实测"), ("synthetic", None, "真实性未声明"),
                                     ("unit", None, "价格单位")):
            with self.subTest(field=field, value=value):
                sample = [bars[0], {**bars[1], field: value}, bars[2]]
                _, reply, receipt = self.run_bars(flow, sample, first=SYMBOLS[0], second=SYMBOLS[1], third=SYMBOLS[2])
                self.assertIn(reason, reply)
                self.assertIn(reason, receipt["summary"])
                self.assertNotIn("上涨 3 只", reply)
                self.assertIn("合成数据", reply)

    def test_watchlist_accepts_aligned_backward_adjustment_only_when_all_three_match(self):
        self.access()
        flow = self.catalog()["stock-watchlist"]
        bars = [projected_series(symbol, adjustment="hfq") for symbol in SYMBOLS]
        for third, expected in [("hfq", "上涨 3 只"), ("qfq", "复权口径不同或未知")]:
            with self.subTest(adjustment=third):
                bars[2] = projected_series(SYMBOLS[2], adjustment=third)
                _, reply, receipt = self.run_bars(flow, bars, first=SYMBOLS[0], second=SYMBOLS[1], third=SYMBOLS[2])
                self.assertIn(expected, reply)
                self.assertIn(expected, receipt["summary"])
                self.assertIn("后复权", reply)
                if third != "hfq":
                    self.assertNotIn("上涨 3 只", reply)

    def test_full_watchlist_keeps_original_observations_without_copying_them_into_the_calculation(self):
        self.access()
        flow = self.catalog()["stock-watchlist"]
        bars = [projected_series(name) for name in SYMBOLS]
        _, reply, receipt = self.run_bars(flow, bars, first=SYMBOLS[0], second=SYMBOLS[1], third=SYMBOLS[2])
        self.assertIn("上涨 3 只", reply)
        for row, key in zip(bars, ("first", "second", "third"), strict=True):
            self.assertEqual(receipt[key]["observations"], row["observations"])
            self.assertEqual(len(receipt[key]["closes"]), 20)

    def test_precise_adjusted_pairs_fit_without_duplicating_twenty_detailed_points(self):
        self.access()
        flow = self.catalog()["stock-market-snapshot"]
        bars = [{**projected_series(symbol, step=step, adjustment="qfq"), "source": "合成行情" * 15}
                for symbol, step in zip(SYMBOLS[:2], (0.1234567890123, 0.01234567890123), strict=True)]
        _, reply, receipt = self.run_bars(flow, bars, symbol=SYMBOLS[0], benchmark=SYMBOLS[1], chart=False)
        self.assertIn("强于对照", reply)
        for key in ("primary", "benchmark"):
            self.assertEqual(len(receipt["quotes"][key]["closes"]), 20)

    def test_threshold_includes_exact_decimal_equalities_without_rounding_near_misses(self):
        self.access()
        flow = self.catalog()["stock-close-alert"]
        for previous, latest, limit, expected in [
            (2.2, 2.31, "5", "达到阈值"), (2.6, 2.47, "5", "达到阈值"),
            (2.5, 2.55, "2", "达到阈值"), (35.0, 33.95, "3", "达到阈值"),
            (1.1, 1.21, "10", "达到阈值"), (2.2, 2.309999, "5", "未达到阈值"),
            (2.6, 2.470001, "5", "未达到阈值"),
        ]:
            with self.subTest(previous=previous, latest=latest):
                sample = {**BARS, "closes": [("2025-11-25", previous), ("2025-11-26", latest)]}
                _, reply, receipt = self.run_bars(flow, [sample], symbol=SYMBOLS[0], threshold=limit)
                self.assertEqual(receipt["status"], expected)
                self.assertIn("合成数据", reply)
                self.assertIn("不复权", reply)

    def test_history_uses_frozen_graph_and_owner_after_template_changes(self):
        self.access()
        key = "stock-market-snapshot"
        current = self.catalog()[key]
        old = deepcopy(current)
        old["graph"]["nodes"][-1]["data"]["label"] = "旧版回执"
        old["revision"] = old["graph_version"] = identity(old["graph"])
        with patch.dict(workflow_chat.BUILTIN_DEFINITIONS, {key: lambda: deepcopy(old)}):
            task, _, result = self.run_bars(old, [BARS], symbol=SYMBOLS[0], chart=False)
        self.assertNotEqual(old["revision"], current["revision"])
        path = f"{BASE}/{key}/runs"
        with patch(MARKET, side_effect=AssertionError("回放不得请求行情")):
            stale = self.client.post(path, headers=MODE, json={"revision": old["revision"], "key": uuid.uuid4().hex,
                                                              "message": "过时版本", "parameters": {"symbol": SYMBOLS[0]}})
            self.assertEqual(stale.status_code, 404)
            url = path + "/" + task["id"]
            restored = self.client.get(url, headers=MODE).raise_for_status().json()["task"]
            self.assertEqual(self.result(restored), result)
            self.assertEqual(restored["metadata"]["workflow"]["flow"]["revision"], old["revision"])
            self.assertEqual(restored["metadata"]["workflow"]["graph"]["nodes"][-1]["data"]["label"], "旧版回执")
            self.access()
            self.assertEqual(self.client.get(url, headers=MODE).status_code, 404)
