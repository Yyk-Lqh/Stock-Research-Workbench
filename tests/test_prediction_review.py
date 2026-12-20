"""预测交付复核。只使用临时工作区、合成预测和文件投递。"""
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import test_workflow_chat as chat
import test_workflow_extended_nodes as extended
from stock_predict_mailer.agent_service.adapters import MockContextAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from test_workflow import graph
from test_workflow_chat import BASE, MODE

ADDRESS = "qa@example.invalid"


def reviewed_graph():
    value = graph()
    value["nodes"][-1]["data"]["config"] = {"review_seconds": 3600}
    return value


class PredictionReviewTests(unittest.TestCase):
    tearDown = chat.WorkflowChatTests.tearDown
    access = chat.WorkflowChatTests.access
    save = chat.WorkflowChatTests.save
    payload = chat.WorkflowChatTests.payload
    submit = chat.WorkflowChatTests.submit
    terminal = chat.WorkflowChatTests.terminal
    restart_console = extended.ExtendedWorkflowTests.restart_console

    def setUp(self):
        chat.WorkflowChatTests.setUp(self)
        self.key = self.access()
        self.policy(transport="file", recipient_allowlist=[ADDRESS], allow_synthetic=True)
        self.flow = self.save("报告复核", reviewed_graph(),
                              inputs={"prediction": True, "notify": False, "recipients": False, "context": False, "chart_data": False})

    def policy(self, **change):
        store = self.server.store
        settings = store.settings()
        settings["mail"].update(change)
        store.save_settings(settings)

    def start(self):
        context = MockContextAdapter().fetch()
        payload = self.payload(self.flow, notify=True, recipients=[ADDRESS], context=context, chart_data=context.pop("chart_data"))
        self.await_review(payload)
        return payload

    def await_review(self, payload):
        self.tid = self.submit(self.flow, payload)
        self.path = "/api/tasks/" + self.tid
        for _ in range(200):
            pending = self.server.engine.pauses.get(self.tid)
            if pending:
                break
            time.sleep(.025)
        else:
            self.fail(self.server.store.task(self.tid)["status"])
        self.pending = pending
        self.assertEqual(pending.node, "mail")
        self.assertNotIn(ADDRESS.encode(), pending.checkpoint)
        self.assertEqual(self.outbox(), [])
        self.assertEqual(self.client.get(self.path + "/report", headers=MODE).json()["error"]["code"], "NOT_READY")

    def outbox(self):
        return list((self.f.root / "agent-outbox").glob("*.eml"))

    def review(self):
        return self.client.get(self.path + "/delivery-review", headers=MODE)

    def respond(self, action, **change):
        return self.client.post(self.path + "/continue", headers=MODE, json={
            "request_id": self.pending.request_id, "node": "mail", "action": action, "values": {}, **change})

    def completed(self):
        task = self.terminal(self.tid)
        self.assertEqual(task["status"]["state"], "completed", task.get("metadata", {}).get("error"))
        self.assertIsNone(self.server.engine.pauses.get(self.tid))
        return task["artifacts"][0]["parts"][0]["data"]

    def test_partial_delivery_is_degraded_after_direct_and_reviewed_runs(self):
        recipients = [ADDRESS, "other@example.invalid"]
        self.policy(recipient_allowlist=recipients)
        for review in (True, False):
            if not review:
                self.flow = self.save("直接交付", graph(), inputs={"prediction": True, "notify": False, "recipients": False})
            payload = self.payload(self.flow, notify=True, recipients=recipients)
            with self.subTest(review=review), patch.object(
                self.server.engine, "notify", side_effect=[{"status": "simulated"}, ServiceError("MAIL_UNCERTAIN", "本地模拟")]
            ) as send:
                if review:
                    self.await_review(payload)
                    send.assert_not_called()
                    self.assertEqual(self.respond("send").status_code, 202)
                else:
                    self.tid = self.submit(self.flow, payload)
                result = self.completed()
                self.assertEqual(send.await_count, 2)
                self.assertEqual(result["mail"]["status"], "partial")
                events = self.server.store.events(self.tid)
                row, = [e for e in events if e["kind"] == "node_result" and e["step"] == "mail"]
                self.assertEqual((row["status"], row["summary"]["mail_status"]), ("degraded", "partial"))
                self.assertEqual(row["summary"]["delivery_counts"], {"simulated": 1, "uncertain": 1})
                self.assertNotIn("@", str(row["summary"]))
                self.assertEqual(self.submit(self.flow, payload), self.tid)
                self.assertEqual(send.await_count, 2)
        self.assertEqual(self.outbox(), [])

    def test_owner_preview_restart_send_once_and_keep_original_analysis(self):
        payload = self.start()
        self.assertEqual(self.submit(self.flow, payload), self.tid)
        preview = self.review()
        self.assertEqual(preview.status_code, 200, preview.text)
        detail = preview.json()
        self.assertEqual(detail["recipients"], [ADDRESS])
        self.assertEqual(detail["transport"], "file")
        self.assertIn("DEMO.SZ", detail["report"])
        self.assertIn("<svg", detail["charts"][0]["svg"])
        self.assertEqual(preview.headers["cache-control"], "no-store")
        self.assertNotIn("report_path", detail)
        self.assertEqual(detail["request_id"], self.pending.request_id)
        self.assertNotEqual(self.client.get(self.path + "/delivery-review").status_code, 200)
        self.access()
        self.assertEqual(self.review().status_code, 403)
        self.assertEqual(self.respond("send").status_code, 403)
        self.restart_console(self.key)
        self.assertEqual(self.review().json(), detail)
        self.assertEqual(self.respond("send", request_id="stale").json()["error"]["code"], "WORKFLOW_CONFLICT")
        self.assertEqual(self.respond("send", values={"recipient": "injected@example.invalid"}).status_code, 400)
        self.assertEqual(self.respond("timeout").status_code, 400)
        self.assertEqual(self.respond("send").status_code, 202)
        self.assertEqual(self.respond("send").json()["error"]["code"], "WORKFLOW_CONFLICT")
        data = self.completed()
        self.assertEqual(data["analysis"]["analysis_id"], detail["analysis_id"])
        self.assertEqual(data["mail"]["status"], "simulated")
        self.assertEqual(len(self.outbox()), 1)
        self.assertTrue(Path(data["report_path"]).is_file())
        self.assertNotEqual(self.review().status_code, 200)
        events = self.server.store.events(self.tid)
        self.assertEqual([e["action"] for e in events if e["kind"] == "delivery_review"], ["send"])
        self.assertEqual(sum(e["kind"] == "plan" for e in events), 1)
        self.assertEqual([e["step"] for e in events if e["kind"] == "step" and e["status"] == "completed"].count("report"), 1)
        self.assertTrue(data["analysis"]["charts"])

    def test_recheck_policy_skip_cancel_expire_and_no_notify(self):
        self.start()
        self.policy(recipient_allowlist=[])
        self.assertEqual(self.respond("send").status_code, 403)
        self.policy(recipient_allowlist=[ADDRESS], allow_synthetic=False)
        self.assertEqual(self.respond("send").status_code, 403)
        self.policy(allow_synthetic=True, sender="other@example.invalid")
        self.assertEqual(self.respond("send").json()["error"]["code"], "MAIL_ENDPOINT_CHANGED")
        self.assertEqual(self.respond("skip").status_code, 202)
        self.assertIsNone(self.completed()["mail"])
        self.start()
        deadline = datetime.fromtimestamp(self.pending.expires, UTC)
        with patch("stock_predict_mailer.control.orchestrator.utcnow", return_value=deadline):
            self.server.engine.expire_workflow_inputs()
        self.assertIsNone(self.completed()["mail"])
        self.assertEqual([e["action"] for e in self.server.store.events(self.tid) if e["kind"] == "delivery_review"], ["timeout"])
        self.assertEqual(self.respond("send").json()["error"]["code"], "WORKFLOW_CONFLICT")
        self.start()
        self.client.post(self.path + "/cancel", headers=MODE, json={}).raise_for_status()
        self.assertEqual(self.terminal(self.tid)["status"]["state"], "canceled")
        self.assertIsNone(self.server.engine.pauses.get(self.tid))
        self.assertNotEqual(self.review().status_code, 200)
        self.tid = self.submit(self.flow, self.payload(self.flow, notify=False))
        self.assertIsNone(self.completed()["mail"])
        self.assertEqual(self.outbox(), [])

    def test_revise_and_reject_keep_frozen_report_without_delivery(self):
        for action in ("revise", "reject"):
            with self.subTest(action=action):
                self.start()
                original = self.review().json()
                self.assertEqual(self.respond(action).status_code, 202)
                result = self.completed()
                self.assertIsNone(result["mail"])
                self.assertEqual(result["analysis"]["analysis_id"], original["analysis_id"])
                self.assertTrue(Path(result["report_path"]).is_file())
                self.assertEqual([event["action"] for event in self.server.store.events(self.tid)
                                  if event["kind"] == "delivery_review"], [action])
                self.assertEqual(self.respond("send").json()["error"]["code"], "WORKFLOW_CONFLICT")
                self.assertFalse(self.outbox())

    def test_accepted_reply_rechecks_permissions_after_restart(self):
        self.start()
        with patch.object(self.server.engine, "_resume_paused"):
            self.assertEqual(self.respond("send").status_code, 202)
            self.policy(recipient_allowlist=[])
        self.restart_console(self.key)
        self.assertEqual(self.terminal(self.tid)["metadata"]["error"]["code"], "PERMISSION_DENIED")
        self.assertFalse(self.outbox())

    def test_mcp_endpoint_and_mail_grant_cannot_change_behind_confirmation(self):
        service = self.f.mcp()
        self.policy(transport="mcp", mcp_server_id=service["id"], mcp_tool="send_email")
        with patch.object(self.server.engine.mcp, "call") as call:
            self.start()
            self.assertEqual(self.review().json()["transport"], "mcp")
            self.server.store.put("mcp", {**service, "enabled": False}, service["id"])
            self.assertEqual(self.respond("send").status_code, 403)
            self.server.store.put("mcp", {**service, "env": {"FIXTURE": "changed"}}, service["id"])
            self.assertEqual(self.respond("send").json()["error"]["code"], "MAIL_ENDPOINT_CHANGED")
            self.assertEqual(self.respond("skip").status_code, 202)
            self.assertIsNone(self.completed()["mail"])
            call.assert_not_called()

    def test_wait_cannot_outlive_prediction_and_all_recipients_need_permission(self):
        other = "other@example.invalid"
        self.policy(recipient_allowlist=[ADDRESS, other])
        payload = self.payload(self.flow, notify=True, recipients=[ADDRESS, other])
        until = datetime.now(UTC) + timedelta(minutes=4)
        payload["parameters"]["prediction"]["valid_until"] = until.isoformat()
        self.await_review(payload)
        self.assertLessEqual(self.pending.expires, until.timestamp())
        self.assertEqual(self.review().json()["recipients"], [ADDRESS, other])
        self.policy(recipient_allowlist=[ADDRESS])
        self.assertEqual(self.respond("send").status_code, 403)
        self.assertEqual(self.respond("skip").status_code, 202)
        self.assertIsNone(self.completed()["mail"])
        self.assertEqual(self.outbox(), [])

    def test_full_prediction_chain_uses_one_budget_and_keeps_the_renderers(self):
        value = reviewed_graph()
        checks = ["prediction_check", "forecast_history", "facts_audit", "series_audit", "mail_check"]
        nodes = value["nodes"]
        nodes[2:3] = [{"id": key, "data": {"type": "tool", "label": key, "config": {"tool": key}}} for key in checks]
        nodes[-3]["data"]["config"] = {"renderer": "chart_line"}
        nodes[-2]["data"]["config"] = {"renderer": "report_evidence"}
        value["edges"] = [{"source": a["id"], "target": b["id"], "condition": "always"}
                          for a, b in zip(nodes[:-1], nodes[1:], strict=True)]
        self.flow = self.save("来源核对", value)
        self.assertFalse(self.flow["inputs"]["notify"])
        self.assertFalse(self.flow["inputs"]["recipients"])
        self.start()
        checkpoint = self.server.engine.pauses.checkpoint(self.pending)
        self.assertEqual(checkpoint["steps"], 11)
        preview = self.review().json()
        self.assertEqual(self.respond("send").status_code, 202)
        data = self.completed()
        self.assertEqual(data["analysis"]["analysis_id"], preview["analysis_id"])
        self.assertEqual(data["analysis"]["charts"][0]["renderer"], "chart_line")
        self.assertIn("<title>来源核对</title>", Path(data["report_path"]).read_text(encoding="utf8"))
        self.assertEqual(data["mail"]["status"], "simulated")
        self.assertEqual(data["usage"]["calls"], checkpoint["calls"] + 1)
        history = self.client.get("/api/memory/tools/history", headers=MODE).json()["items"]
        self.assertEqual([row["binding"] for row in reversed(history) if row["source"] == "check"], checks)
        self.assertIn(("report", "report_evidence"), [(item["source"], item["binding"]) for item in history])
        self.assertIn(("chart", "chart_line"), [(item["source"], item["binding"]) for item in history])
        self.assertEqual((history[0]["source"], history[0]["status"]), ("mail", "simulated"))
        self.assertEqual([e["step"] for e in self.server.store.events(self.tid)
                          if e["kind"] == "step" and e["status"] == "completed" and e["step"] in checks], checks)

    def test_plan_distinguishes_optional_review_and_disabled_notification(self):
        workflow = {"mode": "custom", "key": "preview", "graph": reviewed_graph()}
        request = self.payload(self.flow, notify=True, recipients=[ADDRESS])["parameters"]
        for notify, expected in ((True, "conditional"), (False, "skip")):
            request["notify"] = notify
            response = self.client.post("/api/workflows/preview", headers=MODE, json={"workflow": workflow, "request": request})
            self.assertEqual(response.status_code, 200, response.text)
            delivery = next(n for n in response.json()["nodes"] if n["id"] == "mail")
            self.assertEqual(delivery["state"], expected)
            if notify:
                self.assertIn("复核", delivery["reason"])
        self.assertFalse(self.server.engine.pauses.ids())
        self.assertFalse(self.outbox())

    def test_invalid_wait_and_anonymous_submission_rejected(self):
        for invalid in (0, -1, True, "3600", None, 86401):
            value = reviewed_graph()
            value["nodes"][-1]["data"]["config"]["review_seconds"] = invalid
            rejected = self.client.post(BASE, headers=MODE, json={"name": "错误配置", "graph": value})
            self.assertEqual(rejected.status_code, 400)
        body = self.payload(self.flow, notify=True, recipients=[ADDRESS])["parameters"]
        body["workflow"] = {"mode": "custom", "key": "anonymous", "graph": reviewed_graph()}
        del self.client.headers["X-Memory-Key"]
        self.assertEqual(self.client.post("/api/tasks", headers=MODE, json=body).status_code, 403)
        self.assertFalse(self.outbox())
