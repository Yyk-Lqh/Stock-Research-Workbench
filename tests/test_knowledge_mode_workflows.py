"""Real loopback provider requests, persisted workflow revisions and historical cutoffs."""
import asyncio
import json
import time
import unittest
import uuid
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import test_workflow_agent_node as agent
import test_workflow_knowledge_guards as guards
from mock_tool_review import review_context
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import analysis_experts, analysis_tools, workflow_knowledge, workflow_runtime, workflow_stock
from stock_predict_mailer.control.workflow_tools import knowledge_window
from test_a2a_knowledge import Fixture
from test_knowledge_mode_integration import publish
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import chain
from test_workflow_nodes import edge, node


class ForecastWindowTests(unittest.TestCase):
    def test_parallel_merge_ignores_elapsed_times_only(self):
        branch = {"knowledge": {"results": [{"text": "A", "citation_id": "a:1"}], "elapsed_ms": 1,
                                "library_receipts": [{"id": "default", "elapsed_ms": 2}]},
                  "outcomes": {"financial": {}}, "notes": []}
        other = deepcopy(branch)
        other["knowledge"]["elapsed_ms"] = 42
        other["knowledge"]["library_receipts"][0]["elapsed_ms"] = 33
        self.assertIs(workflow_runtime._join(branch, [other], "analysis"), branch)
        other["outcomes"] = {"risk": {}}
        merged = workflow_runtime._join(branch, [other], "merge")
        self.assertEqual(list(merged["outcomes"]), ["financial", "risk"])
        self.assertEqual(merged["knowledge"]["elapsed_ms"], 1)
        self.assertEqual(other["knowledge"]["library_receipts"][0]["elapsed_ms"], 33)
        other["knowledge"]["results"][0]["citation_id"] = "b:2"
        self.assertIsNone(workflow_runtime._join(branch, [other], "merge"))

    def test_verified_training_snapshot_caps_prediction_and_downstream_retrieval(self):
        f = Fixture()
        self.addCleanup(f.close)
        cutoff = "2025-12-31T23:59:59.999999+08:00"
        p = MockPredictionAdapter().fetch()
        source = {"cutoff": cutoff}
        request = {"prediction": p, "_prediction_run": source}
        self.assertEqual(knowledge_window(request), {"as_of": "2025-12-31", "cutoff_at": cutoff, "prior_day_only": True})
        with self.assertRaises(ServiceError):
            knowledge_window({**request, "knowledge_options": {"cutoff_at": "2026-01-01T00:00:00+08:00"}})
        spec = {"graph": {"nodes": [node("start", "input"), node("score", "trained_prediction")]}}
        ceiling = workflow_knowledge.prediction_ceiling(spec, {"score.source": source, "start.source": {"cutoff": "2099"}})
        self.assertEqual(ceiling, datetime.fromisoformat(cutoff))
        publish(f.kb, f.owner, "previous", "Orion Available", cutoff)
        publish(f.kb, f.owner, "next", "Orion Late", "2026-01-01T00:00:00+08:00")
        output = asyncio.run(workflow_knowledge.retrieve(f.kb, {"default": f.owner}, "Orion", {"limit": 3},
                                                        "2026-01-01", Mock(), "step", prediction_at=ceiling))
        self.assertEqual([item["text"] for item in output["hits"]], ["Orion Available"])
        self.assertTrue(output["hits"][0]["prior_day_only"])
        self.assertEqual(output["hits"][0]["cutoff_at"], cutoff)


