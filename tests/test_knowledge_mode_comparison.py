"""Two actual standard tasks, encrypted histories and a loopback model. Comparison itself is read-only."""
import json
import time
import unittest
from unittest.mock import patch

import test_workflow_knowledge_guards as guards
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control import analysis_experts
from test_knowledge_mode_integration import publish

STANDARD = {"X-Analysis-Mode": "standard", "X-Knowledge-Scope": "private"}
QUESTION = "比较应收账款变化 QUESTION_MARKER"


class ExpertComparisonTests(unittest.TestCase):
    access = guards.KnowledgeGuardTests.access
    model = guards.KnowledgeGuardTests.model

    def setUp(self):
        guards.KnowledgeGuardTests.setUp(self)
        self.engine = self.server.engine
        self.owner = self.engine.memory.owner(self.client.headers["X-Memory-Key"])
        self.store = self.server.store
        settings = self.store.settings()
        settings["default_model_id"] = self.model_id
        self.store.save_settings(settings)
        for method in ("research-notes", "risk-scenarios"):
            analysis_experts.installations(self.store, self.owner, expert_id=method, install=True)
        self.prediction = {**MockPredictionAdapter().fetch(), "subject": "600519.SH"}
        self.secret = publish(self.kb, self.namespace, "annual_private", "OrionCashflow PRIVATE_EXCERPT")
        publish(self.kb, self.owner, "risk_private", "OrionCashflow OTHER_EXCERPT")

    def seed(self, method, *, question=QUESTION, libraries=None, kind="inference", conversation=None, **fields):
        def reply(request):
            data = json.loads(request["messages"][-1]["content"])["data"]
            refs = [row["citation_id"] for row in data["source_material"]["results"]]
            return json.dumps({"conclusion_codes": ["VERIFY"], "evidence_ids": data["allowed_evidence_ids"],
                               "delegate_roles": [], "uncertainty_codes": [],
                               "expert_review": {"findings": [{"kind": kind, "text": "PRIVATE_REVIEW", "section": "drivers",
                                                               "evidence_ids": refs[:1]}],
                                                 "verification": ["PRIVATE_CHECK"], "missing_inputs": []}})

        self.provider.reply = reply
        body = {"conversation_id": conversation or self.engine.memory.new(self.owner)["id"], "message": question,
                "prediction": self.prediction, "expert_id": method, "knowledge_query": "OrionCashflow",
                "knowledge_to_model": True, "knowledge_libraries": libraries or [self.library],
                "knowledge_options": {"retrieval": "lexical"}, **fields}
        task = self.client.post("/api/tasks", headers=STANDARD, json=body).raise_for_status().json()
        tid = task["id"]
        for _ in range(400):
            task = self.client.get("/api/tasks/" + tid, headers=STANDARD).raise_for_status().json()
            if task["status"]["state"] in ("completed", "failed", "canceled") and tid not in self.engine.active:
                break
            time.sleep(0.04)
        self.assertEqual(task["status"]["state"], "completed", task["metadata"])
        analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
        self.assertEqual(analysis["status"], "ok", analysis["limitations"])
        self.assertEqual(analysis["expert_review"]["findings"][0]["kind"], kind)
        return tid

    def pair(self, left, right, status=200):
        count = len(self.provider.requests)
        with (patch.object(self.engine, "submit", side_effect=AssertionError),
              patch.object(self.kb, "search", side_effect=AssertionError)):
            res = self.client.get("/api/tasks/compare", params={"left": left, "right": right}, headers=STANDARD)
        self.assertEqual(res.status_code, status, res.text)
        self.assertEqual(len(self.provider.requests), count)
        for marker in ("QUESTION_MARKER", "OrionCashflow", "PRIVATE_", "OTHER_", self.library, self.namespace,
                       self.secret, "annual_private", "risk_private", "复核资料", "source_hash", "knowledge_library"):
            self.assertNotIn(marker, res.text)
        return res.json()

    def test_actual_expert_citations_are_counted_separately_from_other_role_or_main_references(self):
        first = self.seed("research-notes", libraries=[self.library, "default"])
        second = self.seed("risk-scenarios", kind="risk")
        before = self.store.task(first)
        result = self.pair(first, second)["expert_comparison"]
        self.assertTrue(result["same_question"])
        self.assertEqual(result["shared_citations"], 1)
        a, b = result["experts"]
        self.assertEqual(a["name"], analysis_experts.resolve("research-notes").name)
        self.assertEqual(b["name"], analysis_experts.resolve("risk-scenarios").name)
        self.assertEqual(a["sections"], ["主张与原文证据"])
        self.assertEqual(b["sections"], ["压力触发与领先指标"])
        self.assertEqual((a["available"], a["cited"], b["available"], b["cited"]), (2, 1, 1, 1))
        self.assertEqual((a["findings"]["inference"], b["findings"]["risk"]), (1, 1))
        self.assertEqual((a["verification"], b["missing_inputs"]), (1, 0))
        self.assertTrue(a["cutoff_at"])
        self.assertEqual(self.pair(second, first)["expert_comparison"]["experts"], [b, a])
        self.assertEqual(before, self.store.task(first))
        self.assertEqual(len(self.provider.requests), 2)

    def test_different_questions_disjoint_sources_and_unavailable_history_are_not_reported_as_same_question(self):
        conversation = self.engine.memory.new(self.owner)["id"]
        first = self.seed("research-notes", conversation=conversation)
        second = self.seed("risk-scenarios", question="此次估值还有哪些风险", libraries=["default"], conversation=conversation)
        third = self.seed("risk-scenarios", constraints=["仅检查合并报表"])
        comparison = self.pair(first, second)["expert_comparison"]
        self.assertIs(comparison["same_question"], False)
        self.assertEqual(comparison["shared_citations"], 0)
        self.assertIs(self.pair(first, third)["expert_comparison"]["same_question"], False)
        with self.store.db() as con:
            con.execute("DELETE FROM conversation_turns WHERE conversation=(SELECT conversation FROM memory_tasks WHERE task=?)", (first,))
        self.assertIsNone(self.pair(first, second)["expert_comparison"]["same_question"])

    def test_empty_turns_and_changed_report_receipts_do_not_inherit_other_questions_or_statistics(self):
        first = self.seed("research-notes", question="")
        second = self.seed("risk-scenarios", question="")
        self.assertIsNone(self.pair(first, second)["expert_comparison"]["same_question"])
        task = self.store.task(second)
        review = task["artifacts"][0]["parts"][0]["data"]["analysis"]["expert_review"]
        review["findings"][0]["text"] = "PRIVATE_CHANGED_RECEIPT"
        self.store.task(second, task)
        self.assertNotIn("expert_comparison", self.pair(first, second))

    def test_revoked_evidence_or_foreign_identity_cannot_produce_comparison_details(self):
        first, second = self.seed("research-notes"), self.seed("risk-scenarios", libraries=["default"])
        pair = self.pair(first, second)
        self.assertIn("expert_comparison", pair)
        del pair["expert_comparison"]
        self.kb.library_action(self.owner, self.library, "archive")
        self.assertEqual(self.pair(first, second), pair)
        self.kb.library_action(self.owner, self.library, "restore")
        self.assertIn("expert_comparison", self.pair(second, first))
        self.kb.retire(self.namespace, self.secret)
        self.assertEqual(self.pair(first, second), pair)
        self.client.headers["X-Memory-Key"] = self.engine.memory.create_owner()["key"]
        self.assertEqual(self.pair(first, second, 404), self.pair(first, "missing", 404))
