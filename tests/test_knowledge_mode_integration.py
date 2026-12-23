"""End-to-end scopes against temporary encrypted libraries, report files and local stdio MCP."""
import asyncio
import json
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from unittest.mock import patch

import test_role_tools as roles
from stock_predict_mailer.agent_service.analysis import identity, validate_analysis
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_experts
from stock_predict_mailer.control.knowledge_rag import generate_answer
from stock_predict_mailer.control.knowledge_scope import search_libraries, window
from test_a2a_knowledge import Fixture


def publish(kb, namespace, name, content, at="2025-01-01T00:00:00Z", *, logical=None):
    meta = {"available_at": at, "published_at": at, "report_type": "annual", "report_period": "2024"}
    doc = kb.upload(namespace, name + ".txt", content.encode(), meta, logical or "domain/" + name)
    status = kb.process_one()
    if not status or status["status"] != "ready":
        raise AssertionError(status)
    return doc["id"]


class LibrarySearchTests(unittest.TestCase):
    def setUp(self):
        f = self.f = Fixture()
        self.addCleanup(f.close)
        self.owner, self.kb = f.owner, f.kb
        self.library = self.kb.create_library(self.owner, {"name": "secondary"})["id"]
        self.other = self.kb.library_owner(self.owner, self.library)
        self.libraries = ["default", self.library]
        self.data = {"query": "Aquila", "retrieval": "lexical", "limit": 3, "rerank": "local", "candidate_limit": 5,
                     "metadata_filters": {"report_type": "annual", "report_period": "2024"}}
        self.a = publish(self.kb, self.owner, "left", "Aquila 1000", logical="domain/shared")
        self.b = publish(self.kb, self.other, "right", "Aquila 1200", logical="domain/shared")
        self.c = publish(self.kb, self.other, "duplicate", "Aquila 1000")

    def run_search(self, **kw):
        return search_libraries(self.kb, self.owner, self.libraries, self.data, **kw)

    def test_duplicate_content_is_returned_once_and_same_logical_name_is_distinct(self):
        result = self.run_search(answer=True, record=True)
        self.assertEqual([item["document_id"] for item in result["results"]], [self.a, self.b])
        self.assertEqual([item["document_id"] for item in result["groups"]], [self.a, self.b])
        self.assertEqual([item["combined_rank"] for item in result["results"]], [1, 2])
        self.assertEqual([item["library_id"] for item in result["results"]], self.libraries)
        self.assertEqual([item["shown"] for item in result["library_receipts"]], [1, 1])
        self.assertEqual([item["candidates"] for item in result["library_receipts"]], [1, 2])
        self.assertNotIn(self.c, result["answer"])
        self.assertIn(self.b, result["answer"])
        self.assertGreaterEqual(result["elapsed_ms"], 0)
        for row in result["results"]:
            self.assertEqual(row["source_version"], row["document_id"])
            self.assertEqual(row["metadata"]["report_period"], "2024")
            self.assertEqual(row["metadata"]["report_type"], "annual")
            self.assertIsNotNone(row["rerank_rank"])
        history = self.kb.recall_history(self.owner, 1)
        self.assertEqual((history["total"], history["items"][0]["hits"]), (1, 2))
        self.assertEqual(history["items"][0]["filters"]["libraries"], self.libraries)
        self.assertEqual(self.kb.recall_history(self.other, 1)["total"], 0)
        self.assertNotIn("Aquila 1200", json.dumps(history))

    def test_preflight_every_namespace_and_effective_retrieval_before_any_query(self):
        foreign = self.f.engine.memory.create_owner()["owner"]
        denied = self.kb.create_library(foreign, {"name": "foreign"})["id"]
        self.kb.profile(self.other, {**self.kb.profile(self.other), "retrieval": "lexical"})
        with patch.object(self.kb, "search") as search:
            for selection in ([], ["default"] * 2, [self.library, denied], [self.library, 1],
                              ["default", *[str(i) * 32 for i in range(4)]]):
                with self.subTest(selection=selection), self.assertRaises(ServiceError):
                    search_libraries(self.kb, self.owner, selection, self.data, record=True)
            with self.assertRaises(ServiceError):
                search_libraries(self.kb, self.owner, self.libraries, {"query": "Aquila", "min_similarity": 0.2})
            search.assert_not_called()
        self.assertEqual(self.kb.recall_history(self.owner, 1)["total"], 0)

    def test_cross_library_rag_rechecks_before_prompt_and_after_answer_including_archival(self):
        model = self.f.store.put("models", {"name": "offline", "provider": "mock"})
        found = self.run_search()
        answered = asyncio.run(generate_answer(self.f.engine, found, "Aquila", model["id"], owner=self.owner))
        self.assertEqual(answered["status"], "answered")
        self.assertTrue(answered["simulated"])
        self.assertEqual(answered["sections"][0]["citation_ids"], [found["results"][0]["citation_id"]])
        found = self.run_search(answer=True)

        async def provider(*args, context, before_send, **kw):
            await before_send()
            self.assertEqual(context["S2"]["text"], "Aquila 1200")
            self.assertEqual(context["S2"]["report_period"], "2024")
            self.kb.library_action(self.owner, self.library, "archive")
            return {"sections": [{"text": "obsolete", "sources": ["S2"]}]}

        with patch.object(self.f.engine.models, "workflow_generate", side_effect=provider) as call:
            failed = asyncio.run(generate_answer(self.f.engine, found, "Aquila", model["id"], owner=self.owner))
            call.assert_awaited_once()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["sections"], [])
        self.assertNotIn("Aquila 1200", json.dumps(found))
        self.assertNotIn("obsolete", json.dumps(failed))
        self.assertNotIn("secondary", json.dumps(found))
        self.assertNotIn("answer", found)

    def test_a2a_filters_intersect_domain_library_and_time(self):
        self.f.grant("advice", ["domain"])
        publish(self.kb, self.other, "unavailable", "Aquila Private", logical="blocked/same")
        publish(self.kb, self.other, "late", "Aquila Late", "2025-01-01T00:00:00.000001Z")
        result = self.f.ask("advice", {**self.data, "library_id": self.library, "cutoff_at": "2024-12-31T16:00:00-08:00",
                                      "metadata_filters": {"filename": "right"}})["result"]
        self.assertEqual([row["document_id"] for row in result["results"]], [self.b])
        self.assertEqual(result["diagnostics"]["eligible_chunks"], 1)
        self.assertEqual(result["domains"], ["domain"])
        self.assertEqual(result["diagnostics"]["rerank"], "local")
        self.assertEqual(self.f.ask("advice", {"query": "Aquila", "libraries": self.libraries})["error"]["data"]["code"],
                         "INVALID_PARAMS")
        self.assertEqual(self.kb.recall_history(self.owner, 1)["total"], 0)

    def test_offset_cannot_move_prediction_day_or_include_later_instant(self):
        end = datetime.fromisoformat("2026-12-31T23:59:59.999999+00:00")
        ceiling = window({"cutoff_at": "2027-01-01T07:59:59.999999+08:00"}, end, prediction=True, prior_day_only=True)
        self.assertEqual(ceiling, {"as_of": "2026-12-31", "cutoff_at": end.isoformat(), "prior_day_only": True})
        for late in ("2027-01-01T00:00:00Z", "2026-12-31T16:00:00-08:00", "2027-01-01T08:00:00+08:00"):
            with self.subTest(late=late), self.assertRaises(ServiceError):
                window({"cutoff_at": late}, end, prediction=True)


