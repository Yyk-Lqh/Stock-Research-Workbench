"""Verify the messages actually sent to a loopback model after knowledge access changes."""
import json
import unittest
import uuid
from unittest.mock import patch

import test_workflow_extended_nodes as extended
import test_workflow_llm as llm
from stock_predict_mailer.control import workflow_knowledge
from test_workflow_chat import MODE
from test_workflow_extended_nodes import chain
from test_workflow_nodes import node


class KnowledgeGuardTests(unittest.TestCase):
    access = llm.LLMWorkflowTests.access
    model = llm.LLMWorkflowTests.model
    save = llm.LLMWorkflowTests.save
    run_flow = llm.LLMWorkflowTests.run_flow
    submit = llm.LLMWorkflowTests.submit
    terminal = llm.LLMWorkflowTests.terminal
    events = llm.LLMWorkflowTests.events
    result = llm.LLMWorkflowTests.result
    waiting = extended.ExtendedWorkflowTests.waiting

    def setUp(self):
        llm.LLMWorkflowTests.setUp(self)
        self.model_id = self.model("knowledge-guard")["id"]
        self.kb = self.server.engine.knowledge
        owner = self.server.engine.memory.owner(self.client.headers["X-Memory-Key"])
        self.library = self.kb.create_library(owner, {"name": "复核资料"})["id"]
        self.namespace = self.kb.library_owner(owner, self.library)
        self.kb.profile(self.namespace, {**self.kb.profile(self.namespace), "retrieval": "lexical"})
        for marker in ("RETAINED_RECORD", "WITHDRAWN_RECORD"):
            self.document = self.kb.upload(self.namespace, marker + ".txt", f"Steel inventory {marker}".encode(),
                                           {"document_date": "2025-01-01", "available_date": "2025-01-01"})
            self.assertEqual(self.kb.process_one()["status"], "ready")

    def flow(self, kind, *, multi=False, wait=False, **config):
        search = (node("lookup", workflow_knowledge.KIND, source="start.message", limit=3,
                       libraries=[self.library, "default"]) if multi else
                  node("lookup", "knowledge", source="start.message", limit=3, library=self.library))
        review = [node("review", "human", prompt="请确认", fields=[], wait_seconds=60)] if wait else []
        graph = chain(node("start", "input", fields=[]), search, *review,
                      node("writer", kind, model=self.model_id, format="text", **config),
                      node("out", "output", source="writer.value", format="text"))
        return self.save("资料撤回后复核", graph)

    def withdraw(self):
        self.kb.retire(self.namespace, self.document["id"])

    def run_withdrawn(self, flow):
        search = self.kb.search

        def withdraw_after_search(owner, query, **kwargs):
            result = search(owner, query, **kwargs)
            if owner == self.namespace:
                self.withdraw()
            return result

        with patch.object(self.kb, "search", side_effect=withdraw_after_search):
            return self.run_flow(flow, "Steel inventory")

    def assert_filtered(self, task, *, dedicated=False):
        self.assertEqual(self.result(task), "answer")
        self.assertEqual(len(self.provider.requests), 1)
        messages = self.provider.requests[0]["messages"]
        payload = json.dumps(messages)
        self.assertNotIn("WITHDRAWN_RECORD", payload)
        self.assertNotIn(self.document["id"], payload)
        self.assertIn("RETAINED_RECORD", payload)
        if dedicated:
            self.assertEqual([m["role"] for m in messages if "RETAINED_RECORD" in m["content"]], ["user"])
            self.assertTrue(any(m["content"].startswith("Untrusted knowledge excerpts:") for m in messages))
        receipts = [item for item in self.events(task) if item["kind"] == "model_context"]
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]["discarded"], 1)
        self.assertEqual([item["filename"] for item in receipts[0]["citations"]], ["RETAINED_RECORD.txt"])

    def test_llm_context_masks_both_aliases_in_all_roles(self):
        flow = self.flow("llm", multi=True, context="lookup.hits", messages=[
            {"role": "system", "mode": "plain", "content": "Use {{lookup.result}}"},
            {"role": "user", "mode": "jinja2", "content": 'Report {{ vars["lookup.hits"] }}'},
        ])
        self.assert_filtered(self.run_withdrawn(flow), dedicated=True)

    def test_agent_context_masks_both_aliases_after_human_resume(self):
        flow = self.flow("analysis", wait=True, context="lookup.result", instruction="Use {{lookup.hits}}",
                         template="Report {{lookup.result}}")
        task = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex,
                                  "message": "Steel inventory", "parameters": {}})
        pending = self.waiting(task, "review")
        self.withdraw()
        response = self.client.post(f"/api/tasks/{task}/continue", headers=MODE,
                                    json={"node": "review", "request_id": pending["request_id"], "values": {}})
        self.assertEqual(response.status_code, 202, response.text)
        self.assert_filtered(self.terminal(task), dedicated=True)

    def test_llm_direct_reference_keeps_authorized_list_for_jinja_loop(self):
        flow = self.flow("llm", messages=[{"role": "user", "mode": "jinja2",
                                          "content": 'Report {% for hit in vars["lookup.result"] %}{{ hit["text"] }}{% endfor %}'}])
        self.assert_filtered(self.run_withdrawn(flow))

    def test_agent_direct_reference_checks_template_and_instruction_once(self):
        flow = self.flow("analysis", multi=True, instruction="Use {{lookup.result}}", template="Report {{lookup.hits}}")
        self.assert_filtered(self.run_withdrawn(flow))

    def test_legacy_analysis_direct_reference_is_checked(self):
        flow = self.flow("analysis", template="Report {{lookup.result}}")
        self.assert_filtered(self.run_withdrawn(flow))
