"""Security boundaries across A2A, the ordinary task path and workflow dataflow."""
import asyncio
import json
import unittest
import uuid
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import test_workflow_knowledge_guards as guards
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.analysis import AnalysisAgent, validate_expert_review
from stock_predict_mailer.agent_service.contracts import ServiceError, utcnow
from stock_predict_mailer.agent_service.reporting import render, saved_report
from stock_predict_mailer.control.a2a import A2AService
from stock_predict_mailer.control.knowledge_rag import validate_answer
from stock_predict_mailer.control.workflow_knowledge import _available_context, retrieve
from stock_predict_mailer.control.workflow_tools import knowledge_window
from test_a2a_knowledge import Fixture
from test_workflow_chat import MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node


class CrossModeGuards(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.addCleanup(self.fixture.close)
        self.engine, self.kb = self.fixture.engine, self.fixture.kb
        self.owner = self.fixture.owner
        model = self.fixture.store.put("models", {"name": "offline", "provider": "mock"})
        settings = self.fixture.store.settings()
        settings["default_model_id"] = model["id"]
        self.fixture.store.save_settings(settings)

    def publish(self, name, at):
        self.kb.upload(self.owner, name + ".txt", f"StockProbe {name}".encode(),
                       {"published_at": at, "available_at": at}, f"annual/{name}")
        self.assertEqual(self.kb.process_one()["status"], "ready")

    def test_today_is_capped_even_when_date_specified(self):
        now = datetime.fromisoformat("2026-01-01T00:00:00+00:00")
        self.publish("boundary", "2025-12-31T16:00:00-08:00")
        self.publish("later", "2026-01-01T08:00:01+08:00")
        self.fixture.grant("risk", ["annual"])
        for args in ({"as_of": "2026-01-01"}, {"cutoff_at": "2026-01-01T08:00:00+08:00"}, {}):
            with self.subTest(args=args), patch("stock_predict_mailer.control.workflow_knowledge.utcnow", return_value=now):
                out = asyncio.run(retrieve(self.kb, {"default": self.owner}, "StockProbe",
                                           {"limit": 3, **args}, "2026-01-01", Mock(), "search"))
                self.assertEqual([hit["filename"] for hit in out["hits"]], ["boundary.txt"])
                self.assertEqual(_available_context(self.kb, self.owner, out["hits"]), out["hits"])
            with self.subTest(args=args), patch("stock_predict_mailer.control.a2a.utcnow", return_value=now):
                found = self.fixture.ask("risk", {"query": "StockProbe", **args})["result"]
                self.assertEqual([hit["filename"] for hit in found["results"]], ["boundary.txt"])
                self.assertIn("cutoff_at", found)

    def test_workflow_and_a2a_agree_at_beijing_new_year_across_utc_dates(self):
        now = datetime.fromisoformat("2025-12-31T16:00:00Z")
        self.publish("prior", "2025-12-31T07:59:59.999999-08:00")
        self.publish("boundary", "2026-01-01T00:00:00+08:00")
        self.publish("later", "2025-12-31T08:00:00.000001-08:00")
        self.fixture.grant("risk", ["annual"])
        for day, expected in (("2025-12-31", {"prior.txt"}), ("2026-01-01", {"boundary.txt", "prior.txt"})):
            with self.subTest(day=day), patch("stock_predict_mailer.control.workflow_knowledge.utcnow", return_value=now):
                out = asyncio.run(retrieve(self.kb, {"default": self.owner}, "StockProbe",
                                           {"limit": 4, "as_of": day}, day, Mock(), "search"))
                self.assertEqual({hit["filename"] for hit in out["hits"]}, expected)
                self.assertEqual(_available_context(self.kb, self.owner, out["hits"]), out["hits"])
            with self.subTest(day=day), patch("stock_predict_mailer.control.a2a.utcnow", return_value=now):
                found = self.fixture.ask("risk", {"query": "StockProbe", "as_of": day})["result"]
                self.assertEqual({hit["filename"] for hit in found["results"]}, expected)
                self.assertEqual(found["as_of"], day)

    def test_same_hour_snapshot_is_available_only_at_or_after_fetch(self):
        fetched = "2025-01-01T12:34:56.123456Z"
        doc = self.kb.upload(self.owner, "snapshot.txt", b"WebRiskBeta confirmed snapshot",
                             {"available_date": fetched[:10]}, origin={"fetched_at": fetched})
        self.assertEqual(self.kb.process_one()["status"], "ready")
        baseline = self.kb.search(self.owner, "WebRiskBeta")["results"][0]
        self.assertEqual(doc["id"], baseline["document_id"])
        for generated, count in (("2025-01-01T12:00:00Z", 0), ("2025-01-01T12:34:56.123455Z", 0),
                                 (fetched, 1), ("2025-01-01T20:34:57+08:00", 1)):
            with self.subTest(generated=generated):
                request = {"_knowledge_owner": self.owner, "knowledge_query": "WebRiskBeta",
                           "prediction": {"generated_at": generated}}
                found = asyncio.run(self.engine.analysis_knowledge(request, **knowledge_window(request)))
                self.assertEqual(len(found["results"]), count)
                if count:
                    hit = found["results"][0]
                    self.assertEqual(hit["source_version"], baseline["document_id"])
                    self.assertEqual(hit["citation_id"], baseline["citation_id"])
                    self.assertEqual(hit["metadata"]["fetched_at"], fetched)

    def test_table_subject_and_unit_follow_the_verified_excerpt(self):
        source = ("# 合成甲股份有限公司 2024 年年度报告\n## 主营业务\n金额单位：人民币万元\n"
                  "|项目|本期|同比|\n|---|---|---|\n|营业收入|1,236.45|3.21%|\n|净利润|402.18|1.84%|")
        self.kb.upload(self.owner, "annual.md", source.encode(), {"available_date": "2025-02-28"},
                       "annual/report", segmentation={"mode": "financial"})
        self.assertEqual(self.kb.process_one()["status"], "ready")
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                result = asyncio.run(retrieve(self.kb, {"default": self.owner}, "营业收入", {"limit": 3},
                                              "2025-03-01", Mock(), "search", legacy_output=legacy))
                hits = result["hits"]
                self.assertLessEqual(len(json.dumps(hits, ensure_ascii=False).encode()), 8000)
                row = next(item for item in hits if "1,236.45" in item["text"])
                self.assertIn("合成甲", row["heading"])
                self.assertIn("万元", row["heading"])
                self.assertEqual(_available_context(self.kb, self.owner, hits), hits)
                self.assertFalse(_available_context(self.kb, self.owner, [{**row, "heading": "元"}]))
        request = {"_knowledge_owner": self.owner, "knowledge_query": "营业收入",
                   "prediction": {"generated_at": "2025-03-01T00:00:00Z"}}
        found = asyncio.run(self.engine.analysis_knowledge(request, **knowledge_window(request)))
        evidence = self.engine.workflow_evidence(request, found, {}, [])
        self.assertTrue(any("万元" in hit.get("heading", "") for hit in evidence))

    def test_a2a_current_window_and_domain_are_server_side_restrictions(self):
        self.fixture.grant("risk", ["annual"])
        self.publish("private", "2025-01-01T00:00:00Z")
        for invalid in ({"as_of": "2099-01-01"}, {"cutoff_at": "2099-01-01T11:00:00Z"},
                        {"cutoff_at": "2025-01-01T11:00:00"}, {"cutoff_at": "2025-01-01T11:00:00Z", "as_of": "2025-01-02"},
                        {"cutoff_at": None}, {"prior_day_only": False}):
            with self.subTest(invalid=invalid):
                body = self.fixture.ask("risk", {"query": "StockProbe", **invalid})
                self.assertIn("error", body)
        original = self.kb.search

        def revoke(*args, **kwargs):
            found = original(*args, **kwargs)
            self.fixture.grant("risk", ["somewhere else"])
            return found

        with patch.object(self.kb, "search", side_effect=revoke):
            body = self.fixture.ask("risk", {"query": "StockProbe"})
            self.assertEqual(body["error"]["data"]["code"], "PERMISSION_DENIED")
            self.assertNotIn("StockProbe", json.dumps(body))

    def test_a2a_lifecycle_cannot_access_anonymous_local_knowledge(self):
        local = self.engine.memory.local_knowledge_owner()
        self.kb.upload(local, "local.txt", b"ProtectedLocalFact", {"available_date": "2025-01-01"})
        self.assertEqual(self.kb.process_one()["status"], "ready")
        request = self.engine.prepare({"prediction": MockPredictionAdapter().fetch(),
                                       "knowledge_query": "ProtectedLocalFact"}, knowledge_owner=local)
        task = asyncio.run(self.engine.execute("local-unguessable", request))
        self.assertIn("ProtectedLocalFact", json.dumps(task["artifacts"]))
        self.fixture.grant("main", ["annual"])
        for method in ("tasks/get", "tasks/cancel"):
            rpc = {"id": "1", "method": method, "jsonrpc": "2.0", "params": {"id": task["id"]}}
            for role in ("main", "risk"):
                result = asyncio.run(A2AService(self.engine).dispatch(rpc, role, owner_key=self.fixture.key))
                self.assertEqual(result["error"]["data"]["code"], "NOT_FOUND")
                self.assertNotIn("ProtectedLocalFact", str(result))
        self.assertIn("ProtectedLocalFact", json.dumps(self.fixture.store.task(task["id"])))

    def test_inline_citation_cannot_rename_an_allowed_reference(self):
        refs = {"S1": "a" * 32 + ":1", "S2": "b" * 32 + ":1"}
        for text in ("Value [S99]", "数值［S99］", "结果【S2】", "结果 [S1, S7]", "假装引用 " + "c" * 32 + ":2",
                     "来源：S99", "Evidence (S 9)", "见 [S\u200b2]", "图表【s 2】", "伪造的来源 " + "c" * 32 + " ： 2"):
            with self.subTest(text=text), self.assertRaisesRegex(ServiceError, "引用"):
                validate_answer({"sections": [{"text": text, "sources": ["S1"]}]}, refs)
        data = {"sections": [{"text": "Value [S1], 2025", "sources": ["S1", "S1"]}]}
        self.assertEqual(validate_answer(data, refs)[0]["citation_ids"], [refs["S1"]])

    def test_expert_text_must_cite_the_same_allowed_items_as_the_finding(self):
        left, right = "a" * 32 + ":1", "b" * 32 + ":1"
        row = {"text": "核对 " + left, "kind": "fact", "evidence_ids": [left]}
        review = {"findings": [row], "verification": [], "missing_inputs": []}
        validate_expert_review(review, {left, right})
        for forged in (right, "c" * 64 + ":42", "c" * 32 + "：１"):
            with self.subTest(forged=forged), self.assertRaisesRegex(ServiceError, "引用"):
                validate_expert_review({**review, "findings": [{**row, "text": "引用 " + forged}]}, {left, right})
        with self.assertRaisesRegex(ServiceError, "引用"):
            validate_expert_review({**review, "verification": ["审核 " + right]}, {left})

    def test_report_formats_keep_dates_and_units_without_serializing_source_details(self):
        analysis = AnalysisAgent().analyze(MockPredictionAdapter().fetch())
        meta = {"document_date": "2025-01-01", "available_date": "2025-02-01", "report_period": "2024",
                "revision_kind": "edit", "revised_at": "2025-03-01T08:00:00Z",
                "row_timing": {"published_date": "2025-01-31"}, "origin": {"internal": "DO_NOT_RENDER"},
                "companies": ["HIDDEN_RAW_TAG"]}
        item = {"filename": "filing.md", "citation_id": "a" * 32 + ":1", "document_id": "a" * 32,
                "metadata": meta, "warnings": [], "text": "ROW_CONTENT", "heading": "<ref>金额单位 万元",
                "location": {"page": 3, "row": 5, "private": "DO_NOT_RENDER"}, "source_hash": "b" * 64}
        analysis["knowledge_evidence"] = {"as_of": "2025-03-31", "results": [item], "used_ids": []}
        plain, html = render(analysis)
        self.assertIn("<ref>", plain)
        self.assertNotIn("<ref>", html)
        self.assertIn("&lt;ref&gt;", html)
        for rendered in (plain, html):
            for marker in ("万元", "仅供核对", "页码 3", "表格行 5", "披露日期 2025-01-31",
                           "变更 人工编辑", "修订于 2025-03-01", "报告期 2024", "ROW_CONTENT"):
                self.assertIn(marker, rendered)
            for marker in ("DO_NOT_RENDER", "HIDDEN_RAW_TAG", "revision_kind"):
                self.assertNotIn(marker, rendered)
        # An older task has neither a library identifier nor a stamped report file.
        del analysis["knowledge_evidence"]["used_ids"]
        item["metadata"] = {"legacy": {"published_at": "2024-12-31T00:00:00Z", "internal": "DO_NOT_RENDER"}}
        body, status = saved_report(self.fixture.store.root, {"analysis": analysis})
        self.assertEqual(status, "reconstructed")
        self.assertIn("未记录引用状态", body.decode())
        self.assertIn("2024-12-31T00:00:00Z", body.decode())
        self.assertNotIn("DO_NOT_RENDER", body.decode())

    def test_revoked_material_never_reaches_standard_review_or_new_report(self):
        did = self.fixture.ready("annual/report", "StockProbe RevokedReport")
        request = self.engine.prepare({"prediction": MockPredictionAdapter().fetch(),
                                       "conversation_id": self.engine.memory.new(self.owner)["id"],
                                       "knowledge_query": "StockProbe", "knowledge_to_model": True,
                                       "complexity": "complex"}, self.owner)
        calls, original = [], self.engine.models.generate

        async def generate(mid, role, data, settings, budget):
            if role == "main":
                calls.append(json.dumps(data))
                if len(calls) == 1:
                    self.kb.retire(self.owner, did)
            return await original(mid, role, data, settings, budget)

        with patch.object(self.engine.models, "generate", side_effect=generate):
            task = asyncio.run(self.engine.execute("revoke-standard", request))
        self.assertEqual(len(calls), 1)
        self.assertIn("RevokedReport", calls[0])
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "KNOWLEDGE_CHANGED")
        self.assertNotIn("RevokedReport", json.dumps(task))
        self.assertFalse(any(row["kind"] == "report" for row in self.fixture.store.events(task["id"])))

    def test_normal_options_can_only_tighten_prediction_cutoff(self):
        p = MockPredictionAdapter().fetch()
        cutoff = datetime.fromisoformat(p["generated_at"]) - timedelta(hours=1)
        self.publish("previous", cutoff.isoformat())
        self.publish("next", (cutoff + timedelta(seconds=1)).isoformat())
        fields = {"prediction": p, "conversation_id": self.engine.memory.new(self.owner)["id"],
                  "knowledge_query": "StockProbe", "knowledge_to_model": True, "complexity": "simple"}
        for options in ({"cutoff_at": (utcnow() + timedelta(days=10)).isoformat()},
                        {"as_of": "2099-01-01"}, {"prior_day_only": False}, {"library": "default"},
                        {"limit": True}, {"cutoff_at": "2025-01-01"}, {"domains": []}):
            with self.subTest(options=options), self.assertRaises(ServiceError):
                self.engine.prepare({**fields, "knowledge_options": options}, self.owner)
        request = self.engine.prepare({**fields, "knowledge_options": {"cutoff_at": cutoff.isoformat(),
                                      "retrieval": "lexical", "limit": 3}}, self.owner)
        task = asyncio.run(self.engine.execute("bounded-standard", request))
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
        data = task["artifacts"][0]["parts"][0]["data"]
        for part in (data["knowledge"], data["analysis"]["knowledge_evidence"]):
            self.assertEqual(part["cutoff_at"], cutoff.isoformat())
            self.assertEqual([row["filename"] for row in part["results"]], ["previous.txt"])