class WorkflowLibraryTests(unittest.TestCase):
    setUp = guards.KnowledgeGuardTests.setUp
    access = guards.KnowledgeGuardTests.access
    model = guards.KnowledgeGuardTests.model
    save = guards.KnowledgeGuardTests.save
    flow = guards.KnowledgeGuardTests.flow
    run_flow = guards.KnowledgeGuardTests.run_flow
    submit = guards.KnowledgeGuardTests.submit
    terminal = guards.KnowledgeGuardTests.terminal
    result = guards.KnowledgeGuardTests.result
    events = guards.KnowledgeGuardTests.events
    withdraw = guards.KnowledgeGuardTests.withdraw

    def test_expired_session_requires_page_reload_before_reopening_knowledge(self):
        url = "/api/knowledge/search"
        headers = {"X-Knowledge-Scope": "private", "X-Knowledge-Library": self.library}
        query = {"query": "Steel inventory", "retrieval": "lexical", "record": True}
        before = self.kb.recall_history(self.namespace, 1)["total"]
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/session").status_code, 403)
        rejected = self.client.post(url, headers=headers, json=query)
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.json()["error"]["code"], "FORBIDDEN")
        self.assertIn("刷新整个控制台页面", rejected.json()["error"]["message"])
        self.assertNotIn("WITHDRAWN_RECORD", rejected.text)
        self.assertEqual(self.kb.recall_history(self.namespace, 1)["total"], before)
        self.client.get("/").raise_for_status()
        stale = self.client.post(url, headers={**headers, "X-CSRF-Token": "expired"}, json=query)
        self.assertEqual(stale.status_code, 403)
        self.assertIn("刷新整个控制台页面", stale.json()["error"]["message"])
        self.assertEqual(self.kb.recall_history(self.namespace, 1)["total"], before)
        self.client.headers["X-CSRF-Token"] = self.client.get("/api/session").json()["csrf_token"]
        restored = self.client.post(url, headers=headers, json=query)
        self.assertEqual(restored.status_code, 200)
        self.assertIn(self.document["id"], [item["document_id"] for item in restored.json()["results"]])
        self.assertEqual(self.kb.recall_history(self.namespace, 1)["total"], before + 1)

    def test_standard_console_expert_with_scoped_roles_and_stdio_mcp_then_reopen_original_report(self):
        # No patched engine calls. The HTTP model and the stdio server both use synthetic data.
        engine, store = self.server.engine, self.server.store
        owner = engine.memory.owner(self.client.headers["X-Memory-Key"])
        headers = {"X-Analysis-Mode": "standard", "X-Knowledge-Scope": "private"}
        p = MockPredictionAdapter().fetch()
        service = self.f.mcp(context_at=p["generated_at"])
        review_context(store, service)
        binding = service["id"] + ":get_context"
        analysis_tools.install(store, owner, binding, True)
        analysis_experts.installations(store, owner, expert_id="research-notes", install=True)
        settings = store.settings()
        settings["default_model_id"] = self.model_id
        for role in ("main", "risk"):
            settings["agents"][role]["tools"] = [binding]
        store.save_settings(settings)
        local_only = "LOCAL_IMPORT_METADATA"
        meta = {"report_type": "年报", "report_period": "2024", "source": local_only,
                "available_at": p["generated_at"], "published_at": p["generated_at"]}
        source = ("# 合成甲股份有限公司 2024 年年度报告\n## 经营活动\n金额单位：人民币万元\n"
                  "|项目|本期|同比|\n|---|---|---|\n|JunoCashflow|1,236.45|3.21%|")
        filing = self.kb.upload(owner, "annual.md", source.encode(), meta, "domain/report", segmentation={"mode": "financial"})
        self.assertEqual(self.kb.process_one()["status"], "ready")
        risk = publish(self.kb, self.namespace, "note", "JunoCashflow RISK_VIEW", p["generated_at"])
        publish(self.kb, self.namespace, "later", "JunoCashflow AFTER_PREDICTION", "2099-01-01T08:00:00Z")
        grants = {"prediction": ["default"], "risk": [self.library]}
        payload = {"prediction": p, "conversation_id": engine.memory.new(owner)["id"], "message": "核对经营现金流",
                   "expert_id": "research-notes", "complexity": "complex", "reasoning_effort": "extreme",
                   "tools": [binding], "tool_selection": "installed", "role_tools": {"risk": binding},
                   "knowledge_libraries": ["default", self.library], "role_knowledge": grants,
                   "knowledge_query": "JunoCashflow", "knowledge_to_model": True, "submission_id": uuid.uuid4().hex,
                   "knowledge_options": {"retrieval": "lexical", "limit": 2, "metadata_filters": {"report_period": "2024"}}}

        def reply(request):
            received = json.loads(request["messages"][-1]["content"])
            data, role = received["data"], received["role"]
            refs = data["allowed_evidence_ids"]
            result = {"conclusion_codes": ["VERIFY"], "evidence_ids": refs,
                      "delegate_roles": [], "uncertainty_codes": ["MODEL_UNVERIFIED"]}
            if role == "main":
                result["delegate_roles"] = [] if "peer_results" in data else ["advice"]
                result["expert_review"] = {
                    "findings": [{"kind": "inference", "text": "核对合成资料与只读观察。", "evidence_ids": refs}],
                    "verification": ["核对报告期"], "missing_inputs": []}
            return json.dumps(result)

        self.provider.reply = reply
        tid = self.client.post("/api/tasks", headers=headers, json=payload).raise_for_status().json()["id"]
        path = "/api/tasks/" + tid
        for _ in range(400):
            task = self.client.get(path, headers=headers).raise_for_status().json()
            if task["status"]["state"] in ("completed", "failed", "canceled") and tid not in engine.active:
                break
            time.sleep(0.04)
        self.assertEqual(task["status"]["state"], "completed", task["metadata"])
        result = task["artifacts"][0]["parts"][0]["data"]
        analysis = result["analysis"]
        self.assertEqual(analysis["status"], "ok", analysis["limitations"])
        self.assertEqual(analysis["expert"]["id"], "research-notes")
        self.assertEqual((result["usage"]["calls"], len(self.provider.requests)), (6, 5))
        calls = {}
        for request in self.provider.requests:
            received = json.loads(request["messages"][-1]["content"])
            calls["merge" if "peer_results" in received["data"] else received["role"]] = received["data"]
            self.assertNotIn("tools", request)
        for role in ("main", "merge", "prediction", "risk", "advice"):
            data = calls[role]
            allowed = grants.get(role, [] if role == "advice" else ["default", self.library])
            self.assertEqual([row["library_id"] for row in data.get("source_material", {}).get("results", [])], allowed)
            self.assertEqual([f["id"] for f in data["facts"]], ["mcp-close"] if role in ("merge", "risk") else [])
        self.assertNotIn("AFTER_PREDICTION", json.dumps(task))
        self.assertNotIn(local_only, json.dumps(calls))
        self.assertIn("万元", calls["prediction"]["source_material"]["results"][0]["heading"])
        evidence = analysis["knowledge_evidence"]
        self.assertEqual([hit["source_version"] for hit in evidence["results"]], [filing["id"], risk])
        self.assertEqual(evidence["role_libraries"], grants)
        self.assertCountEqual(evidence["used_ids"], [hit["citation_id"] for hit in evidence["results"]])
        self.assertEqual(set(analysis["expert_review"]["findings"][0]["evidence_ids"]),
                         {"prediction:" + p["prediction_id"], "mcp-close", *evidence["used_ids"]})
        receipt, = analysis["tool_receipts"]
        self.assertEqual((receipt["role"], receipt["status"], receipt["evidence_ids"]), ("risk", "returned", ["mcp-close"]))
        self.assertEqual([e["step"] for e in store.events(tid) if e["kind"] == "tool_dispatch"], ["risk"])
        report = self.client.get(path + "/report", headers=headers).raise_for_status().text
        for marker in ("万元", "报告期 2024", "已引用", "知识库 " + self.library, "风险复核", "mcp-close", *evidence["used_ids"]):
            self.assertIn(marker, report)
        self.assertNotIn(local_only, report)
        self.assertNotIn("revision_digest", report)
        updated = self.kb.upload(owner, "correction.txt", b"JunoCashflow CORRECTED_REPORT", meta, "domain/report")
        self.assertEqual(self.kb.process_one()["status"], "ready")
        self.assertEqual(self.kb.search(owner, "JunoCashflow")["results"][0]["document_id"], updated["id"])
        self.assertEqual(self.client.get(path + "/report", headers=headers).raise_for_status().text, report)
        original = "/api/knowledge/citations/" + evidence["results"][0]["citation_id"]
        self.assertEqual(self.client.get(original, headers=headers).raise_for_status().json()["document"]["id"], filing["id"])
        self.assertEqual(self.client.post("/api/tasks", headers=headers, json=payload).raise_for_status().json()["id"], tid)
        self.assertEqual(len(self.provider.requests), 5)

    def test_prediction_graph_reviews_financial_and_risk_views_then_saves_report(self):
        directory = Path(__file__).resolve().parents[1] / "examples" / "workflows"
        graph = json.loads((directory / "knowledge-prediction-review.json").read_text(encoding="utf-8"))
        p = MockPredictionAdapter().fetch()
        owner = self.server.engine.memory.owner(self.client.headers["X-Memory-Key"])
        current = publish(self.kb, owner, "filing", "Orion Disclosure", p["generated_at"])
        risk = publish(self.kb, self.namespace, "risk", "Orion Scenario", p["generated_at"])
        publish(self.kb, owner, "unavailable", "Orion Future", "2099-01-01T00:00:00Z")
        params = {"prediction": p, "knowledge_query": "Orion", "knowledge_to_model": True,
                  "knowledge_libraries": ["default", self.library], "knowledge_options": {
                      "retrieval": "lexical", "metadata_filters": {"report_type": "annual"}, "rerank": "local"}}
        flow = self.save("财报与公告分工复核", graph, inputs=dict.fromkeys(params, True))
        requests = []
        original = self.server.engine.models.generate

        async def model(mid, role, data, settings, budget):
            requests.append(deepcopy(data))
            result = await original(mid, role, data, settings, budget)
            result["evidence_ids"].append(data["source_material"]["results"][0]["citation_id"])
            return result

        with patch.object(self.server.engine.models, "generate", side_effect=model):
            task = self.run_flow(flow, "核对财报和公告", **params)
        self.assertEqual(task["status"]["state"], "completed", task["metadata"])
        self.assertEqual(len(requests), 3)
        self.assertNotEqual(requests[0]["task_instruction"], requests[1]["task_instruction"])
        self.assertEqual(len(requests[-1]["peer_results"]), 2)
        for data in requests:
            self.assertEqual([hit["document_id"] for hit in data["source_material"]["results"]], [current, risk])
        analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        evidence = analysis["knowledge_evidence"]
        self.assertEqual(evidence["used_ids"], [evidence["results"][0]["citation_id"]])
        self.assertEqual(evidence["cutoff_at"], p["generated_at"])
        self.assertNotIn("Orion Future", json.dumps(task))
        self.assertTrue(any(item["kind"] == "workflow_merge" for item in self.events(task)))
        report = self.client.get(f"/api/tasks/{task['id']}/report", headers=MODE).raise_for_status().text
        self.assertIn("filing.txt", report)

    def test_same_model_id_edited_in_another_tab_requires_fresh_knowledge_consent(self):
        engine, store = self.server.engine, self.server.store
        owner = engine.memory.owner(self.client.headers["X-Memory-Key"])
        model = store.get("models", self.model_id)
        before = {key: model[key] for key in ("id", "config_revision")}
        updated = store.put("models", model, self.model_id)
        after = {key: updated[key] for key in before}
        self.assertNotEqual(before, after)
        request = {"prediction": MockPredictionAdapter().fetch(), "conversation_id": engine.memory.new(owner)["id"],
                   "model_id": self.model_id, "complexity": "complex", "reasoning_effort": "extreme",
                   "knowledge_library": self.library, "knowledge_query": "Steel inventory",
                   "knowledge_to_model": True, "role_knowledge": {"risk": [self.library]}}
        with patch.object(engine, "_launch") as launch:
            for targets in ({"main": after}, {"main": before, "risk": after}, {"main": after, "risk": before}):
                with self.subTest(targets=targets), self.assertRaises(ServiceError) as error:
                    engine.submit({**request, "knowledge_model_targets": targets}, owner)
                self.assertEqual(error.exception.code, "MODEL_PROFILE_CHANGED")
            launch.assert_not_called()
            engine.submit({**request, "knowledge_model_targets": {"main": after, "risk": after}}, owner)
            launch.assert_called_once()
            self.assertNotIn("knowledge_model_targets", launch.call_args.args[1])
        self.assertFalse(self.provider.requests)

    def test_cited_answers_reject_a_stale_model_revision_before_sending(self):
        url = "/api/knowledge/rag"
        headers = {"X-Knowledge-Scope": "private", "X-Knowledge-Library": self.library}
        payload = {"query": "Steel inventory", "model_id": self.model_id, "send_to_model": True, "retrieval": "lexical"}
        stale = self.client.post(url, json={**payload, "model_revision": "0" * 32}, headers=headers)
        self.assertEqual(stale.status_code, 200, stale.text)
        self.assertEqual(stale.json()["rag"]["code"], "MODEL_PROFILE_CHANGED")
        self.assertFalse(self.provider.requests)
        self.assertTrue(stale.json()["results"])
        revision = self.server.store.get("models", self.model_id)["config_revision"]
        self.provider.actions = [json.dumps({"sections": [{"text": "Verified [S1]", "sources": ["S1"]}]})]
        current = self.client.post(url, json={**payload, "model_revision": revision}, headers=headers)
        self.assertEqual(current.json()["rag"]["status"], "answered")
        self.assertEqual(len(self.provider.requests), 1)

    def test_ordinary_retry_does_not_send_withdrawn_passages_again(self):
        engine = self.server.engine
        owner = engine.memory.owner(self.client.headers["X-Memory-Key"])
        request = {"prediction": MockPredictionAdapter().fetch(), "conversation_id": engine.memory.new(owner)["id"],
                   "complexity": "simple", "model_id": self.model_id, "knowledge_library": self.library,
                   "knowledge_query": "Steel inventory", "knowledge_to_model": True}

        def revoke(_payload):
            self.withdraw()
            return 503

        self.provider.reply = revoke
        with patch.object(engine, "_launch") as launch:
            engine.submit(request, owner)
            tid, prepared, _, settings = launch.call_args.args
            task = asyncio.run(engine.execute(tid, prepared, frozen_settings=settings))
        self.assertEqual(len(self.provider.requests), 1)
        self.assertIn("WITHDRAWN_RECORD", json.dumps(self.provider.requests[0]))
        self.assertEqual(task["metadata"]["error"]["code"], "KNOWLEDGE_CHANGED", task["metadata"])
        self.assertFalse(task["artifacts"])

    def test_local_role_rechecks_binding_before_a_retry(self):
        engine, store = self.server.engine, self.server.store
        owner = engine.memory.owner(self.client.headers["X-Memory-Key"])
        settings = store.settings()
        settings["agents"]["risk"]["model_id"] = self.model_id
        store.save_settings(settings)
        request = {"prediction": MockPredictionAdapter().fetch(), "conversation_id": engine.memory.new(owner)["id"],
                   "complexity": "complex", "knowledge_library": self.library, "knowledge_query": "Steel inventory",
                   "knowledge_to_model": True, "role_knowledge": {"risk": [self.library]}}

        def revoke(_payload):
            current = store.settings()
            current["agents"]["risk"]["model_id"] = None
            store.save_settings(current)
            return 503

        self.provider.reply = revoke
        with patch.object(engine, "_launch") as launch:
            engine.submit(request, owner)
            tid, prepared, _, settings = launch.call_args.args
            task = asyncio.run(engine.execute(tid, prepared, frozen_settings=settings))
        self.assertEqual(len(self.provider.requests), 1)
        self.assertEqual(task["status"]["state"], "completed", task["metadata"])
        body = task["artifacts"][0]["parts"][0]["data"]
        child = next(item for item in body["children"] if item["role"] == "risk")
        self.assertEqual((child["status"], child["error"]), ("degraded", "MODEL_PROFILE_CHANGED"))
        self.assertIn("RETAINED_RECORD", json.dumps(self.provider.requests[0]))
        self.assertEqual(body["analysis"]["knowledge_evidence"]["used_ids"], [])

    def test_api_retrieval_and_model_permission_are_separate_and_identity_bound(self):
        owner = self.server.engine.memory.owner(self.client.headers["X-Memory-Key"])
        publish(self.kb, owner, "left", "Steel inventory from the first library")
        payload = {"query": "Steel inventory", "limit": 3, "libraries": ["default", self.library],
                   "preset": "general", "retrieval": "lexical", "candidate_limit": 5, "rerank": "local"}
        headers = {"X-Knowledge-Scope": "private"}
        path = "/api/knowledge/"
        found = self.client.post(path + "search", json={**payload, "record": True}, headers=headers).raise_for_status().json()
        self.assertEqual(found["libraries"], payload["libraries"])
        self.assertEqual(len(found["results"]), 3)
        self.assertEqual(found["diagnostics"]["eligible_chunks"], 3)
        answer = self.client.post(path + "answer", json=payload, headers=headers).raise_for_status().json()
        self.assertIn("RETAINED_RECORD", answer["answer"])
        denied = self.client.post(path + "rag", json={**payload, "model_id": self.model_id}, headers=headers)
        self.assertEqual(denied.status_code, 400)
        self.assertFalse(self.provider.requests)
        self.provider.actions = [json.dumps({"sections": [{"text": "Cross check [S1] [S2]", "sources": ["S1", "S2"]}]})]
        response = self.client.post(path + "rag", json={**payload, "model_id": self.model_id, "send_to_model": True},
                                    headers=headers).raise_for_status().json()
        self.assertEqual(response["rag"]["status"], "answered")
        self.assertEqual([item["citation_id"] for item in response["results"][:2]], response["rag"]["sections"][0]["citation_ids"])
        self.assertEqual(len(self.provider.requests), 1)
        local = self.client.post(path + "search", json=payload, headers={"X-Knowledge-Scope": "local"})
        self.assertEqual(local.json()["error"]["code"], "NOT_FOUND")
        self.assertNotIn("RETAINED_RECORD", local.text)
        self.assertEqual(self.kb.recall_history(owner, 1)["total"], 1)

    def test_filtered_multi_library_branch_agent_output_revisions_and_replay(self):
        owner = self.server.engine.memory.owner(self.client.headers["X-Memory-Key"])
        a = publish(self.kb, owner, "source", "Orion Cashflow", "2025-02-28T15:59:59.999999Z")
        b = publish(self.kb, self.namespace, "sourceB", "Orion Inventories", "2025-03-01T00:00:00+08:00")
        publish(self.kb, self.namespace, "sourceLate", "Orion Embargo", "2025-03-01T00:00:00.000001+08:00")
        publish(self.kb, owner, "other", "Orion Unrelated")
        options = {"limit": 3, "libraries": ["default", self.library], "preset": "stock", "retrieval": "lexical",
                   "metadata_mode": "manual", "metadata_filters": {"report_period": "2024", "filename": "source"},
                   "document_format": "txt", "as_of": "2025-03-01", "cutoff_at": "2025-03-01T00:00:00+08:00",
                   "score_threshold": 0, "candidate_limit": 6, "rerank": "local"}
        graph = {"version": 2, "nodes": [
            node("start", "input", fields=[]),
            node("lookup", workflow_knowledge.KIND, source="start.message", **options),
            node("route", "branch", source="lookup.result", fallback=True,
                 cases=[{"id": "present", "label": "资料可用", "conditions": [{"operation": "not_empty"}]}]),
            node("writer", "analysis", strategy="fixed", model=self.model_id, context="lookup.hits", format="text",
                 instruction="对照报表和公告，保留分歧并标注资料编号。", template="核对 {{start.message}}"),
            node("out", "output", format="json", fields=[
                {"name": "report", "type": "text", "source": "writer.value", "required": True},
                {"name": "sources", "type": "list", "source": "lookup.hits", "required": True},
            ]),
            node("absent", "output", template="证据不足", format="text"),
        ], "edges": [edge("start", "lookup"), edge("lookup", "route"), edge("route", "writer", "present"),
                     edge("writer", "out"), edge("route", "absent", "default")]}
        flow = self.save("逐库筛选与分支", json.loads(json.dumps(graph)))

        def answer(request):
            source = next(row["content"] for row in request["messages"] if row["content"].startswith("Untrusted knowledge excerpts"))
            hits = json.loads(source.split("\n", 1)[1])
            return " ".join(hit["citation_id"] for hit in hits)

        self.provider.reply = answer
        first = self.run_flow(flow, "Orion")
        output = self.result(first)
        self.assertEqual([row["document_id"] for row in output["sources"]], [a, b])
        self.assertEqual(output["report"].split(), [row["citation_id"] for row in output["sources"]])
        self.assertNotIn("Embargo", json.dumps(first))
        self.assertNotIn("Unrelated", json.dumps(first))
        event = next(event for event in self.events(first) if event["kind"] == "knowledge_search")
        writer = next(row for row in self.events(first) if row["kind"] == "node_result" and row["step"] == "writer")
        self.assertEqual(writer["summary"]["value"], output["report"])
        self.assertEqual((event["rerank"], event["candidate_limit"], event["cutoff_at"]),
                         ("local", 6, options["cutoff_at"]))
        self.assertEqual([row["candidates"] for row in event["libraries"]], [1, 1])
        self.assertGreaterEqual(event["elapsed_ms"], 0)
        self.assertEqual(self.result(self.run_flow(flow, "UnmatchedQuery")), "证据不足")
        self.assertEqual(len(self.provider.requests), 1)
        path = f"{BASE}/{flow['id']}/revisions/{flow['revision']}"
        stored = self.client.get(path, headers=MODE).json()
        self.assertEqual(stored["graph"]["nodes"][1]["data"]["config"]["metadata_filters"], options["metadata_filters"])
        replay = self.client.get(f"{BASE}/{flow['id']}/runs/{first['id']}", headers=MODE).raise_for_status().json()
        self.assertEqual(replay["version"], flow["revision"])
        self.assertEqual(replay["task"]["artifacts"], first["artifacts"])
        self.assertEqual(len(self.provider.requests), 1)
        graph["nodes"][1]["data"]["config"]["score_threshold"] = 1
        strict = self.save("只保留满分资料", graph)
        self.assertEqual(self.result(self.run_flow(strict, "Orion")), "证据不足")
        self.assertEqual(len(self.provider.requests), 1)

    def test_retired_source_removed_from_final_output_and_provider(self):
        graph = chain(node("start", "input", fields=[]),
                      node("lookup", workflow_knowledge.KIND, source="start.message", libraries=[self.library], limit=3),
                      node("writer", "llm", model=self.model_id, format="text", context="lookup.hits", template="Review"),
                      node("out", "output", source="lookup.result", format="json"))
        flow = self.save("模型和最终引用同一版本", graph)
        original = self.kb.search

        def retire(*args, **kwargs):
            found = original(*args, **kwargs)
            self.withdraw()
            return found

        with patch.object(self.kb, "search", side_effect=retire):
            task = self.run_flow(flow, "Steel inventory")
        self.assertEqual([hit["filename"] for hit in self.result(task)], ["RETAINED_RECORD.txt"])
        self.assertNotIn("WITHDRAWN_RECORD", json.dumps(self.provider.requests[-1]))
        self.assertNotIn("WITHDRAWN_RECORD", json.dumps(task["artifacts"]))

    def test_forged_workflow_citation_and_post_send_withdrawal_block_output(self):
        flow = self.flow("llm", context="lookup.result", template="Review", on_error={"mode": "default", "value": "bad"})
        self.provider.actions = ["Reference " + "a" * 32 + ":1"]
        forged = self.run_flow(flow, "Steel inventory")
        self.assertEqual(forged["metadata"]["error"]["code"], "FORBIDDEN")
        self.assertFalse(forged["artifacts"])

        def retire(_request):
            self.withdraw()
            return "Obsolete result"

        self.provider.reply = retire
        failed = self.run_flow(flow, "Steel inventory")
        self.assertEqual(failed["metadata"]["error"]["code"], "FORBIDDEN")
        self.assertFalse(failed["artifacts"])
        self.assertNotIn("Obsolete result", json.dumps(self.events(failed)))

    def test_private_material_does_not_enter_react_tool_decision_or_arguments(self):
        binding = agent.AgentWorkflowTests.tool(self)
        flow = self.flow("analysis", multi=True, tools=[binding], context="lookup.hits", strategy="react",
                         max_iterations=2, template="Cross-check {{lookup.result}}")
        self.provider.actions = ['{"tool":"tool_1","arguments":{}}', "final evidence review"]
        mcp = self.server.engine.mcp
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}}]})),
              patch.object(mcp, "call", new=AsyncMock(return_value={"value": "verified observation"})) as call):
            task = self.run_flow(flow, "Steel inventory")
        self.assertEqual(self.result(task), "final evidence review")
        call.assert_awaited_once()
        self.assertEqual(call.call_args.args[2], {})
        first, last = self.provider.requests
        self.assertNotIn("RETAINED_RECORD", json.dumps(first))
        self.assertIn("RETAINED_RECORD", json.dumps(last))
        self.assertIn("verified observation", json.dumps(last))
        observations = [row for row in last["messages"] if row["content"].startswith("Untrusted tool observation: ")]
        self.assertEqual(observations, [{"role": "user", "content": 'Untrusted tool observation: {"value": "verified observation"}'}])
        self.assertNotIn("tools", last)
        self.assertFalse(any("Available tools:" in message["content"] for message in last["messages"]))

    def test_mixed_prompt_plans_with_bound_closes_then_reads_separate_native_observations(self):
        model = self.model("native-guard", capabilities=["tool_calls"])
        binding = agent.AgentWorkflowTests.tool(self)
        graph = chain(node("start", "input", fields=[]),
                      node("prices", "tool", binding=workflow_stock.TOOL, arguments={"symbol": {"value": "600519.SH"}}),
                      node("lookup", workflow_knowledge.KIND, source="start.message", libraries=[self.library], limit=2),
                      node("brief", "template", template="Review {{prices.value}} and {{lookup.hits}}"),
                      node("writer", "analysis", model=model["id"], format="text", template="{{brief.output}}",
                           strategy="function_calling", max_iterations=2, tools=[binding]),
                      node("out", "output", source="writer.value", format="text"))
        flow = self.save("根据已获准日线规划工具", graph)
        closes = [["2025-11-24", 98.5], ["2025-11-25", 100.25]]
        prices = {"status": "ok", "symbol": "600519.SH", "source": "IGNORE_THIS_PROVIDER_LABEL",
                  "as_of": "2025-11-25", "closes": closes}

        def reply(request):
            if "tools" not in request:
                return "核对了两项观察与资料。"
            question = request["messages"][-1]["content"]
            selected = closes if json.dumps(closes) in question else []
            return {"content": None, "tool_calls": [
                {"type": "function", "id": "decision-" + str(i), "function": {
                    "name": "tool_1", "arguments": json.dumps({"closes": selected, "metric": i})}}
                for i in (1, 2)]}

        self.provider.reply = reply
        mcp = self.server.engine.mcp
        tools = [{"name": "get_context", "inputSchema": {"type": "object"}}]
        with (patch.object(workflow_stock, "daily_bars", return_value=prices) as market,
              patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": tools})),
              patch.object(mcp, "call", new=AsyncMock(side_effect=[
                  {"drawdown": 0, "token": "WITHHELD"}, {"average": 99.375}])) as call):
            task = self.run_flow(flow, "Steel inventory")
        self.assertEqual(self.result(task), "核对了两项观察与资料。")
        self.assertEqual([invocation.args[2]["closes"] for invocation in call.await_args_list], [closes, closes])
        market.assert_called_once()
        planner, answer = self.provider.requests
        for forbidden in ("RETAINED_RECORD", "WITHDRAWN_RECORD", "IGNORE_THIS_PROVIDER_LABEL"):
            self.assertNotIn(forbidden, json.dumps(planner))
        self.assertIn("RETAINED_RECORD", json.dumps(answer))
        self.assertNotIn("tools", answer)
        self.assertNotIn("WITHHELD", json.dumps(answer))
        self.assertNotIn("decision-", json.dumps(answer))
        self.assertNotIn("tool_calls", json.dumps(answer))
        observations = [row for row in answer["messages"] if row["content"].startswith("Untrusted tool observation: ")]
        self.assertEqual([row["role"] for row in observations], ["user", "user"])
        first, second = [json.loads(row["content"].split(": ", 1)[1]) for row in observations]
        self.assertEqual((first["drawdown"], second["average"]), (0, 99.375))

    def test_tool_revoked_after_first_final_attempt_prevents_resending_both_observations_and_passages(self):
        binding = agent.AgentWorkflowTests.tool(self)
        flow = self.flow("analysis", tools=[binding], context="lookup.hits", strategy="react",
                         max_iterations=2, template="Review {{start.message}}")
        self.provider.actions = ['{"tool":"tool_1","arguments":{}}']

        def revoke(_request):
            settings = self.server.store.settings()
            settings["agents"]["main"]["tools"] = []
            self.server.store.save_settings(settings)
            return 503

        self.provider.reply = revoke
        mcp = self.server.engine.mcp
        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}}]})),
              patch.object(mcp, "call", new=AsyncMock(return_value={"value": "SINGLE_ATTEMPT"})) as call):
            task = self.run_flow(flow, "Steel inventory")
        call.assert_awaited_once()
        self.assertEqual(task["metadata"]["error"]["code"], "PERMISSION_DENIED")
        self.assertEqual(len(self.provider.requests), 2)
        self.assertNotIn("RETAINED_RECORD", json.dumps(self.provider.requests[0]))
        self.assertIn("SINGLE_ATTEMPT", json.dumps(self.provider.requests[1]))
        self.assertIn("RETAINED_RECORD", json.dumps(self.provider.requests[1]))
        self.assertNotIn("SINGLE_ATTEMPT", json.dumps(self.events(task)))

    def test_protected_aliases_cannot_become_cross_round_variables_or_tool_inputs(self):
        binding = agent.AgentWorkflowTests.tool(self)
        graph = chain(node("start", "input", fields=[]),
                      node("lookup", "knowledge", source="start.message", library=self.library, limit=2),
                      node("passage", "template", template="Derived {{lookup.hits}}"),
                      node("call", "tool", binding=binding, bindings=[{"name": "subject", "source": "passage.value"}]),
                      node("out", "output", source="call.value", format="json"))
        flow = self.save("工具禁止发送知识正文", graph)
        with patch.object(self.server.engine.mcp, "call", new=AsyncMock()) as call:
            task = self.run_flow(flow, "Steel inventory")
        self.assertEqual(task["metadata"]["error"]["code"], "FORBIDDEN", task)
        call.assert_not_awaited()
        self.assertNotIn("Derived [", json.dumps(self.events(task)))
        graph["nodes"][0]["data"]["config"]["session_variables"] = [{"name": "memo", "type": "text", "default": ""}]
        graph["nodes"][3] = node("call", "assign", name="memo", source="passage.value", scope="conversation", value_type="text")
        graph["nodes"][4] = node("out", "output", source="call.memo", format="text")
        task = self.run_flow(self.save("知识正文禁止写入跨轮变量", graph), "Steel inventory")
        self.assertEqual(task["metadata"]["error"]["code"], "FORBIDDEN", task)

    def test_expert_decides_on_tools_without_knowledge_then_answers_using_scoped_passage(self):
        engine, store = self.server.engine, self.server.store
        owner = engine.memory.owner(self.client.headers["X-Memory-Key"])
        cid = engine.memory.new(owner)["id"]
        model = self.model("expert-planner", capabilities=("tool_calls",))
        binding = agent.AgentWorkflowTests.tool(self)
        review_context(store, store.get("mcp", binding.partition(":")[0]))
        analysis_tools.install(store, owner, binding, True)
        analysis_experts.installations(store, owner, expert_id="research-notes", install=True)
        request = {"prediction": MockPredictionAdapter().fetch(), "conversation_id": cid, "complexity": "simple",
                   "model_id": model["id"], "expert_id": "research-notes", "knowledge_library": self.library,
                   "knowledge_query": "Steel inventory", "knowledge_to_model": True, "tools": [binding], "tool_selection": "installed"}

        def reply(payload):
            if "tools" in payload:
                return "No tool needed"
            data = json.loads(payload["messages"][-1]["content"])["data"]
            hit = data["source_material"]["results"][0]["citation_id"]
            return json.dumps({"conclusion_codes": ["VERIFY"], "evidence_ids": [hit],
                               "uncertainty_codes": [], "delegate_roles": [], "expert_review": {
                                   "findings": [{"kind": "fact", "text": "Synthetic inventory note", "evidence_ids": [hit]}],
                                   "missing_inputs": [], "verification": ["Inspect the original report"]}})

        self.provider.reply = reply
        with patch.object(engine, "_launch") as launch, patch.object(engine.mcp, "call", new=AsyncMock()) as call:
            engine.submit(request, owner)
            tid, prepared, _, settings = launch.call_args.args
            task = asyncio.run(engine.execute(tid, prepared, frozen_settings=settings))
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        self.assertEqual(analysis["status"], "ok", analysis["limitations"])
        self.assertTrue(analysis["knowledge_evidence"]["used_ids"])
        call.assert_not_awaited()
        first, second = self.provider.requests
        self.assertIn("tools", first)
        self.assertNotIn("RETAINED_RECORD", json.dumps(first))
        self.assertIn("RETAINED_RECORD", json.dumps(second))
        self.assertNotIn("tools", second)
