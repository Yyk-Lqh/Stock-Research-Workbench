"""单步训练预测不登记正式结果，变量邮件执行时复查合成标记。"""
import unittest
import uuid
from unittest.mock import patch

import model_service_fixture as fixtures
import test_workflow_extended_nodes as extended
import test_workflow_research as research
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import prediction_catalog
from test_workflow_chat import MODE
from test_workflow_extended_nodes import chain, field
from test_workflow_nodes import node


class PredictionGuardTests(unittest.TestCase):
    setUp = extended.ExtendedWorkflowTests.setUp
    tearDown = extended.ExtendedWorkflowTests.tearDown
    access = extended.ExtendedWorkflowTests.access
    save = extended.ExtendedWorkflowTests.save
    submit = extended.ExtendedWorkflowTests.submit
    terminal = extended.ExtendedWorkflowTests.terminal
    waiting = extended.ExtendedWorkflowTests.waiting
    resume = research.ResearchWorkflowTests.resume
    result = extended.ExtendedWorkflowTests.result
    events = extended.ExtendedWorkflowTests.events

    @unittest.skipIf(prediction_catalog.dependencies(), "需要本地训练依赖")
    def test_debug_and_downstream_debug_do_not_register_a_reusable_prediction(self):
        store = self.server.store
        owner = self.server.engine.memory.owner(self.access())
        config = fixtures.train_fixture(store.root)
        fixtures.grant_fixture_snapshot(store.root, owner, config["snapshot"])
        prediction_catalog.enable(store, owner, config["version"], {"enabled": True})
        graph = chain(node("start", "input", fields=[]),
                      node("trained", "trained_prediction", **config),
                      node("out", "output", format="json", source="trained.prediction"))
        flow = self.save("合成评分", graph)

        def registered():
            with store.db() as con:
                return [row[0] for row in con.execute("SELECT id FROM state WHERE id LIKE ?",
                                                      (owner + ":" + prediction_catalog.PREFIX + "%",))]

        for key in ("trained", "out"):
            with self.subTest(debug=key):
                spec = {"mode": "custom", "graph": flow["graph"], "key": uuid.uuid4().hex, "debug": key}
                reply = self.client.post("/api/tasks", headers=MODE, json={"workflow": spec, "message": "", "parameters": {}})
                self.assertEqual(reply.status_code, 202, reply.text)
                task = self.terminal(reply.json()["id"])
                self.assertEqual(task["status"]["state"], "completed", task.get("metadata"))
                debug = task["artifacts"][0]["parts"][0]["data"]
                self.assertTrue(debug["workflow_debug"])
                self.assertEqual(debug["node"], key)
                trained = next(event["summary"] for event in self.events(task)
                               if event["kind"] == "node_result" and event["step"] == "trained")
                self.assertIsInstance(trained, dict)
                self.assertEqual(trained["prediction"]["value"], trained["score"])
                self.assertEqual(trained["source"]["snapshot"], config["snapshot"])
                self.assertEqual(debug["summary"]["trained.prediction" if key == "trained" else "out.value"],
                                 trained["prediction"])
                self.assertIn("prediction_id", trained["prediction"])
                self.assertTrue(any(event["kind"] == "trained_prediction" and event["synthetic"] for event in self.events(task)))
                self.assertEqual(registered(), [])

        submission = {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": {}}
        tid = self.submit(flow, submission)
        prediction = self.result(self.terminal(tid))
        self.assertEqual(self.submit(flow, submission), tid)
        self.assertEqual(registered(), [owner + ":" + prediction["prediction_id"]])
        self.assertEqual(prediction_catalog.verify(store, owner, prediction)["model_version"], config["version"])
        with self.assertRaises(ServiceError) as denied:
            prediction_catalog.verify(store, "other", prediction)
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_synthetic_prediction_needs_mail_permission_even_without_a_mock_llm(self):
        self.access()
        store = self.server.store
        recipient = "qa@example.invalid"
        actions = [{"id": key, "label": key, "style": "primary"} for key in ("send", "skip")]

        def form(name, fields):
            return node(name, "human", dialog=name, prompt="核对交付", channel="webapp",
                        wait_seconds=60, actions=actions, fields=fields)

        graph = chain(node("start", "input", fields=[]),
                      node("trained", "trained_prediction", version="demo", snapshot="demo", subject="SYN001",
                           cutoff="2025-01-01", horizon=1),
                      node("out", "output", source="trained.score", format="text", continue_flow=True),
                      form("mail_confirm", []), form("mail_recipient", [field("recipient", "text")]),
                      node("send", "delivery", source="out.value", recipient="mail_recipient.recipient"))
        for link in graph["edges"][-2:]:
            link["output"] = "send"
        with patch.object(prediction_catalog, "validate_run"), patch.object(prediction_catalog, "run") as predict:
            flow = self.save("评分邮件", graph)
            for synthetic, allowed in ((True, False), (True, True), (False, False)):
                with self.subTest(synthetic=synthetic, allowed=allowed):
                    predict.return_value = {"prediction": {"value": 0, "synthetic": synthetic}, "source": {"synthetic": synthetic}}
                    settings = store.settings()
                    settings["mail"].update(transport="file", recipient_allowlist=[recipient], allow_synthetic=allowed)
                    store.save_settings(settings)
                    tid = self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": {}})
                    self.resume(tid, "mail_confirm", "send")
                    self.resume(tid, "mail_recipient", "send", {"recipient": recipient})
                    task = self.terminal(tid)
                    self.assertEqual(self.result(task), "0")
                    receipt = task["artifacts"][0]["parts"][0]["data"]["workflow_outputs"][-1]["receipt"]
                    if synthetic and not allowed:
                        self.assertEqual(receipt, {"status": "failed", "error": "PERMISSION_DENIED"})
                        self.assertFalse(list((store.root / "agent-outbox").glob("*.eml")))
                    else:
                        self.assertEqual(receipt["status"], "simulated")