class WorkflowMessageGuards(unittest.TestCase):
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
    waiting = guards.KnowledgeGuardTests.waiting

    def test_system_instructions_never_contain_passages(self):
        for kind, options in (
            ("llm", {"template": "Question", "system": "Read {{lookup.result}}"}),
            ("llm", {"messages": [{"role": "system", "mode": "jinja2", "content": '{{ vars["lookup.hits"] }}'},
                                  {"role": "user", "mode": "plain", "content": "Question"}]}),
            ("analysis", {"strategy": "fixed", "template": "Question", "instruction": "Apply {{lookup.result}}"}),
            ("llm", {"template": "Question", "system": "{{summary.value}}",
                     "transform": node("summary", "template", template="Derived {{lookup.result}}")}),
        ):
            with self.subTest(kind=kind, options=options):
                task = self.run_flow(self.flow(kind, **options), "Steel inventory")
                self.assertEqual(self.result(task), "answer")
                messages = self.provider.requests[-1]["messages"]
                self.assertEqual({m["role"] for m in messages if "RETAINED_RECORD" in m["content"]}, {"user"})

    def test_extracted_file_is_rechecked_on_resume(self):
        owner = self.server.engine.memory.owner(self.client.headers["X-Memory-Key"])
        doc = self.kb.upload(owner, "input.txt", b"WITHDRAWN_FILE", {"available_date": "2025-01-01"})
        self.assertEqual(self.kb.process_one()["status"], "ready")
        graph = chain(node("start", "input", fields=[field("file", "file")]),
                      node("source", "document", source="start.file"),
                      node("review", "human", prompt="check", fields=[], wait_seconds=60),
                      node("writer", "llm", template="Inspect {{source.value}}", model=self.model_id, format="text"),
                      node("out", "output", source="writer.value", format="text"))
        flow = self.save("提取后复核", graph)
        tid = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "test",
                                  "parameters": {"file": doc["id"]}})
        pending = self.waiting(tid, "review")
        self.kb.retire(owner, doc["id"])
        response = self.client.post(f"/api/tasks/{tid}/continue", headers=MODE,
                                    json={"node": "review", "request_id": pending["request_id"], "values": {}})
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(self.terminal(tid)["metadata"]["error"]["code"], "FORBIDDEN")
        self.assertFalse(self.provider.requests)
