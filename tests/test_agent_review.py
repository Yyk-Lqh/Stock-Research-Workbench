"""Isolated role coordination, archived evidence and remote task identity."""
import asyncio
import json
import time
import unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import test_control as console
import test_role_tools as examples
from mock_tool_review import review_context
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.agent_review import _checks
from stock_predict_mailer.agent_service.analysis import identity, validate_analysis
from stock_predict_mailer.agent_service.contracts import ServiceError, instant
from stock_predict_mailer.control import analysis_tools
from stock_predict_mailer.control.a2a import A2AClient
from stock_predict_mailer.control.models import Budget
from stock_predict_mailer.control.orchestrator import Orchestrator, validate_result


def signed(report):
    report["analysis_id"] = identity({k: v for k, v in report.items() if k != "analysis_id"})
    return report


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = examples.RoleToolTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.f.close)
        self.engine = self.fixture.engine
        self.store = self.fixture.store
        self.prediction = self.fixture.raw["prediction"]
        self.reference = "prediction:" + self.prediction["prediction_id"]

    def sample(self, sid, name, arguments, **hooks):
        hooks["before_call"]()
        return self.fixture.response(sid, arguments)

    async def test_merge_and_first_assessment_remain_distinct_after_saving(self):
        original = self.engine.models.generate

        async def generate(mid, role, data, settings, budget):
            raw = await original(mid, role, data, settings, budget)
            if role == "prediction":
                raw.update(conclusion_codes=["MODEL_DOWN", "MODEL_DOWN"],
                           evidence_ids=[self.reference, "prediction-fact"])
            if role == "risk":
                raw.update(conclusion_codes=["MARKET_RISK"], evidence_ids=["risk-fact"])
            if "peer_results" in data:
                raw.update(conclusion_codes=["MODEL_UP", "MARKET_RISK"],
                           evidence_ids=[self.reference, "risk-fact"])
            return raw

        with patch.object(self.engine.mcp, "call", side_effect=self.sample), patch.object(
                self.engine.models, "generate", side_effect=generate):
            _, result = await self.fixture.execute()
        path = Path(result["report_path"]).with_name("analysis.json")
        saved = validate_analysis(json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual(saved, result["analysis"])
        self.assertIn("agent_review", saved)
        review = saved["agent_review"]
        entries = {e["step"]: e for e in review["entries"]}
        self.assertEqual(list(entries), ["main", "prediction", "risk", "advice", "merge"])
        self.assertEqual(entries["risk"]["binding"], self.fixture.plan["risk"])
        self.assertEqual(entries["prediction"]["conclusions"], ["MODEL_DOWN"])
        checks = {item["code"]: item for item in review["checks"]}
        self.assertEqual(checks["MODEL_DOWN"]["status"], "excluded")
        self.assertEqual(checks["MODEL_DOWN"]["reason"], "direction_conflict")
        self.assertEqual(checks["MARKET_RISK"]["steps"], ["risk", "merge"])
        self.assertEqual(checks["MARKET_RISK"]["shared_evidence_ids"], ["risk-fact"])
        self.assertEqual(checks["MODEL_UP"]["shared_evidence_ids"], [self.reference])
        conflict, = result["conflicts"]
        self.assertEqual(conflict["step"], "prediction")
        self.assertEqual(conflict["evidence_ids"], [self.reference, "prediction-fact"])
        self.assertEqual(saved["inferences"][0]["code"], "MODEL_UP")

    async def test_evidence_scope_and_decisions_are_rechecked_even_with_recomputed_digest(self):
        with patch.object(self.engine.mcp, "call", side_effect=self.sample):
            _, result = await self.fixture.execute()
        report = result["analysis"]
        self.assertIn("agent_review", report)
        for mutate in (lambda entries: entries[0].update(evidence_ids=["risk-fact"]),
                       lambda entries: entries[1].update(evidence_ids=["risk-fact"]),
                       lambda entries: entries[1].update(binding=self.fixture.plan["risk"]),
                       lambda entries: entries[2].update(step="main"),
                       lambda entries: entries[-1].update(evidence_ids=["not-sent"]),
                       lambda entries: entries[1].update(uncertainty=["NO_CONTEXT"]),
                       lambda entries: entries[2].update(conclusions=["FORGED"])):
            forged = deepcopy(report)
            review = forged["agent_review"]
            mutate(review["entries"])
            review["checks"] = _checks(forged["prediction"], review["entries"])
            with self.assertRaises(ServiceError):
                validate_analysis(signed(forged))
        for override in ({"role": "advice"}, {"synthetic": False}, {"as_of": "2000-01-01T00:00:00Z"},
                         {"evidence_ids": []}, {"status": "not_called"}):
            forged = deepcopy(report)
            forged["tool_receipts"][0].update(override)
            with self.subTest(override=override), self.assertRaises(ServiceError):
                validate_analysis(signed(forged))
        for field in ("checks", "entries"):
            forged = deepcopy(report)
            forged["agent_review"][field] = []
            with self.assertRaises(ServiceError):
                validate_analysis(signed(forged))
        forged = deepcopy(report)
        forged["agent_review"]["checks"][0].update(status="excluded")
        with self.assertRaises(ServiceError):
            validate_analysis(signed(forged))
        old = deepcopy(report)
        old.pop("agent_review")
        for receipt in old["tool_receipts"]:
            receipt.pop("role", None)
        self.assertEqual(validate_analysis(signed(old)), old)

    async def test_direction_requires_the_forecast_and_insufficiency_is_preserved(self):
        original = self.engine.models.generate

        async def generate(mid, role, data, settings, budget):
            raw = await original(mid, role, data, settings, budget)
            if role == "prediction":
                raw["evidence_ids"] = ["prediction-fact"]
            if role == "risk":
                raw["conclusion_codes"] = ["INSUFFICIENT"]
            return raw

        with patch.object(self.engine.mcp, "call", side_effect=self.sample), patch.object(
                self.engine.models, "generate", side_effect=generate):
            _, result = await self.fixture.execute()
        report = result["analysis"]
        self.assertIn("agent_review", report)
        checks = report["agent_review"]["checks"]
        self.assertTrue(any(c["steps"] == ["prediction"] and c["reason"] == "missing_prediction" and
                            c["status"] == "excluded" for c in checks))
        self.assertTrue(any(c["code"] == "INSUFFICIENT" and c["status"] == "limited" for c in checks))
        self.assertIn("AGENT_INSUFFICIENT", str(report["limitations"]))
        self.assertEqual(report["inferences"][0]["evidence_ids"], [self.reference])

    async def test_parallel_reads_cannot_spend_another_roles_last_model_call(self):
        self.fixture.f.settings["limits"]["max_calls"] = 4
        self.store.save_settings(self.fixture.f.settings)

        async def delayed(sid, name, arguments, **hooks):
            hooks["before_call"]()
            await asyncio.sleep(0.02)
            return self.fixture.response(sid, arguments)

        with patch.object(self.engine.mcp, "call", side_effect=delayed) as calls:
            _, result = await self.fixture.execute()
        self.assertEqual(calls.await_count, 1)
        self.assertEqual(result["usage"]["calls"], 4)
        ready, declined, advice = result["children"]
        self.assertEqual((ready["status"], declined["error"], advice["status"]),
                         ("completed", "BUDGET_EXHAUSTED", "completed"))
        self.assertEqual([r["usage"]["calls"] for r in result["children"]], [2, 0, 1])
        self.assertEqual([f["id"] for f in result["analysis"]["facts"]], ["prediction-fact"])
        entries = {e["step"]: e for e in result["analysis"]["agent_review"]["entries"]}
        self.assertEqual(entries["risk"]["error"], "BUDGET_EXHAUSTED")
        self.assertEqual(entries["merge"]["error"], "BUDGET_EXHAUSTED")
        self.assertNotIn("evidence_ids", entries["risk"])

    async def test_role_keeps_its_model_slot_between_read_and_model_dispatch(self):
        self.fixture.f.settings["limits"]["max_calls"] = 4
        self.store.save_settings(self.fixture.f.settings)
        generate = self.engine.models.generate

        async def delayed(mid, role, data, settings, budget):
            if role == "prediction":
                await asyncio.sleep(0.02)
            return await generate(mid, role, data, settings, budget)

        with patch.object(self.engine.mcp, "call", side_effect=self.sample) as calls, patch.object(
                self.engine.models, "generate", side_effect=delayed):
            _, result = await self.fixture.execute()
        self.assertEqual(calls.await_count, 1)
        self.assertEqual([child["usage"]["calls"] for child in result["children"]], [2, 0, 1])
        self.assertEqual([f["id"] for f in result["analysis"]["facts"]], ["prediction-fact"])

    async def test_role_rejects_late_and_unverified_facts_even_without_an_as_of_argument(self):
        stamp = instant(self.prediction["generated_at"]) - timedelta(hours=1)
        prediction = {**self.prediction, "generated_at": stamp.isoformat()}
        binding = self.fixture.plan["risk"]
        base = self.fixture.response(binding.split(":")[0], {"subject": prediction["subject"]})
        sample = {**base["facts"][0], "observed_at": stamp.isoformat(), "available_at": stamp.isoformat(),
                  "source": "本地契约样本"}
        for synthetic, item, code in (
            (True, base, "TOOL_FUTURE_DATA"),
            (True, {**base, "synthetic": False, "facts": [sample]}, "TOOL_SYNTHETIC_MISMATCH"),
            (False, {**base, "facts": [sample]}, "TOOL_UNVERIFIED"),
            (True, {**base, "synthetic": True, "facts": [{**sample, "id": self.reference}]}, "INVALID_TOOL_DATA"),
        ):
            with self.subTest(code=code), patch.object(self.engine.mcp, "call", return_value=item):
                _, result = await self.fixture.execute(prediction={**prediction, "synthetic": synthetic},
                                                       tools=[binding], role_tools={"risk": binding})
                self.assertEqual(result["analysis"]["facts"], [])
                child = next(c for c in result["children"] if c["role"] == "risk")
                self.assertEqual(child["error"], code)
                self.assertEqual(child["usage"]["calls"], 1)

    async def test_tool_failure_releases_unused_slot_without_charging_for_a_model(self):
        self.fixture.f.settings["limits"]["max_calls"] = 4
        self.store.save_settings(self.fixture.f.settings)

        async def failed(sid, name, args, **hooks):
            hooks["before_call"]()
            if sid + ":" + name == self.fixture.plan["prediction"]:
                raise ServiceError("INVALID_TOOL_DATA", "PRIVATE_EXCEPTION")
            return self.fixture.response(sid, args)

        with patch.object(self.engine.mcp, "call", side_effect=failed):
            _, result = await self.fixture.execute()
        self.assertEqual([r["usage"]["calls"] for r in result["children"]], [1, 2, 0])
        self.assertEqual(result["usage"]["calls"], 4)
        self.assertEqual([f["id"] for f in result["analysis"]["facts"]], ["risk-fact"])
        self.assertNotIn("PRIVATE_EXCEPTION", json.dumps(result))

    async def test_remote_main_cannot_cite_untransmitted_local_material(self):
        endpoint = self.store.put("agents", {"name": "Scoped", "url": "http://127.0.0.1:1/a2a/main"})
        settings = self.store.settings()
        settings["agents"]["main"]["endpoint_id"] = endpoint["id"]
        data = {"prediction": self.prediction, "facts": [],
                "source_material": {"results": [{"citation_id": "local-only"}]},
                "tool_evidence": [{"status": "returned", "id": "expert-tool:1"}]}
        for reference in ("local-only", "expert-tool:1"):
            response = {"conclusion_codes": ["VERIFY"], "evidence_ids": [reference],
                        "uncertainty_codes": [], "delegate_roles": []}
            with self.subTest(reference=reference), patch.object(self.engine.a2a, "delegate", return_value=response) as remote:
                with self.assertRaises(ServiceError) as caught:
                    await self.engine.role("main", data, settings, Budget(settings["limits"]))
                self.assertEqual(caught.exception.code, "INVALID_AGENT_RESULT")
                self.assertNotIn("source_material", remote.await_args.args[1])
                self.assertNotIn("tool_evidence", remote.await_args.args[1])

    def test_colliding_prediction_and_fact_ids_are_never_trusted(self):
        raw = {"conclusion_codes": ["MODEL_UP"], "evidence_ids": [self.reference],
               "uncertainty_codes": [], "delegate_roles": []}
        with self.assertRaises(ServiceError) as caught:
            validate_result(raw, "risk", self.prediction, [{"id": self.reference}])
        self.assertEqual(caught.exception.code, "INVALID_AGENT_RESULT")


class PeerBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = console.Fixture()
        self.addCleanup(self.fixture.close)
        self.store = self.fixture.store
        self.peer = self.store.put("agents", {"name": "Async test", "url": "http://127.0.0.1:1/a2a/risk"})
        self.budget = Budget(self.fixture.settings["limits"])

    async def test_rejected_work_never_creates_a_dangling_peer_task(self):
        engine = Orchestrator(self.store)
        request = {"role": "risk", "prediction": MockPredictionAdapter().fetch(), "facts": [], "tools": []}
        for overrides, code in (({"cost_ceiling_usd": -1}, "INVALID_PARAMS"), ({"role": "advice"}, "INVALID_PARAMS"),
                                ({}, "BUSY")):
            with self.subTest(overrides=overrides):
                if not overrides:
                    engine.active = dict.fromkeys(("a", "b", "c", "d"))
                with self.assertRaises(ServiceError) as caught:
                    await engine.peer("risk", {**request, **overrides})
                self.assertEqual(caught.exception.code, code)
                with self.store.db() as con:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)

    async def test_remote_role_revoked_while_waiting_prevents_adoption(self):
        engine = Orchestrator(self.store)
        settings = self.store.settings()
        settings["agents"]["risk"]["endpoint_id"] = self.peer["id"]
        self.store.save_settings(settings)
        forecast = MockPredictionAdapter().fetch()
        called = []

        async def withdraw(url, payload, **kwargs):
            called.append(payload["method"])
            current = self.store.settings()
            current["agents"]["risk"]["endpoint_id"] = None
            self.store.save_settings(current)
            response = self.reply(payload)
            response["result"]["artifacts"][0]["parts"][0]["data"] = {
                "conclusion_codes": ["MARKET_RISK"], "evidence_ids": ["prediction:" + forecast["prediction_id"]],
                "uncertainty_codes": [], "delegate_roles": [],
            }
            return response

        with patch("stock_predict_mailer.control.a2a.request_json", side_effect=withdraw):
            with self.assertRaises(ServiceError) as caught:
                await engine.role("risk", {"prediction": forecast, "facts": []}, settings, self.budget)
        self.assertEqual(caught.exception.code, "PERMISSION_DENIED")
        self.assertEqual(called, ["message/send"])

    @staticmethod
    def reply(payload, tid="original", status="completed"):
        return {"jsonrpc": "2.0", "id": payload["id"],
                "result": {"kind": "task", "id": tid, "status": {"state": status},
                           "artifacts": [{"parts": [{"kind": "data", "data": {"raw": "private"}}]}]}}

    async def test_switched_peer_task_is_not_adopted_or_used_for_cleanup(self):
        methods = []

        async def reply(url, payload, **kwargs):
            methods.append((payload["method"], payload["params"].get("id")))
            if payload["method"] == "message/send":
                return self.reply(payload, status="working")
            return self.reply(payload, tid="different")

        with patch("stock_predict_mailer.control.a2a.request_json", side_effect=reply):
            with self.assertRaises(ServiceError) as caught:
                await A2AClient(self.store).delegate(self.peer["id"], {}, self.budget)
        self.assertEqual(caught.exception.code, "A2A_FAILED")
        self.assertEqual(methods, [("message/send", None), ("tasks/get", "original"), ("tasks/cancel", "original")])

    async def test_disabled_peer_response_cannot_be_adopted(self):
        async def withdraw(url, payload, **kwargs):
            self.store.put("agents", {"name": "Async test", "url": url, "enabled": False}, self.peer["id"])
            return self.reply(payload)

        with patch("stock_predict_mailer.control.a2a.request_json", side_effect=withdraw):
            with self.assertRaises(ServiceError) as caught:
                await A2AClient(self.store).delegate(self.peer["id"], {}, self.budget)
        self.assertEqual(caught.exception.code, "SERVICE_DISABLED")
        self.assertEqual(self.budget.calls, 1)


