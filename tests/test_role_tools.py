"""Round-scoped, read-only assignments on isolated local agents."""
import asyncio
import json
import threading
import unittest
from unittest.mock import patch

from mock_tool_review import review_context
from stock_predict_mailer.agent_service.adapters import MockContextAdapter, MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_tools
from stock_predict_mailer.control.orchestrator import Orchestrator
from test_control import Fixture


class RoleToolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.store = self.f.store
        self.engine = Orchestrator(self.store)
        self.owner = self.engine.memory.create_owner()["owner"]
        self.plan = {}
        for role in ("prediction", "risk"):
            service = self.f.mcp()
            review_context(self.store, service)
            binding = service["id"] + ":get_context"
            self.plan[role] = binding
            analysis_tools.install(self.store, self.owner, binding, True)
            self.f.settings["agents"][role]["tools"] = [binding]
        self.f.settings["agents"]["main"]["tools"] = list(self.plan.values())
        self.store.save_settings(self.f.settings)
        self.raw = {"prediction": MockPredictionAdapter().fetch(), "complexity": "complex",
                    "tools": list(self.plan.values()), "tool_selection": "installed", "role_tools": self.plan}

    def admit(self, **fields):
        with patch.object(self.engine, "_launch") as launch:
            self.engine.submit({**self.raw, **fields}, self.owner)
        tid, request, _, settings = launch.call_args.args
        return tid, request, settings

    async def execute(self, event=None, **fields):
        tid, request, settings = self.admit(**fields)
        task = await self.engine.execute(tid, request, event, frozen_settings=settings)
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        return tid, task["artifacts"][0]["parts"][0]["data"]

    def revoke(self, role):
        current = self.store.settings()
        current["agents"][role]["tools"] = []
        self.store.save_settings(current)

    def response(self, sid, arguments):
        result = MockContextAdapter().fetch()
        result["subject"] = arguments["subject"]
        fact = result["facts"][0]
        fact["id"] = next(role for role, key in self.plan.items() if key.startswith(sid + ":")) + "-fact"
        return {**result, "facts": [fact]}

    async def test_parallel_scoped_facts_and_merge(self):
        seen = {}
        gate = asyncio.Barrier(2)
        generate = self.engine.models.generate

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            await asyncio.wait_for(gate.wait(), 3)
            return self.response(sid, arguments)

        async def model(mid, role, data, settings, budget):
            key = "merge" if "peer_results" in data else role
            seen[key] = [fact["id"] for fact in data["facts"]]
            result = await generate(mid, role, data, settings, budget)
            if role in self.plan:
                result["evidence_ids"] = [role + "-fact"] * 2
            return result

        with patch.object(self.engine.mcp, "call", side_effect=call) as calls, patch.object(
                self.engine.models, "generate", side_effect=model):
            tid, result = await self.execute()
        self.assertEqual(calls.await_count, 2)
        self.assertEqual(seen["main"], [])
        self.assertEqual(seen["advice"], [])
        self.assertEqual(seen["merge"], ["prediction-fact", "risk-fact"])
        self.assertEqual([f["id"] for f in result["analysis"]["facts"]], seen["merge"])
        self.assertEqual(result["usage"]["calls"], 7)
        self.assertEqual([r["status"] for r in result["analysis"]["tool_receipts"]], ["returned", "returned"])
        for child in result["children"][:2]:
            role = child["role"]
            self.assertEqual(child["tools"], [self.plan[role]])
            self.assertEqual(seen[role], [role + "-fact"])
            self.assertEqual(child["result"]["evidence_ids"], seen[role])
        events = self.store.events(tid)
        self.assertCountEqual([e["step"] for e in events if e["kind"] == "tool_dispatch"], list(self.plan))
        self.assertEqual(sum(e["kind"] == "report" for e in events), 1)

    async def test_scope_requires_distinct_installed_read_grants_and_local_roles(self):
        for changes in ({"tools": []}, {"tool_selection": None}, {"complexity": "simple"},
                        {"reasoning_effort": "high"}, {"role_tools": {"main": self.plan["risk"]}},
                        {"role_tools": {"risk": self.plan["prediction"]}},
                        {"role_tools": dict.fromkeys(self.plan, self.plan["risk"])}, {"depth": 1}):
            with self.subTest(changes=changes), self.assertRaises(ServiceError):
                self.admit(**changes)
        other = self.engine.memory.create_owner()["owner"]
        with self.assertRaises(ServiceError):
            self.engine.submit(self.raw, other)
        with self.assertRaises(ServiceError):
            self.engine.submit({**self.raw, "workflow": {}}, self.owner)
        for change in ({"tools": [self.plan["risk"].split(":")[0] + ":send_email"]}, {"endpoint_id": "remote"}):
            settings = self.store.settings()
            settings["agents"]["risk"].update(change)
            with self.assertRaises(ServiceError):
                self.store.save_settings(settings)
        self.revoke("risk")
        with self.assertRaises(ServiceError):
            self.admit()

    async def test_revocation_during_discovery_or_return_discards_role_data(self):
        for when in ("discovery", "return"):
            self.store.save_settings(self.f.settings)

            async def call(sid, name, arguments, *, when=when, **hooks):
                if sid + ":" + name == self.plan["risk"]:
                    if when == "discovery":
                        self.revoke("risk")
                    hooks["before_call"]()
                    self.revoke("risk")
                else:
                    hooks["before_call"]()
                return self.response(sid, arguments)

            with self.subTest(when=when), patch.object(self.engine.mcp, "call", side_effect=call):
                tid, result = await self.execute()
                self.assertNotIn("risk-fact", json.dumps(result))
                self.assertIn("prediction-fact", json.dumps(result))
                failed = next(c for c in result["children"] if c["role"] == "risk")
                self.assertEqual(failed["error"], "PERMISSION_DENIED")
                receipt = result["analysis"]["tool_receipts"][1]
                self.assertEqual(receipt["status"], "failed")
                events = self.store.events(tid)
                self.assertEqual(sum(e["kind"] == "tool_dispatch" and e["step"] == "risk" for e in events),
                                 int(when == "return"))

    async def test_cancellation_while_tools_are_active_stops_models_and_merge(self):
        event = threading.Event()
        gate = asyncio.Barrier(2)

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            await asyncio.wait_for(gate.wait(), 3)
            event.set()
            return self.response(sid, arguments)

        tid, request, settings = self.admit()
        with patch.object(self.engine.mcp, "call", side_effect=call):
            task = await self.engine.execute(tid, request, event, frozen_settings=settings)
        self.assertEqual(task["status"]["state"], "canceled")
        events = self.store.events(tid)
        self.assertFalse(any(e["kind"] == "report" or e.get("step") == "merge" for e in events))
        self.assertFalse(any(e["kind"] == "model" and e.get("role") in self.plan for e in events))
        self.assertEqual(sum(e["kind"] == "tool" and e["status"] == "canceled" for e in events), 2)

    async def test_only_transient_errors_retry_within_shared_budget(self):
        attempts = []

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            attempts.append(sid)
            if attempts.count(sid) == 1:
                raise ServiceError("MCP_UNAVAILABLE", "PRIVATE_EXCEPTION", True)
            return self.response(sid, arguments)

        with patch.object(self.engine.mcp, "call", side_effect=call):
            tid, result = await self.execute()
        self.assertEqual(len(attempts), 4)
        self.assertEqual(result["usage"]["calls"], self.f.settings["limits"]["max_calls"])
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(self.store.events(tid)))
        self.assertEqual(result["analysis"]["status"], "degraded")
        self.assertEqual(len(result["analysis"]["facts"]), 2)

    async def test_model_change_or_contract_drift_drops_untrusted_result(self):
        async def call(sid, name, arguments, **hooks):
            if sid + ":" + name == self.plan["prediction"]:
                hooks["check_contract"]({"name": "get_context", "inputSchema": {"type": "object"}})
            hooks["before_call"]()
            current = self.store.settings()
            current["agents"]["risk"]["model_id"] = self.store.put("models", {"name": "Other"})["id"]
            self.store.save_settings(current)
            return self.response(sid, arguments)

        with patch.object(self.engine.mcp, "call", side_effect=call):
            _, result = await self.execute()
        self.assertEqual(result["analysis"]["facts"], [])
        self.assertEqual([r["code"] for r in result["analysis"]["tool_receipts"]],
                         ["TOOL_CONTRACT_CHANGED", "MODEL_PROFILE_CHANGED"])

    async def test_main_revocation_cascades_and_inflight_return_is_not_adopted(self):
        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            current = self.store.settings()
            current["agents"]["main"]["tools"] = []
            saved = self.store.save_settings(current)
            self.assertTrue(all(not conf["tools"] for conf in saved["agents"].values()))
            return self.response(sid, arguments)

        binding = self.plan["risk"]
        with patch.object(self.engine.mcp, "call", side_effect=call):
            _, result = await self.execute(tools=[binding], role_tools={})
        self.assertNotIn("risk-fact", json.dumps(result))
        self.assertEqual(result["analysis"]["tool_receipts"][0]["code"], "PERMISSION_DENIED")

    async def test_duplicate_facts_fold_and_conflicts_prevent_report(self):
        sample = self.response(self.plan["risk"].split(":")[0], {"subject": self.raw["prediction"]["subject"]})
        with patch.object(self.engine.mcp, "call", return_value=sample):
            _, result = await self.execute()
        self.assertEqual(len(result["analysis"]["facts"]), 1)
        tid, request, settings = self.admit()
        conflict = {**sample, "facts": [{**sample["facts"][0], "value": 9999}]}
        with patch.object(self.engine.mcp, "call", side_effect=[sample, conflict]):
            task = await self.engine.execute(tid, request, frozen_settings=settings)
        self.assertEqual(task["metadata"]["error"]["code"], "INVALID_TOOL_DATA")
        self.assertFalse(any(e["kind"] == "report" for e in self.store.events(tid)))

    async def test_revocation_in_merge_does_not_publish_a_report(self):
        original = self.engine.models.generate

        async def model(mid, role, data, settings, budget):
            if "peer_results" in data:
                self.revoke("risk")
            return await original(mid, role, data, settings, budget)

        tid, request, settings = self.admit()
        with patch.object(self.engine.mcp, "call", side_effect=lambda sid, name, args, **kw: self.response(sid, args)), patch.object(
                self.engine.models, "generate", side_effect=model):
            task = await self.engine.execute(tid, request, frozen_settings=settings)
        self.assertEqual(task["metadata"]["error"]["code"], "PERMISSION_DENIED")
        self.assertFalse(any(e["kind"] == "report" for e in self.store.events(tid)))
