"""Verify the messages actually sent to a loopback model after knowledge access changes."""
import json
import unittest
import uuid
from unittest.mock import AsyncMock, patch

import test_workflow_agent_node as agent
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

    def flow(self, kind, *, multi=False, wait=False, transform=None, **config):
        search = (node("lookup", workflow_knowledge.KIND, source="start.message", limit=3,
                       libraries=[self.library, "default"]) if multi else
                  node("lookup", "knowledge", source="start.message", limit=3, library=self.library))
        review = [node("review", "human", prompt="请确认", fields=[], wait_seconds=60)] if wait else []
        graph = chain(node("start", "input", fields=[]), search, *([transform] if transform else []), *review,
                      node("writer", kind, model=self.model_id, format="text", **config),
                      node("out", "output", source="writer.value", format="text"))
        return self.save("资料撤回后复核", graph)

    def withdraw(self):
        self.kb.retire(self.namespace, self.document["id"])

    def test_receipts_reference_sources_without_persisting_passages_or_rewriting_history(self):
        flow = self.flow("llm", multi=True, context="lookup.result", template="交叉核对")
        task = self.run_flow(flow, "Steel inventory")
        self.assertEqual(self.result(task), "answer")
        text = "Steel inventory WITHDRAWN_RECORD"
        self.assertIn(text, json.dumps(self.provider.requests[0]))
        events = self.server.store.events(task["id"])
        self.assertNotIn(text, json.dumps(events))
        search = next(event for event in events if event["kind"] == "knowledge_search")
        self.assertIn(self.document["id"], {item["source_version"] for item in search["citations"]})
        self.withdraw()
        old_hit = {"citation_id": "doc:1", "document_id": "doc", "source_hash": "digest",
                   "text": text, "metadata": {"note": text}, "location": "p1"}
        old = {"lookup.result": [old_hit], "lookup.hits": [old_hit]}
        for data in (old, json.dumps(old)[:-5] + "…"):
            self.server.store.append_event(task["id"], {"kind": "node_result", "step": "lookup", "summary": data})
            self.server.store.append_event(task["id"], {"kind": "step", "step": "out", "input_summary": data})
        original = self.server.store.events(task["id"])
        self.assertIn(text, json.dumps(original))
        visible = self.events(task)
        self.assertNotIn(text, json.dumps(visible))
        self.assertIn("doc:1", json.dumps(visible))
        self.assertEqual(original, self.server.store.events(task["id"]))
        body = {"workflow_debug": True, "summary": old}
        debug = {"artifacts": [{"parts": [{"data": body}]}]}
        self.assertNotIn(text, json.dumps(workflow_knowledge.public_task(debug)))
        self.assertEqual(body["summary"]["lookup.hits"][0]["text"], text)
        self.assertEqual(workflow_knowledge.receipt_preview({"text": text}), {"text": text})
        partial = {"citation_id": "doc:1", "text": text, "count": 0, "more": False}
        self.assertEqual(workflow_knowledge.receipt_preview(partial), {"citation_id": "doc:1", "count": 0, "more": False})
        self.assertEqual(partial["text"], text)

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

    def resume_after_withdrawal(self, flow):
        task = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex,
                                  "message": "Steel inventory", "parameters": {}})
        pending = self.waiting(task, "review")
        self.withdraw()
        response = self.client.post(f"/api/tasks/{task}/continue", headers=MODE,
                                    json={"node": "review", "request_id": pending["request_id"], "values": {}})
        self.assertEqual(response.status_code, 202, response.text)
        return self.terminal(task)

    def test_agent_context_masks_both_aliases_after_human_resume(self):
        flow = self.flow("analysis", wait=True, context="lookup.result", instruction="Use {{lookup.hits}}",
                         template="Report {{lookup.result}}")
        self.assert_filtered(self.resume_after_withdrawal(flow), dedicated=True)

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

    def assert_blocked(self, task, requests):
        self.assertEqual(len(self.provider.requests), requests)
        self.assertEqual(task["metadata"]["error"]["code"], "FORBIDDEN")
        failure = next(row for row in self.events(task) if row["kind"] == "node_result"
                       and row.get("step") == "writer" and row["status"] == "failed")
        self.assertIn("lookup", failure["reason"])
        self.assertNotIn("WITHDRAWN_RECORD", failure["reason"])

    def test_llm_retry_rechecks_knowledge_even_when_default_is_enabled(self):
        flow = self.flow("llm", context="lookup.result", template="Report {{start.message}}",
                         retry={"count": 1, "interval_ms": 5, "backoff": 1},
                         on_error={"mode": "default", "value": "不可降级"})

        def withdraw_after_send(_request):
            if len(self.provider.requests) == 1:
                self.withdraw()
                return 503
            return "must not retry"

        self.provider.reply = withdraw_after_send
        task = self.run_flow(flow, "Steel inventory")
        self.assert_blocked(task, 1)
        self.assertIn("WITHDRAWN_RECORD", json.dumps(self.provider.requests[0]))

    def test_llm_fallback_rechecks_direct_reference(self):
        fallback = self.model("backup")["id"]
        flow = self.flow("llm", template="Report {{lookup.hits}}", retry={"count": 0, "interval_ms": 0, "backoff": 1},
                         on_error={"mode": "model", "model": fallback})

        def withdraw_after_send(_request):
            if len(self.provider.requests) == 1:
                self.withdraw()
                return 503
            return "must not use backup"

        self.provider.reply = withdraw_after_send
        self.assert_blocked(self.run_flow(flow, "Steel inventory"), 1)

    def withdraw_during_tool(self, **config):
        binding = agent.AgentWorkflowTests.tool(self)
        flow = self.flow("analysis", multi=True, tools=[binding], template="Report {{lookup.result}}", **config)
        mcp = self.server.engine.mcp

        async def revoke(*_args, **_kwargs):
            self.withdraw()
            return {"note": "ok"}

        with (patch.object(mcp, "discover", new=AsyncMock(return_value={"tools": [
                {"name": "get_context", "inputSchema": {"type": "object"}}]})),
              patch.object(mcp, "call", new=AsyncMock(side_effect=revoke)) as call):
            task = self.run_flow(flow, "Steel inventory")
        call.assert_awaited_once()
        return task

    def test_react_rechecks_knowledge_after_tool_before_second_turn(self):
        self.provider.actions = ['{"tool":"tool_1","arguments":{}}', '{"final":"must not continue"}']
        task = self.withdraw_during_tool(strategy="react", context="lookup.hits",
                                         on_error={"mode": "default", "value": "不可降级"})
        self.assert_blocked(task, 1)

    def test_fixed_agent_rechecks_knowledge_after_tool(self):
        self.assert_blocked(self.withdraw_during_tool(strategy="fixed"), 0)

    def test_legacy_analysis_rechecks_knowledge_after_tool(self):
        self.assert_blocked(self.withdraw_during_tool(), 0)

    def test_derived_template_after_resume_blocks_even_with_dedicated_context(self):
        transform = node("summary", "template", template="Report {{lookup.hits}}")
        flow = self.flow("llm", wait=True, transform=transform, context="lookup.result", template="{{summary.value}}")
        self.assert_blocked(self.resume_after_withdrawal(flow), 0)

    def test_unrelated_upstream_retrieval_does_not_block_model(self):
        transform = node("summary", "template", template="Report {{start.message}}")
        flow = self.flow("llm", transform=transform, template="{{summary.value}}")
        task = self.run_withdrawn(flow)
        self.assertEqual(self.result(task), "answer")
        self.assertEqual(self.provider.requests[0]["messages"][-1]["content"], "Report Steel inventory")
        self.assertFalse(any(row["kind"] == "model_context" for row in self.events(task)))
