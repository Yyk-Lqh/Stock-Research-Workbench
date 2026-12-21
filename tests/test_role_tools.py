"""Round-scoped, read-only assignments on isolated local agents."""
import asyncio
import json
import threading
import unittest
from unittest.mock import patch

from mock_tool_review import review_context
from stock_predict_mailer.agent_service.adapters import MockContextAdapter, MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_experts, analysis_tools, expert_tools
from stock_predict_mailer.control.models import Budget, RoleBudget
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

    async def test_expert_uses_role_results_without_declaring_assigned_tools(self):
        expert = {"expert_id": "research-notes"}
        with self.assertRaises(ServiceError):
            self.admit(**expert)
        analysis_experts.installations(self.store, self.owner, **expert, install=True)
        tid, request, settings = self.admit(**expert)
        self.assertEqual(expert_tools.declarations(self.engine, request, settings), {})

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            return self.response(sid, arguments)

        with patch.object(self.engine.mcp, "call", side_effect=call) as calls:
            task = await self.engine.execute(tid, request, frozen_settings=settings)
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        self.assertEqual(analysis["status"], "ok", analysis["limitations"])
        self.assertEqual(analysis["expert"]["id"], expert["expert_id"])
        self.assertIn("expert_review", analysis)
        self.assertNotIn("expert_tools", analysis)
        self.assertEqual(calls.await_count, 2)
        self.assertEqual([row["role"] for row in analysis["tool_receipts"]], list(self.plan))
        self.assertEqual([f["id"] for f in analysis["facts"]], ["prediction-fact", "risk-fact"])

        tid, partial, settings = self.admit(**expert, role_tools={"risk": self.plan["risk"]})
        available = expert_tools.declarations(self.engine, partial, settings)
        self.assertEqual([binding for binding, _ in available.values()], [self.plan["prediction"]])
        with patch.object(self.engine.mcp, "call", side_effect=call) as calls:
            task = await self.engine.execute(tid, partial, frozen_settings=settings)
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        skipped, assigned = task["artifacts"][0]["parts"][0]["data"]["analysis"]["tool_receipts"]
        self.assertEqual((skipped["status"], skipped["code"]), ("not_called", "EXPERT_TOOL_UNAVAILABLE"))
        self.assertEqual((assigned["status"], assigned["role"]), ("returned", "risk"))
        self.assertEqual(calls.await_count, 1)
        self.revoke("risk")
        with self.assertRaises(ServiceError):
            self.admit(**expert)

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

    async def test_role_limits_are_optional_strict_and_must_allow_assigned_model(self):
        for key, invalid in (("max_calls", [0, -1, 51, True, "2"]), ("timeout_seconds", [0, 121, 1.5])):
            for value in invalid:
                current = self.store.settings()
                current["agents"]["risk"][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ServiceError):
                    self.store.save_settings(current)
            main = self.store.settings()
            main["agents"]["main"][key] = 2
            with self.assertRaises(ServiceError):
                self.store.save_settings(main)
        legacy = self.store.settings()
        for config in legacy["agents"].values():
            config.pop("max_calls", None)
            config.pop("timeout_seconds", None)
        saved = self.store.save_settings(legacy)
        self.assertIsNone(saved["agents"]["risk"]["max_calls"])
        saved["agents"]["risk"]["max_calls"] = 1
        self.store.save_settings(saved)
        with self.assertRaises(ServiceError) as denied:
            self.admit()
        self.assertEqual(denied.exception.code, "INVALID_INPUT")

    async def test_one_role_exhausted_other_roles_and_merge_still_run(self):
        self.f.settings["agents"]["prediction"].update(max_calls=2, timeout_seconds=120)
        self.f.settings["agents"]["risk"].update(max_calls=50, timeout_seconds=4)
        self.store.save_settings(self.f.settings)
        generate = self.engine.models.generate

        async def model(mid, role, data, settings, budget):
            if role == "prediction":
                budget.reserve()  # Simulate the first model attempt. The next attempt would exceed two.
            return await generate(mid, role, data, settings, budget)

        with patch.object(self.engine.mcp, "call", side_effect=lambda sid, name, arguments, **kw: self.response(sid, arguments)), \
                patch.object(self.engine.models, "generate", side_effect=model):
            tid, result = await self.execute()
        failed, ok, advice = result["children"]
        self.assertEqual(failed["error"], "ROLE_CALL_LIMIT")
        self.assertEqual(failed["usage"], {"calls": 2, "max_calls": 2, "timeout_seconds": 20})
        self.assertEqual(ok["usage"], {"calls": 2, "max_calls": 8, "timeout_seconds": 4})
        self.assertEqual(advice["usage"]["calls"], 1)
        self.assertEqual(result["usage"]["calls"], 7)
        self.assertEqual([f["id"] for f in result["analysis"]["facts"]], ["risk-fact"])
        events = self.store.events(tid)
        self.assertTrue(any(e.get("role_usage") == failed["usage"] and e["status"] == "degraded" for e in events))
        self.assertTrue(any(e.get("step") == "merge" and e["status"] == "completed" for e in events))

    async def test_role_timeout_covers_mcp_and_does_not_discard_sibling(self):
        self.f.settings["agents"]["prediction"]["timeout_seconds"] = 1
        self.store.save_settings(self.f.settings)
        stopped = asyncio.Event()

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            if sid + ":" + name == self.plan["prediction"]:
                try:
                    await asyncio.sleep(3)
                finally:
                    stopped.set()
            return self.response(sid, arguments)

        with patch.object(self.engine.mcp, "call", side_effect=call):
            _, result = await self.execute()
        self.assertTrue(stopped.is_set())
        slow, fast = result["children"][:2]
        self.assertEqual(slow["error"], "CHILD_TIMEOUT")
        self.assertEqual(slow["usage"]["calls"], 1)
        self.assertEqual(fast["status"], "completed")
        self.assertEqual(result["analysis"]["tool_receipts"][0]["code"], "CHILD_TIMEOUT")
        self.assertEqual([f["id"] for f in result["analysis"]["facts"]], ["risk-fact"])

    async def test_concurrent_cancellation_drains_all_workers_and_reopens_slots(self):
        started, released = [], []
        ready = threading.Event()
        lock = threading.Lock()

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            with lock:
                started.append(sid)
                if len(started) == 8:
                    ready.set()
            try:
                await asyncio.sleep(20)
            finally:
                with lock:
                    released.append(sid)

        async def drain():
            for _ in range(500):
                if not self.engine.active:
                    return
                await asyncio.sleep(.01)
            self.fail("Worker slots did not drain")

        ids = []
        with patch.object(self.engine.mcp, "call", side_effect=call):
            try:
                for _ in range(4):
                    ids.append(self.engine.submit(self.raw, self.owner)["id"])
                self.assertTrue(await asyncio.to_thread(ready.wait, 8))
                with self.assertRaises(ServiceError) as busy:
                    self.engine.submit(self.raw, self.owner)
                self.assertEqual(busy.exception.code, "BUSY")
            finally:
                await asyncio.gather(*(asyncio.to_thread(self.engine.cancel, tid) for tid in ids))
                await drain()
        self.assertCountEqual(started, released)
        for tid in ids:
            self.assertEqual(self.store.task(tid)["status"]["state"], "canceled")
            events = self.store.events(tid)
            child_ids = [e["child_id"] for e in events if e.get("child_id")]
            self.assertEqual(len(child_ids), 3)
            self.assertNotIn("working", [self.store.task(cid)["status"]["state"] for cid in child_ids])
            self.assertFalse(any(e["kind"] == "report" or e.get("step") == "merge" for e in events))
            self.assertEqual(sum(e["kind"] == "tool" and e["status"] == "canceled" for e in events), 2)
        fresh = self.engine.submit({**self.raw, "tools": [], "role_tools": {}}, self.owner)
        await drain()
        self.assertEqual(self.store.task(fresh["id"])["status"]["state"], "completed")

    async def test_rejected_calls_do_not_consume_parent_or_role_budget(self):
        parent = Budget({**self.f.settings["limits"], "max_calls": 2, "budget_usd": .03})
        first, second = RoleBudget(parent, {"max_calls": 1}), RoleBudget(parent, {})
        first.reserve(.02)
        with self.assertRaises(ServiceError) as local:
            first.reserve(.01)
        self.assertEqual(local.exception.code, "ROLE_CALL_LIMIT")
        with self.assertRaises(ServiceError) as cost:
            second.reserve(.02)
        self.assertEqual(cost.exception.code, "BUDGET_EXHAUSTED")
        self.assertEqual((first.calls, second.calls, parent.calls), (1, 0, 1))
        second.reserve(.01)
        with self.assertRaises(ServiceError) as shared:
            second.reserve()
        self.assertEqual(shared.exception.code, "BUDGET_EXHAUSTED")
        self.assertEqual((first.calls, second.calls, parent.calls), (1, 1, 2))
        self.assertAlmostEqual(parent.reserved_usd, .03)

    async def test_frozen_limit_skips_unusable_retry_but_next_task_uses_new_cap(self):
        self.f.settings["agents"]["risk"]["max_calls"] = 2
        self.store.save_settings(self.f.settings)
        tid, request, frozen = self.admit()
        self.f.settings["agents"]["risk"]["max_calls"] = 3
        self.store.save_settings(self.f.settings)
        attempts = []

        async def call(sid, name, arguments, **hooks):
            hooks["before_call"]()
            if sid + ":" + name == self.plan["risk"]:
                attempts.append(sid)
                if len(attempts) == 1:
                    raise ServiceError("MCP_UNAVAILABLE", "transient", True)
            return self.response(sid, arguments)

        with patch.object(self.engine.mcp, "call", side_effect=call):
            task = await self.engine.execute(tid, request, frozen_settings=frozen)
            risk = task["artifacts"][0]["parts"][0]["data"]["children"][1]
            self.assertEqual(risk["usage"], {"calls": 1, "max_calls": 2, "timeout_seconds": 20})
            self.assertEqual(risk["error"], "MCP_UNAVAILABLE")
            self.assertEqual(len(attempts), 1)
            attempts.clear()
            _, updated = await self.execute()
        risk = updated["children"][1]
        self.assertEqual(risk["usage"]["calls"], 3)
        self.assertEqual(risk["status"], "completed")
        self.assertEqual(len(attempts), 2)

    async def test_peer_poll_limit_preserves_bounded_cleanup(self):
        remote = self.store.put("agents", {"name": "Async test", "url": "http://127.0.0.1:1/a2a/advice",
                                           "cost_ceiling_usd": 0.01})
        self.f.settings["agents"]["advice"].update(endpoint_id=remote["id"], max_calls=1)
        self.store.save_settings(self.f.settings)
        methods = []

        async def reply(url, payload, **options):
            methods.append(payload["method"])
            return {"jsonrpc": "2.0", "id": payload["id"],
                    "result": {"kind": "task", "id": "peer-id", "status": {"state": "working"}}}

        with patch("stock_predict_mailer.control.a2a.request_json", side_effect=reply):
            _, result = await self.execute(tools=[], role_tools={})
        self.assertEqual(methods, ["message/send", "tasks/cancel"])
        child = result["children"][2]
        self.assertEqual(child["usage"]["calls"], 1)
        self.assertEqual(child["error"], "ROLE_CALL_LIMIT")
        self.assertEqual(result["usage"]["reserved_usd"], .01)

    async def test_last_shared_call_is_not_spent_on_unusable_role_data(self):
        self.f.settings["limits"]["max_calls"] = 2
        self.store.save_settings(self.f.settings)
        with patch.object(self.engine.mcp, "call", side_effect=AssertionError("No calls left to analyze")) as call:
            _, result = await self.execute()
        call.assert_not_awaited()
        self.assertEqual(result["usage"]["calls"], 2)
        self.assertTrue(all(r["code"] == "BUDGET_EXHAUSTED" for r in result["analysis"]["tool_receipts"]))
        self.assertEqual([child["usage"]["calls"] for child in result["children"]], [0, 0, 1])

    async def test_late_model_return_after_timeout_loses_its_tool_facts(self):
        self.f.settings["agents"]["prediction"]["timeout_seconds"] = 1
        self.store.save_settings(self.f.settings)
        generate = self.engine.models.generate
        suppressed = asyncio.Event()

        async def delayed(mid, role, data, settings, budget):
            raw = await generate(mid, role, data, settings, budget)
            if role == "prediction":
                try:
                    await asyncio.sleep(3)
                except asyncio.CancelledError:
                    suppressed.set()
            return raw

        with patch.object(self.engine.mcp, "call", side_effect=lambda sid, name, arguments, **kw: self.response(sid, arguments)), \
                patch.object(self.engine.models, "generate", side_effect=delayed):
            _, result = await self.execute()
        self.assertTrue(suppressed.is_set())
        self.assertEqual(result["children"][0]["error"], "CHILD_TIMEOUT")
        self.assertEqual([fact["id"] for fact in result["analysis"]["facts"]], ["risk-fact"])
