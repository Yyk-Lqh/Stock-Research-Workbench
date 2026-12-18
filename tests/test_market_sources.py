"""Ordinary source settings must never fetch quotes or carry old consent forward."""
import unittest
from unittest.mock import patch

import test_mode_isolation as modes
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import market_context, workflow_stock
from stock_predict_mailer.core import write_json

PATH = "/api/memory/tools"
TOOL = PATH + "/" + market_context.TOOL


class MarketSourceTests(unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown
    owner = modes.ModeIsolationTests.owner
    terminal = modes.ModeIsolationTests.terminal

    def catalog(self, method="GET"):
        path = PATH if method == "GET" else TOOL
        result = self.client.request(method, path, headers=modes.STANDARD).raise_for_status().json()
        entry = next(t for t in result["tools"] if t["id"] == market_context.TOOL)
        self.assertNotIn("installation", entry)
        return result["market"], entry

    def configure(self, **data):
        write_json(self.server.store.root / "market.json", data)

    def test_readonly_capabilities_are_not_a_connectivity_probe(self):
        self.owner()
        self.configure(sources=["market_sina"], refresh_seconds=22)
        with patch("stock_predict_mailer.plugins.builtin.market.SinaSource.quotes", side_effect=AssertionError):
            info, item = self.catalog("PUT")
        self.assertEqual(info["refresh_seconds"], 22)
        self.assertEqual(info["sources"], [{"label": "新浪行情", "quotes": True, "bars": False}])
        self.assertFalse(item["available"])
        self.assertIn("历史收盘价", item["reason"])
        for sources in ([], ["private-value"], ["market_sina", "market_sina"]):
            self.configure(sources=sources)
            info, item = self.catalog()
            self.assertNotIn("private-value", str(info))
            self.assertFalse(item["available"])
        self.configure(enabled=False)
        self.assertFalse(self.catalog()[0]["enabled"])

    def test_malformed_settings_cannot_authorize_default_analysis_sources(self):
        self.owner()
        self.catalog("PUT")
        for invalid in ('{', '[]', '{"enabled": "false"}', '{"sources": null}'):
            with self.subTest(raw=invalid):
                (self.server.store.root / "market.json").write_text(invalid, encoding="utf8")
                info, item = self.catalog()
                self.assertEqual(info["sources"], [])
                self.assertFalse(item["available"])
                with patch.object(workflow_stock.registry, "resolve", side_effect=AssertionError):
                    with self.assertRaises(ValueError):
                        workflow_stock.daily_bars(self.server.store.root, "sh600519", 1,
                                                  approved_sources=workflow_stock.registry.DEFAULT_MARKET_SOURCES)

    def test_source_receipts(self):
        self.owner()
        initial = self.catalog("PUT")[1]["market_revision"]
        self.assertEqual(self.catalog("PUT")[1]["market_revision"], initial)
        body = {"tool_selection": "installed", "tools": [market_context.TOOL], "market_revision": initial,
                "market_subject": "SH600519", "prediction": {**MockPredictionAdapter().fetch(), "subject": "600519.SH"}}

        def submit():
            return self.client.post("/api/tasks", headers=modes.STANDARD, json=body)

        with patch.object(workflow_stock, "daily_bars", return_value={"status": "unavailable"}) as provider:
            self.configure(sources=["market_tencent"])
            self.assertIn("重新授权", submit().text)
            body["market_revision"] = self.catalog()[1]["market_revision"]
            self.catalog("DELETE")
            current = self.catalog("PUT")[1]["market_revision"]
            self.assertIn("重新授权", submit().text)
            provider.assert_not_called()
            body["market_revision"] = current
            tid = submit().raise_for_status().json()["id"]
            self.terminal(tid, modes.STANDARD)
            provider.assert_called_once()
            self.assertEqual(provider.call_args.kwargs["approved_sources"], ("market_tencent",))
            self.owner()
            self.assertNotIn("market_revision", self.catalog()[1])
            self.assertIn("未安装", submit().text)
            provider.assert_called_once()

    def test_changed_chain_refused_before_provider_selection(self):
        self.configure(sources=["market_tencent"])
        with patch.object(workflow_stock.registry, "resolve", side_effect=AssertionError):
            with self.assertRaisesRegex(ServiceError, "来源已变更"):
                workflow_stock.daily_bars(self.server.store.root, "sh600519", 1, approved_sources=("market_sina",))
