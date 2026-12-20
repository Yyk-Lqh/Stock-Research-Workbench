"""Provider-wire checks for workflow history derived from private retrievals."""
import json
import unittest

import test_workflow_knowledge_guards as guards
from test_workflow_chat import BASE, MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node


class KnowledgeMemoryGuardTests(unittest.TestCase):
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

    def run_turn(self, flow, *, kept=0, skipped=0):
        task = self.run_flow(flow, "Steel inventory")
        self.result(task)
        receipts = [row for row in self.events(task) if row["kind"] == "model_memory"]
        self.assertEqual(len(receipts), 1)
        memory = receipts[0]
        self.assertEqual(memory["turns"], kept)
        self.assertEqual(memory.get("discarded", 0), skipped)
        if skipped:
            self.assertIn("知识", memory["reason"])
            self.assertNotIn("WITHDRAWN_RECORD", json.dumps(memory))
        return task

    def test_knowledge_history_reused_only_while_authorized(self):
        flow = self.flow("llm", memory_turns=2, context="lookup.hits", template="Q {{start.message}}")
        self.provider.actions = ["first WITHDRAWN_RECORD", "second", "still authorized", "finished"]
        self.run_turn(flow)
        self.run_turn(flow, kept=1)
        self.assertIn("first WITHDRAWN_RECORD", json.dumps(self.provider.requests[-1]))
        self.withdraw()
        self.run_turn(flow, skipped=2)
        self.run_turn(flow, kept=1, skipped=1)
        for request in self.provider.requests[2:]:
            self.assertNotIn("WITHDRAWN_RECORD", json.dumps(request))
            self.assertIn("RETAINED_RECORD", json.dumps(request))
            self.assertTrue(all(set(row) == {"role", "content"} for row in request["messages"]))
        self.assertIn("still authorized", json.dumps(self.provider.requests[-1]))

    def test_parameter_extraction_history_is_also_scoped_to_authorized_sources(self):
        graph = chain(node("start", "input", fields=[]),
                      node("lookup", "knowledge", library=self.library, source="start.message", limit=3),
                      node("writer", "extract", strategy="model", model=self.model_id, source="start.message",
                           memory_turns=2, inference="prompt", instruction="Use {{lookup.hits}}",
                           fields=[field("summary", "text")]),
                      node("out", "output", source="writer.summary", format="text"))
        flow = self.save("知识提取历史", graph)
        self.provider.actions = ['{"summary":"WITHDRAWN_RECORD"}', '{"summary":"clean"}']
        self.run_turn(flow)
        self.withdraw()
        self.run_turn(flow, skipped=1)
        self.assertNotIn("WITHDRAWN_RECORD", json.dumps(self.provider.requests[-1]))
        self.assertIn("RETAINED_RECORD", json.dumps(self.provider.requests[-1]))

    def legacy_turn(self, task, reply):
        old_pair = [{"role": "user", "content": "previous"}, {"role": "assistant", "content": reply}]
        with self.server.store.db() as con:
            changed = con.execute("UPDATE workflow_llm_turns SET body=? WHERE task=?",
                                  (self.server.engine.memory.seal(old_pair), task["id"]))
            self.assertEqual(changed.rowcount, 1)

    def plain_graph(self):
        return chain(node("start", "input", fields=[]),
                     node("writer", "llm", model=self.model_id, memory_turns=2, template="Q {{start.message}}", format="text"),
                     node("out", "output", format="text", source="writer.value"))

    def test_plain_workflow_keeps_legacy_history_without_retrieval(self):
        flow = self.save("普通模型对话", self.plain_graph())
        self.legacy_turn(self.run_turn(flow), "legacy plain answer")
        self.run_turn(flow, kept=1)
        self.assertIn("legacy plain answer", json.dumps(self.provider.requests[-1]))

    def test_unsigned_legacy_knowledge_turn_cannot_follow_a_revision_removing_retrieval(self):
        flow = self.flow("llm", memory_turns=2, context="lookup.result", template="Q {{start.message}}")
        self.legacy_turn(self.run_turn(flow), "WITHDRAWN_RECORD")
        self.withdraw()
        response = self.client.put(f"{BASE}/{flow['id']}", headers=MODE, json={
            "name": flow["name"], "graph": self.plain_graph(), "base_revision": flow["revision"]})
        self.assertEqual(response.status_code, 200, response.text)
        self.run_turn(response.json(), skipped=1)
        self.assertNotIn("WITHDRAWN_RECORD", json.dumps(self.provider.requests[-1]))
        self.run_turn(response.json(), kept=1, skipped=1)
        self.assertNotIn("WITHDRAWN_RECORD", json.dumps(self.provider.requests[-1]))
