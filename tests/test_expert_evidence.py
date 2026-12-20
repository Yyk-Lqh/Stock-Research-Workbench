"""An expert must not continue with revoked, post-forecast or synthetic MCP facts."""
import unittest
from datetime import timedelta
from unittest.mock import patch

import test_expert_installation_tools as examples
from stock_predict_mailer.agent_service.contracts import instant, utcnow
from stock_predict_mailer.control import analysis_tools


class ExpertEvidenceTests(unittest.IsolatedAsyncioTestCase):
    setUp = examples.ExpertNativeToolTests.setUp
    reply = examples.ExpertNativeToolTests.reply
    run_case = examples.ExpertNativeToolTests.run_case
    install_context = examples.ExpertNativeToolTests.install_context

    def context(self, *, synthetic=True, source="隔离测试", delay=False):
        issued = instant(self.prediction["generated_at"])
        release = issued + timedelta(seconds=int(delay))
        return {"schema_version": "1", "context_id": "evidence", "subject": self.prediction["subject"],
                "synthetic": synthetic, "facts": [{"id": "evidence:price", "name": "收盘价", "value": 110,
                                                     "unit": "CNY", "source": source,
                                                     "observed_at": issued.isoformat(), "available_at": release.isoformat()}]}

    async def rejected(self, tid, expected, **kwargs):
        analysis = await self.run_case(tid, "research-notes", **kwargs)
        receipt, = analysis["expert_tools"]
        self.assertEqual(receipt["status"], "failed")
        self.assertEqual(receipt["code"], expected)
        self.assertNotIn("data", receipt)
        self.assertNotIn("evidence:price", str(analysis))
        self.assertNotIn("evidence:price", str(self.provider.requests))

    async def test_user_uninstall_during_expert_read_blocks_result(self):
        await self.install_context()

        async def uninstalled(*args, **kwargs):
            kwargs["before_call"]()
            analysis_tools.install(self.f.store, self.owner, self.binding, False)
            return self.context()

        with patch.object(self.engine.mcp, "call", side_effect=uninstalled):
            await self.rejected("user-revoked", "PERMISSION_DENIED", installed=[self.binding])

    async def test_main_permission_revoked_while_expert_waits(self):
        async def revoked(*args, **kwargs):
            kwargs["before_call"]()
            changed = self.f.store.settings()
            changed["agents"]["main"]["tools"] = []
            self.f.store.save_settings(changed)
            return self.context()

        with patch.object(self.engine.mcp, "call", side_effect=revoked):
            await self.rejected("main-revoked", "PERMISSION_DENIED")

    async def test_optional_as_of_does_not_authorize_late_evidence(self):
        self.prediction["generated_at"] = (utcnow() - timedelta(minutes=3)).isoformat()
        with patch.object(self.engine.mcp, "call", return_value=self.context(delay=True)):
            await self.rejected("after-issue", "TOOL_FUTURE_DATA")

    async def test_static_synthetic_and_mock_markers_cannot_supply_real_analysis(self):
        self.prediction["synthetic"] = False
        for tid, declaration, source in (("real", True, "隔离测试"), ("hidden", False, "mock-adapter")):
            with self.subTest(marker=tid), patch.object(
                    self.engine.mcp, "call", return_value=self.context(synthetic=declaration, source=source)):
                await self.rejected(tid, "TOOL_SYNTHETIC_MISMATCH")

    async def test_unmarked_context_cannot_be_treated_as_real_and_declared_kinds_must_match(self):
        with patch.object(self.engine.mcp, "call", return_value=self.context(synthetic=False)):
            await self.rejected("different", "TOOL_SYNTHETIC_MISMATCH")
        self.prediction["synthetic"] = False
        unknown = self.context()
        unknown.pop("synthetic")
        with patch.object(self.engine.mcp, "call", return_value=unknown):
            await self.rejected("unknown", "TOOL_UNVERIFIED")
        with patch.object(self.engine.mcp, "call", return_value=self.context(synthetic=False)):
            accepted = await self.run_case("declared", "research-notes")
            self.assertEqual(accepted["expert_tools"][0]["status"], "returned")
            self.assertIs(accepted["expert_tools"][0]["synthetic"], False)