class ScopedRoleTests(unittest.IsolatedAsyncioTestCase):
    admit = roles.RoleToolTests.admit
    execute = roles.RoleToolTests.execute
    response = roles.RoleToolTests.response

    def setUp(self):
        roles.RoleToolTests.setUp(self)
        self.kb = self.engine.knowledge
        self.library = self.kb.create_library(self.owner, {"name": "audit"})["id"]
        self.other = self.kb.library_owner(self.owner, self.library)
        self.libraries = ["default", self.library]
        self.grants = {"prediction": ["default"], "risk": [self.library]}
        self.cid = self.engine.memory.new(self.owner)["id"]
        self.raw.update(conversation_id=self.cid, knowledge_query="Aquila", knowledge_to_model=True,
                        knowledge_libraries=self.libraries, role_knowledge=self.grants,
                        knowledge_options={"retrieval": "lexical", "metadata_filters": {"report_type": "annual"}})
        self.issued = datetime.fromisoformat(self.raw["prediction"]["generated_at"])
        self.a = publish(self.kb, self.owner, "main", "Aquila ProjectHistory", self.issued.isoformat())
        self.b = publish(self.kb, self.other, "audit", "Aquila InternalRisk", self.issued.isoformat())
        later = self.issued + timedelta(microseconds=1)
        self.late = publish(self.kb, self.other, "later", "Aquila LaterAmendment", later.isoformat())

    async def test_role_intersection_combines_own_tool_with_allowed_passage_only(self):
        analysis_experts.installations(self.store, self.owner, expert_id="research-notes", install=True)
        original, seen = self.engine.models.generate, {}

        async def tool(sid, name, arguments, **hooks):
            hooks["before_call"]()
            self.assertNotIn("Aquila", json.dumps(arguments))
            return self.response(sid, arguments)

        async def generate(mid, role, data, settings, budget):
            key = "merge" if "peer_results" in data else role
            seen[key] = deepcopy(data)
            reply = await original(mid, role, data, settings, budget)
            sources = data.get("source_material", {}).get("results", [])
            if role in self.grants:
                reply["evidence_ids"] = [*reply["evidence_ids"], role + "-fact", sources[0]["citation_id"]]
            if key == "merge":
                reply["expert_review"]["findings"][0]["evidence_ids"] = [sources[0]["citation_id"]]
            return reply

        with patch.object(self.engine.mcp, "call", side_effect=tool), patch.object(self.engine.models, "generate", side_effect=generate):
            tid, result = await self.execute(expert_id="research-notes")
        for step in ("main", "merge"):
            self.assertEqual([row["library_id"] for row in seen[step]["source_material"]["results"]], self.libraries)
        for role in self.grants:
            self.assertEqual([row["library_id"] for row in seen[role]["source_material"]["results"]], self.grants[role])
            self.assertEqual([row["id"] for row in seen[role]["facts"]], [role + "-fact"])
        self.assertNotIn("source_material", seen["advice"])
        self.assertNotIn(self.late, json.dumps(result))
        self.assertNotIn("LaterAmendment", json.dumps(seen))
        self.assertEqual(result["usage"]["calls"], 7)
        analysis = result["analysis"]
        self.assertEqual(analysis["status"], "ok", analysis["limitations"])
        evidence = analysis["knowledge_evidence"]
        self.assertEqual(evidence["role_libraries"], self.grants)
        self.assertCountEqual(evidence["used_ids"], [item["citation_id"] for item in evidence["results"]])
        self.assertEqual([item["source_version"] for item in evidence["results"]], [self.a, self.b])
        events = self.store.events(tid)
        self.assertCountEqual([event["step"] for event in events if event["kind"] == "role_knowledge"], self.grants)
        self.assertNotIn("InternalRisk", json.dumps(events))
        self.assertNotIn("ProjectHistory", json.dumps(events))
        self.assertNotIn("InternalRisk", json.dumps(result["children"]))
        self.assertEqual(result, self.store.task(tid)["artifacts"][0]["parts"][0]["data"])
        validate_analysis(analysis)
        forged = deepcopy(analysis)
        row = next(item for item in forged["agent_review"]["entries"] if item["step"] == "risk")
        row["evidence_ids"] = [evidence["results"][0]["citation_id"]]
        forged["analysis_id"] = identity({k: v for k, v in forged.items() if k != "analysis_id"})
        with self.assertRaisesRegex(ServiceError, "角色引用"):
            validate_analysis(forged)

    async def test_guessed_sibling_reference_is_not_accepted_even_without_role_tools(self):
        generate = self.engine.models.generate
        withheld = []

        async def model(mid, role, data, settings, budget):
            result = await generate(mid, role, data, settings, budget)
            if role == "main" and not withheld:
                withheld.extend(item["citation_id"] for item in data["source_material"]["results"]
                                if item["library_id"] == "default")
            if role == "risk":
                self.assertNotIn(withheld[0], json.dumps(data))
                result["evidence_ids"] = withheld
            return result

        with patch.object(self.engine.models, "generate", side_effect=model):
            _, result = await self.execute(tools=[], role_tools={})
        risk = next(row for row in result["children"] if row["role"] == "risk")
        self.assertEqual((risk["status"], risk["error"]), ("degraded", "INVALID_AGENT_RESULT"))
        self.assertNotIn("result", risk)
        self.assertEqual(result["analysis"]["knowledge_evidence"]["used_ids"], [])

    async def test_local_stdio_mcp_receipt_is_isolated_from_retrieved_doc(self):
        binding = self.plan["risk"]
        tid, result = await self.execute(tools=[binding], role_tools={"risk": binding}, role_knowledge={"risk": [self.library]})
        receipt = result["analysis"]["tool_receipts"][0]
        self.assertEqual((receipt["role"], receipt["status"]), ("risk", "returned"), receipt)
        self.assertIn("mcp-close", receipt["evidence_ids"])
        self.assertEqual([row["step"] for row in self.store.events(tid) if row["kind"] == "tool_dispatch"], ["risk"])
        self.assertNotIn("InternalRisk", json.dumps(receipt))
        risk = next(row for row in result["children"] if row["role"] == "risk")
        self.assertEqual(risk["knowledge"]["libraries"], [self.library])

    async def test_grants_never_carry_into_the_next_conversation_turn(self):
        _, first = await self.execute(tools=[], role_tools={})
        self.assertTrue(first["knowledge"]["results"])
        raw = {"conversation_id": self.cid, "message": "second turn", "tools": [], "tool_selection": "installed"}
        request = self.engine.prepare(raw, self.owner)
        self.assertFalse(request["knowledge_query"])
        self.assertFalse(request["role_knowledge"])
        self.assertFalse(request["knowledge_libraries"])
        self.assertFalse(request["knowledge_options"])
        self.assertNotIn("_knowledge_owner", request)
        seen, generate = [], self.engine.models.generate

        async def model(mid, role, data, settings, budget):
            seen.append(data)
            return await generate(mid, role, data, settings, budget)

        with patch.object(self.engine.models, "generate", side_effect=model), patch.object(self.engine, "_launch") as launch:
            self.engine.submit(raw, self.owner)
            tid, next_request, _, settings = launch.call_args.args
            task = await self.engine.execute(tid, next_request, frozen_settings=settings)
        self.assertEqual(task["status"]["state"], "completed", task["metadata"])
        self.assertTrue(seen)
        self.assertNotIn("InternalRisk", json.dumps(seen))
        self.assertNotIn("source_material", json.dumps(seen))
        self.assertNotIn("knowledge_evidence", task["artifacts"][0]["parts"][0]["data"]["analysis"])

    async def test_same_question_different_experts_use_only_current_round_library(self):
        seen = []
        original = self.engine.models.generate

        async def model(mid, role, data, settings, budget):
            seen.append(json.dumps(data))
            reply = await original(mid, role, data, settings, budget)
            citation = data["source_material"]["results"][0]["citation_id"]
            reply["expert_review"]["findings"][0]["evidence_ids"] = [citation]
            return reply

        tasks = []
        for expert, library, expected in (("research-notes", "default", self.a), ("risk-scenarios", self.library, self.b)):
            analysis_experts.installations(self.store, self.owner, expert_id=expert, install=True)
            with patch.object(self.engine.models, "generate", side_effect=model):
                tid, result = await self.execute(tools=[], role_tools={}, role_knowledge={}, expert_id=expert,
                                                 complexity="simple", knowledge_libraries=[library])
            tasks.append(tid)
            evidence = result["analysis"]["knowledge_evidence"]
            self.assertEqual(result["analysis"]["expert"]["id"], expert)
            self.assertEqual([item["document_id"] for item in evidence["results"]], [expected])
            self.assertEqual(evidence["used_ids"], [evidence["results"][0]["citation_id"]])
            self.assertNotIn(self.late, json.dumps(result))
        self.assertNotEqual(tasks[0], tasks[1])
        self.assertEqual(len(seen), 2)
        self.assertNotIn("InternalRisk", seen[0])
        self.assertNotIn("ProjectHistory", seen[1])

    def test_reject_invalid_role_grants_and_external_endpoints_before_launch(self):
        for fields in ({"knowledge_to_model": False}, {"knowledge_libraries": ["default"]},
                       {"knowledge_query": ""}, {"knowledge_library": self.library},
                       {"role_knowledge": {"risk": ["default", "default"]}}, {"role_knowledge": {"advice": []}},
                       {"role_knowledge": {"main": ["default"]}}, {"knowledge_libraries": self.libraries * 2},
                       {"role_knowledge": {"risk": ["a" * 32]}}, {"complexity": "simple"},
                       {"reasoning_effort": "low"}, {"knowledge_options": {"score_threshold": -0.1}}):
            with self.subTest(fields=fields), self.assertRaises(ServiceError):
                self.admit(**fields)
        profile = self.store.put("agents", {"name": "unreachable", "url": "http://127.0.0.1:19999/a2a/risk"})
        settings = self.store.settings()
        settings["agents"]["risk"]["tools"] = []
        settings["agents"]["risk"]["endpoint_id"] = profile["id"]
        self.store.save_settings(settings)
        with self.assertRaisesRegex(ServiceError, "本轮知识资料"):
            self.admit(tools=[], role_tools={})
