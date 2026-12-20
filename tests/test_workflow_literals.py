"""Business objects must survive a round trip, while embedded credentials never enter drafts."""
import json
import unittest

import test_workflow_nodes as fixtures
from stock_predict_mailer.control import workflow, workflow_tool_fields, workflow_values, workflow_wiring
from test_workflow_chat import BASE, MODE
from test_workflow_nodes import edge, node


def sample(default):
    declared = {"name": "metadata", "type": "object", "default": default, "required": True}
    return {"version": 2, "nodes": [node("entry", "input", fields=[declared]),
                                    node("result", "output", source="entry.metadata", format="json")],
            "edges": [edge("entry", "result")]}


class LiteralTests(unittest.TestCase):
    setUp = fixtures.VariableWorkflowTests.setUp
    tearDown = fixtures.VariableWorkflowTests.tearDown
    access = fixtures.VariableWorkflowTests.access
    save = fixtures.VariableWorkflowTests.save
    submit = fixtures.VariableWorkflowTests.submit
    terminal = fixtures.VariableWorkflowTests.terminal
    run_flow = fixtures.VariableWorkflowTests.run_flow

    def test_safe_data_is_identical_after_save_load_and_run(self):
        self.access()
        detail = {"environment": "dev", "headers": {"score": 1, "enabled": False},
                  "score": 0, "token_count": 18, "envelope": []}
        saved = self.save("业务默认值", sample(detail))
        reopened = self.client.get(f"{BASE}/{saved['id']}", headers=MODE).json()
        self.assertEqual(reopened["graph"]["nodes"][0]["data"]["config"]["fields"][0]["default"], detail)
        task = self.run_flow(reopened, "核对原值")
        self.assertEqual(task["status"]["state"], "completed")
        self.assertEqual(fixtures.VariableWorkflowTests.result(self, task), detail)

    def test_unsafe_literal_refused_by_inline_validation_and_incomplete_draft(self):
        self.access()
        for item in ({"headers": {"Authorization": "PRIVATE-MARKER"}}, {"rows": [{"x-api-key": "PRIVATE-MARKER"}]},
                     {"value": "Bearer PRIVATE-MARKER"}, {"access_token": "PRIVATE-MARKER"},
                     {"cookie": "PRIVATE-MARKER"}, {"privateKey": "PRIVATE-MARKER"}):
            with self.subTest(keys=list(item)):
                with self.assertRaises(workflow_wiring.WiringError) as denied:
                    workflow.validate_graph(sample(item), None, None)
                self.assertEqual(denied.exception.issues[0]["field"], "fields.0.default")
                response = self.client.post(BASE, headers=MODE, json={"name": "拒绝", "draft": True, "graph": sample(item)})
                self.assertEqual(response.status_code, 400, response.text)
                self.assertNotIn("PRIVATE-MARKER", response.text)
                self.assertIn("凭据", response.text)
        self.assertFalse(any(row["name"] == "拒绝" for row in self.client.get(BASE, headers=MODE).json()["items"]))

    def test_unapplied_edit_and_subgraph_cannot_store_secrets(self):
        self.access()
        for raw in ('{"password":"PRIVATE-MARKER"}', '{"secret": "PRIVATE-MARKER', '{"api\\u005fkey":"PRIVATE-MARKER"}',
                    json.dumps(["Bearer PRIVATE-MARKER"])):
            draft = {"config": {"fields": [{"name": "metadata", "defaultRaw": raw}]}}
            response = self.client.post(BASE, headers=MODE, json={"name": "拒绝", "draft": True, "graph": sample({}),
                                         "draft_edits": [["entry", draft]]})
            self.assertEqual(response.status_code, 400, response.text)
            self.assertNotIn("PRIVATE-MARKER", response.text)
            self.assertIn("凭据", response.text)
        with self.assertRaises(workflow_values.FieldError):
            workflow_tool_fields.guard_literals({"body": sample({"token": "PRIVATE-MARKER"})}, "loop")
        workflow_tool_fields.guard_literals({"session_variables": [{"name": "news", "defaultRaw": '{"envelope":'}]}, "start")