class ConsoleRoleTests(unittest.TestCase):
    def test_two_owners_real_stdio_and_readback_of_parent_and_children(self):
        service = console.ConsoleAPITests()
        service.setUp()
        self.addCleanup(service.tearDown)
        engine = service.server.engine
        owner, other = engine.memory.create_owner(), engine.memory.create_owner()
        headers = {"X-Memory-Key": owner["key"], "X-Analysis-Mode": "standard"}
        outsider = {**headers, "X-Memory-Key": other["key"]}
        local = service.f.mcp()
        review_context(service.server.store, local)
        binding = local["id"] + ":get_context"
        analysis_tools.install(service.server.store, owner["owner"], binding, True)
        settings = service.server.store.settings()
        for role in ("main", "risk"):
            settings["agents"][role]["tools"] = [binding]
        service.server.store.save_settings(settings)
        raw = {"prediction": MockPredictionAdapter().fetch(), "complexity": "complex",
               "tools": [binding], "tool_selection": "installed", "role_tools": {"risk": binding}}
        response = service.client.post("/api/tasks", headers=headers, json=raw)
        self.assertEqual(response.status_code, 202, response.text)
        tid = response.json()["id"]
        deadline = time.monotonic() + 40
        while tid in engine.active and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertNotIn(tid, engine.active)
        task = service.client.get("/api/tasks/" + tid, headers=headers).json()
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        output = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(output["usage"]["calls"], 6)
        report = validate_analysis(output["analysis"])
        self.assertEqual(report["status"], "ok", report["limitations"])
        receipt, = report["tool_receipts"]
        self.assertEqual((receipt["role"], receipt["evidence_ids"]), ("risk", ["mcp-close"]))
        rows = {item["step"]: item for item in report["agent_review"]["entries"]}
        self.assertEqual(rows["risk"]["binding"], binding)
        self.assertNotIn("binding", rows["advice"])
        self.assertEqual(len(output["children"]), 3)
        for key in [tid, *(item["id"] for item in output["children"])]:
            for suffix in ("", "/events"):
                path = "/api/tasks/" + key + suffix
                self.assertEqual(service.client.get(path, headers=headers).status_code, 200)
                denied = service.client.get(path, headers=outsider)
                self.assertEqual(denied.status_code, 403)
                self.assertNotIn("mcp-close", denied.text)
