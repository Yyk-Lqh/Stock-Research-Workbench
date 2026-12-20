"""Ordinary and expert market lookups share the same historical data boundary."""
import unittest
from datetime import datetime, timedelta
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, patch

from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.analysis import validate_analysis
from stock_predict_mailer.agent_service.contracts import instant
from stock_predict_mailer.control import analysis_tools, expert_tools, finance_tools, market_context, workflow_stock
from stock_predict_mailer.control.execution import Progress
from stock_predict_mailer.control.orchestrator import Orchestrator, a2a_task
from stock_predict_mailer.core import write_json
from stock_predict_mailer.plugins.builtin.eastmoney import EastmoneySource
from stock_predict_mailer.plugins.builtin.market import TencentSource
from test_control import Fixture
from test_market_quality import bar

ISSUED = datetime.fromisoformat("2026-03-24T15:15:00+08:00")


class MarketEvidenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch("stock_predict_mailer.agent_service.contracts.utcnow", return_value=ISSUED))
        self.fixture = Fixture()
        self.addCleanup(self.fixture.close)
        self.store = self.fixture.store
        self.engine = Orchestrator(self.store)
        self.owner = self.engine.memory.create_owner()["owner"]
        self.prediction = {**MockPredictionAdapter().fetch(), "generated_at": ISSUED.isoformat(),
                           "valid_until": (ISSUED + timedelta(hours=1)).isoformat(), "subject": "600519.SH"}
        for binding in (market_context.TOOL, workflow_stock.TOOL, finance_tools.PERFORMANCE):
            analysis_tools.install(self.store, self.owner, binding, True)
        write_json(self.store.root / "market.json", {"sources": ["market_tencent", "market_eastmoney"]})
        self.first = self.enterContext(patch.object(TencentSource, "bars", side_effect=OSError("sensitive upstream")))
        self.backup = self.enterContext(patch.object(EastmoneySource, "bars"))
        self.rows = [bar("2026-03-20", 93), bar("2026-03-23", 99), bar("2026-03-24", 115),
                     bar("2026-03-25", 98765)]
        self.backup.return_value = self.rows

    def request(self, *, expert=False):
        raw = {"prediction": self.prediction, "complexity": "simple"}
        if expert:
            raw.update(expert_id="technical", expert_market=True)
        else:
            raw["market_subject"] = "sh600519"
        request = self.engine.prepare(raw, self.owner)
        request["_owner"] = self.owner
        bindings = [workflow_stock.TOOL if expert else market_context.TOOL, finance_tools.PERFORMANCE]
        request["_installed_tools"] = analysis_tools.freeze(self.store, self.owner, bindings, request)
        return request

    async def ordinary(self, tid):
        task = await self.engine.execute(tid, self.request())
        self.assertEqual(task["status"]["state"], "completed", task["status"])
        report = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        validate_analysis(report)
        return report

    async def expert(self, tid):
        data = {"prediction": self.prediction}
        request = self.request(expert=True)
        self.store.task(tid, a2a_task(tid, "working", mode="standard"))
        budget = SimpleNamespace(check=Mock(), reserve=Mock(), deadline=monotonic()+10, limits={"max_tool_calls": 2})
        budget.progress = Progress(self.store, tid, budget)
        tool = {"daily_bars": (workflow_stock.TOOL, "沪深日线")}
        return await expert_tools.lookup(self.engine, "daily_bars", {"subject": "600519.SH"},
                                         tool, data, budget, 1, request)

    def event(self, tid):
        result, = [event for event in self.store.events(tid) if event["kind"] == "market_observation"]
        self.assertTrue(result["fallback"])
        self.assertEqual(result["source"], "东方财富行情")
        self.assertEqual(result["quality"]["fallback_reasons"], ["provider_error"])
        self.assertEqual(result["quality"]["excluded_future"], 1)
        self.assertEqual(result["basis"], "不复权")
        self.assertEqual(result["available_at"], "2026-03-24T07:10:00+00:00")
        self.assertEqual(result["observed_at"], "2026-03-24T07:00:00+00:00")
        self.assertGreater(instant(result["collected_at"]), ISSUED)
        self.assertNotIn("sensitive upstream", str(result))
        self.assertNotIn("98765", str(result))
        return result

    async def test_general_keeps_real_observation_and_release_not_query_time(self):
        result = await self.ordinary("ordinary")
        close = next(f for f in result["facts"] if f["id"] == market_context.TOOL + ":close")
        self.assertEqual((close["observed_at"], close["available_at"]),
                         ("2026-03-24T07:00:00+00:00", "2026-03-24T07:10:00+00:00"))
        self.assertEqual(close["value"], 115)
        self.assertIn("备用来源", close["source"])
        self.assertNotIn("98765", str(result))
        self.assertTrue(all(r["synthetic"] is True for r in result["tool_receipts"]))
        self.assertIn("备用来源", result["tool_receipts"][0]["source"])
        self.assertIs(self.event("ordinary")["synthetic"], True)

    async def test_expert_preserves_evidence_and_exclusion_dates(self):
        result = await self.expert("expert")
        self.assertEqual(result["status"], "returned", result)
        self.assertEqual(result["data"]["closes"][-1], ("2026-03-24", 115))
        self.assertNotIn("98765", str(result))
        self.assertIn("备用来源", result["source"])
        evidence = self.event("expert")
        for field in ("basis", "collected_at", "available_at", "observed_at", "fallback", "quality"):
            self.assertEqual(result["data"]["market"][field], evidence[field])

    async def test_real_prediction_rejects_unknown_or_synthetic_evidence_before_indicators(self):
        self.prediction["synthetic"] = False
        for index, field in enumerate(("synthetic", "available_at", "unit", "symbol", "mixed")):
            rows = [{**r, "synthetic": field == "mixed"} for r in self.rows]
            if field != "mixed":
                for row in rows:
                    row.pop(field)
            self.backup.return_value = rows
            with self.subTest(field=field):
                result = await self.ordinary("unverified" + str(index))
                self.assertEqual(result["tool_receipts"][0]["status"], "failed")
                self.assertEqual(result["tool_receipts"][1]["status"], "empty")
                self.assertEqual(result["facts"], [])
                self.assertNotIn("observed", str(result.get("charts", [])))
                receipt = await self.expert("unverified-expert" + str(index))
                self.assertEqual(receipt["status"], "failed", receipt)
                self.assertNotIn("data", receipt)

    async def test_confirmed_real_input_and_synthetic_prediction_cannot_cross(self):
        self.backup.return_value = [{**row, "synthetic": False} for row in self.rows]
        result = await self.ordinary("synthetic")
        self.assertEqual(result["tool_receipts"][0]["code"], "MARKET_KIND_MISMATCH")
        self.assertFalse(result["facts"])
        self.prediction["synthetic"] = False
        confirmed = await self.ordinary("real")
        self.assertEqual(confirmed["facts"][0]["value"], 115)
        self.assertTrue(all(r["synthetic"] is False for r in confirmed["tool_receipts"]))
        self.assertIs(self.event("real")["synthetic"], False)

    async def test_old_synthetic_closes_are_chart_data_only(self):
        self.backup.return_value = self.rows[:2]
        result = await self.ordinary("old")
        self.assertFalse(any(f["id"] == market_context.TOOL + ":close" for f in result["facts"]))
        self.assertIn("STALE_CONTEXT", str(result["limitations"]))
        self.assertEqual(result["charts"][0]["series"]["observed"]["points"][-1]["value"], 99)
        self.prediction["synthetic"] = False
        self.backup.return_value = [{**row, "synthetic": False} for row in self.rows[:2]]
        report = await self.ordinary("stale-real")
        self.assertFalse(report["facts"])
        self.assertEqual(report["tool_receipts"][0]["code"], "STALE_CONTEXT")
        self.assertEqual((await self.expert("stale-expert"))["code"], "STALE_CONTEXT")

    async def test_legacy_missing_provenance_is_only_for_explicit_demos(self):
        legacy = {"status": "ok", "source": "旧版演示", "closes": [("2026-03-23", 10), ("2026-03-24", 15)]}
        with patch.object(workflow_stock, "daily_bars", return_value=legacy):
            demo = await self.ordinary("legacy")
            self.assertEqual(demo["tool_receipts"][0]["status"], "returned")
            self.assertIs(demo["tool_receipts"][0]["synthetic"], True)
            self.assertIn("MARKET_DEMO_ONLY", str(demo["limitations"]))
            self.assertFalse(any(f["id"] == market_context.TOOL + ":close" for f in demo["facts"]))
            self.prediction["synthetic"] = False
            rejected = await self.ordinary("no-declarations")
            self.assertEqual(rejected["tool_receipts"][0]["status"], "failed")
            self.assertFalse(rejected["facts"])

    async def test_uninstall_during_primary_failure_stops_secondary_before_disclosure(self):
        for binding in (market_context.TOOL, workflow_stock.TOOL):
            def remove(*args, binding=binding):
                analysis_tools.install(self.store, self.owner, binding, False)
                raise OSError("主来源不可用")

            self.first.side_effect = remove
            with self.subTest(binding=binding):
                if binding == market_context.TOOL:
                    receipt = (await self.ordinary("withdrawn"))["tool_receipts"][0]
                else:
                    receipt = await self.expert("expert-withdrawn")
                self.assertEqual(receipt["code"], "PERMISSION_DENIED")
                self.backup.assert_not_called()

    async def test_legacy_expert_demo_still_excludes_undisclosed_future_prices(self):
        legacy = {"status": "ok", "source": "旧版演示", "synthetic": True,
                  "closes": [("2026-03-23", 10), ("2026-03-24", 15), ("2026-03-25", 98765)]}
        with patch.object(workflow_stock, "daily_bars", return_value=legacy):
            result = await self.expert("legacy-expert")
        self.assertNotIn("98765", str(result))
        self.assertEqual(result["code"], "MARKET_DEMO_ONLY")
        self.assertEqual(result["as_of"], "2026-03-24")
        self.assertEqual(result["data"]["closes"], [("2026-03-23", 10), ("2026-03-24", 15)])
