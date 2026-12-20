"""A child can only spend within its own and the shared task allowance."""
import json
import unittest
from unittest.mock import patch

import test_control as console
import test_role_tools as roles
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.models import Budget, ModelAdapter, RoleBudget


class RoleCostTests(unittest.TestCase):
    def setUp(self):
        self.fixture = console.Fixture()
        self.addCleanup(self.fixture.close)
        self.store = self.fixture.store
        self.limits = self.fixture.settings["limits"]

    def test_nullable_legacy_settings_and_strict_bounds(self):
        old = self.store.settings()
        for conf in old["agents"].values():
            conf.pop("budget_usd", None)
        with self.store.db() as con:
            con.execute("UPDATE state SET body=? WHERE id='settings'", (json.dumps(old),))
        current = self.store.settings()
        self.assertTrue(all(c["budget_usd"] is None for c in current["agents"].values()))
        for field in (None, 0, .025, 100):
            current["agents"]["risk"]["budget_usd"] = field
            saved = self.store.save_settings(current)
            self.assertEqual(saved["agents"]["risk"]["budget_usd"], field)
        for invalid in (-.001, 100.01, "1", True, False, float("inf"), float("nan")):
            current["agents"]["risk"]["budget_usd"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ServiceError):
                self.store.save_settings(current)
        current["agents"]["risk"]["budget_usd"] = None
        current["agents"]["main"]["budget_usd"] = 0
        with self.assertRaises(ServiceError):
            self.store.save_settings(current)

    def test_cost_ceiling_and_retry_do_not_charge_rejected_calls(self):
        parent = Budget({**self.limits, "budget_usd": .05})
        risk = RoleBudget(parent, {"budget_usd": .03})
        advice = RoleBudget(parent, {"budget_usd": 1})
        risk.reserve(.01)
        risk.reserve(.02)
        with self.assertRaises(ServiceError) as denied:
            risk.reserve(.001)
        self.assertEqual(denied.exception.code, "ROLE_BUDGET_EXHAUSTED")
        self.assertEqual((parent.calls, risk.calls), (2, 2))
        self.assertEqual(risk.usage()["reserved_usd"], .03)
        self.assertEqual(advice.usage()["budget_usd"], .05)
        with self.assertRaises(ServiceError) as shared:
            advice.reserve(.03)
        self.assertEqual(shared.exception.code, "BUDGET_EXHAUSTED")
        self.assertEqual(advice.calls, 0)
        advice.reserve(.02)
        self.assertEqual(parent.snapshot()["reserved_usd"], .05)
        self.assertEqual(parent.calls, 3)
        with self.assertRaises(ServiceError):
            parent.reserve(1e-20)
        parent.reserve(0)
        self.assertEqual(parent.calls, 4)

    def test_zero_rejects_even_tiny_positive_costs_while_free_calls_still_work(self):
        parent = Budget(self.limits)
        zero = RoleBudget(parent, {"budget_usd": 0})
        zero.reserve()
        for role in (zero, Budget({**self.limits, "budget_usd": 0})):
            with self.subTest(role=type(role).__name__), self.assertRaises(ServiceError):
                role.reserve(1e-15)
        self.assertEqual((zero.calls, parent.calls), (1, 1))
        self.assertEqual(zero.usage()["reserved_usd"], 0)
        for cost in (None, False, -1, float("inf"), float("nan")):
            with self.subTest(cost=cost), self.assertRaises(ServiceError):
                zero.reserve(cost)
        self.assertEqual((zero.calls, parent.calls), (1, 1))

    def test_unconfigured_zero_cost_usage_remains_backwards_compatible(self):
        parent = Budget(self.limits)
        leaf = RoleBudget(parent, {})
        leaf.reserve()
        self.assertEqual(set(leaf.usage()), {"calls", "max_calls", "timeout_seconds"})
        leaf.reserve(.01)
        self.assertNotIn("budget_usd", leaf.usage())
        self.assertEqual(leaf.usage()["reserved_usd"], .01)


class RoleBillingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = roles.RoleToolTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.f.close)
        self.store = self.fixture.store
        self.settings = self.store.settings()

    def priced(self, *, price=1.0):
        return self.store.put("models", {
            "name": "Local contract", "provider": "openai_compatible", "model": "mock-contract",
            "base_url": "http://127.0.0.1:1/v1", "api_key": "mock-key",
            "input_usd_per_million": price, "output_usd_per_million": price,
        })["id"]

    async def test_known_and_unknown_prices_are_checked_before_any_model_request(self):
        data = {"prediction": MockPredictionAdapter().fetch(), "facts": []}
        for price, code in ((None, "PRICE_REQUIRED"), (1.0, "ROLE_BUDGET_EXHAUSTED")):
            mid = self.priced(price=price)
            parent = Budget(self.settings["limits"])
            leaf = RoleBudget(parent, {"budget_usd": 0})
            with self.subTest(price=price), patch("stock_predict_mailer.control.models.request_json") as send:
                with self.assertRaises(ServiceError) as denied:
                    await ModelAdapter(self.store).generate(mid, "risk", data, self.settings, leaf)
                self.assertEqual(denied.exception.code, code)
                send.assert_not_awaited()
                self.assertEqual((parent.calls, leaf.calls), (0, 0))

    async def test_unaffordable_assigned_model_blocks_tool_read_without_affecting_siblings(self):
        mid = self.priced()
        self.settings["agents"]["risk"].update(model_id=mid, budget_usd=0)
        self.store.save_settings(self.settings)
        binding = self.fixture.plan["risk"]
        with patch.object(self.fixture.engine.mcp, "call") as read, patch(
                "stock_predict_mailer.control.models.request_json") as send:
            tid, output = await self.fixture.execute(tools=[binding], role_tools={"risk": binding})
        read.assert_not_awaited()
        send.assert_not_awaited()
        risk = next(c for c in output["children"] if c["role"] == "risk")
        self.assertEqual(risk["error"], "ROLE_BUDGET_EXHAUSTED")
        self.assertEqual(risk["usage"]["calls"], 0)
        self.assertEqual(risk["usage"]["budget_usd"], 0)
        self.assertEqual(output["usage"]["calls"], 4)
        self.assertTrue(any(event.get("step") == "risk" and event.get("status") == "degraded" and
                            event["role_usage"] == risk["usage"] for event in self.store.events(tid)))

    async def test_remote_ceiling_frozen_at_submission_and_new_task_uses_new_role_limit(self):
        endpoint = self.store.put("agents", {"name": "Async test", "url": "http://127.0.0.1:1/a2a/advice",
                                             "cost_ceiling_usd": .02})
        self.settings["agents"]["advice"].update(endpoint_id=endpoint["id"], budget_usd=.01)
        self.store.save_settings(self.settings)
        tid, request, frozen = self.fixture.admit(tools=[], role_tools={})
        self.settings["agents"]["advice"]["budget_usd"] = .02
        self.store.save_settings(self.settings)

        async def success(url, payload, **kwargs):
            raw = {"conclusion_codes": ["VERIFY"], "uncertainty_codes": [], "delegate_roles": [],
                   "evidence_ids": ["prediction:" + request["prediction"]["prediction_id"]]}
            return {"jsonrpc": "2.0", "id": payload["id"],
                    "result": {"kind": "task", "id": "local-advice", "status": {"state": "completed"},
                               "artifacts": [{"parts": [{"kind": "data", "data": raw}]}]}}

        with patch("stock_predict_mailer.control.a2a.request_json", side_effect=success) as rpc:
            task = await self.fixture.engine.execute(tid, request, frozen_settings=frozen)
            rpc.assert_not_awaited()
            blocked = task["artifacts"][0]["parts"][0]["data"]
            self.assertEqual(blocked["children"][2]["error"], "ROLE_BUDGET_EXHAUSTED")
            self.assertEqual(blocked["usage"]["reserved_usd"], 0)
            _, current = await self.fixture.execute(tools=[], role_tools={})
            self.assertEqual(rpc.await_count, 1)
        self.assertEqual(current["children"][2]["usage"]["reserved_usd"], .02)
        self.assertEqual(current["usage"]["reserved_usd"], .02)
        self.assertEqual(current["analysis"]["status"], "ok")
