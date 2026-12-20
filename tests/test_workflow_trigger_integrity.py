"""A durable workflow admission must survive a lost response, restart and history deletion."""
import sqlite3
import unittest
from unittest.mock import patch

import test_workflow_chat as chat
import test_workflow_extended_nodes as nodes
import test_workflow_github as github
import test_workflow_schedule as schedule
import test_workflow_webhook as webhook
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import workflow_webhook
from stock_predict_mailer.control.workflow_schedule import MAX_DELAY

BEFORE = schedule.timestamp("2031-05-01T00:59:30+00:00")


class TriggerIntegrityTests(unittest.TestCase):
    setUp = chat.WorkflowChatTests.setUp
    tearDown = chat.WorkflowChatTests.tearDown
    access = chat.WorkflowChatTests.access
    save = chat.WorkflowChatTests.save
    history = chat.WorkflowChatTests.history
    terminal = chat.WorkflowChatTests.terminal
    restart_console = nodes.ExtendedWorkflowTests.restart_console
    enable = webhook.WebhookTests.enable
    post = webhook.WebhookTests.post
    result = webhook.WebhookTests.result
    activate = github.GitHubTriggerTests.activate
    send = github.GitHubTriggerTests.send

    def interrupt(self, service, invoke):
        """Simulate interruption after durable creation, before the caller can update a receipt."""
        submit = service.submit
        accepted = []

        def after_commit(*args, **kwargs):
            accepted.append(submit(*args, **kwargs)["id"])
            raise sqlite3.OperationalError("模拟任务已入库后中断")

        with patch.object(service, "submit", side_effect=after_commit):
            with self.assertRaisesRegex(sqlite3.OperationalError, "已入库"):
                invoke()
        tid, = accepted
        self.assertEqual(self.terminal(tid)["status"]["state"], "completed")
        return tid

    def armed(self):
        token = self.access()
        owner = self.server.engine.memory.owner(token)
        flow = self.save("测试定时流程", schedule.graph())
        timer = self.server.workflow_schedules
        configured = timer.set(owner, flow["id"], {"revision": flow["revision"], "enabled": True}, now=BEFORE)
        return token, owner, flow, timer, schedule.timestamp(configured["next_at"])

    def test_schedule_restart_after_timeout_does_not_report_an_accepted_task_as_missed(self):
        token, owner, flow, timer, due = self.armed()
        tid = self.interrupt(timer, lambda: timer.tick(due))
        self.restart_console(token)
        restored = self.server.workflow_schedules
        restored.tick(due + MAX_DELAY + 1)
        receipt = restored.status(owner, flow["id"])
        self.assertEqual(receipt["last_status"], "submitted")
        self.assertEqual(receipt["last_task"], tid)
        self.assertEqual(receipt["next_at"], "2031-05-02T01:00:00+00:00")
        self.assertEqual([row["id"] for row in self.history(flow)], [tid])

    def test_deleted_task_does_not_reopen_a_schedule_slot_after_interruption(self):
        token, owner, flow, timer, due = self.armed()
        tid = self.interrupt(timer, lambda: timer.tick(due))
        self.server.engine.delete_task(tid, "professional")
        self.restart_console(token)
        with patch.object(self.server.engine, "submit", wraps=self.server.engine.submit) as submit:
            self.server.workflow_schedules.tick(due + 1)
        submit.assert_not_called()
        self.assertEqual(self.history(flow), [])
        self.assertEqual(self.server.workflow_schedules.status(owner, flow["id"])["last_task"], tid)

    def test_deleted_task_does_not_reopen_a_webhook_event_after_interruption(self):
        token = self.access()
        owner = self.server.engine.memory.owner(token)
        flow = self.save("测试事件流程", webhook.graph())
        _, hook = self.enable(flow)
        events = self.server.workflow_webhooks
        packet = {"message": "模拟数据", "parameters": {"count": 1}}
        content = webhook.body(packet)
        endpoint = hook["path"].rsplit("/", 1)[1]

        def deliver():
            with self.server.engine.lock:
                return events.deliver((owner, flow["id"], flow["revision"]), endpoint, "trial", content, packet)

        tid = self.interrupt(events, deliver)
        self.server.engine.delete_task(tid, "professional")
        self.restart_console(token)
        replay = self.post(hook, "trial", content)
        self.assertEqual(replay.status_code, 202, replay.text)
        self.assertEqual(replay.json(), {"id": tid, "status": "accepted", "duplicate": True})
        self.assertEqual(self.history(flow), [])

    def test_stop_at_schedule_admission_does_not_launch_or_reenable_the_slot(self):
        _, owner, flow, timer, due = self.armed()
        engine = self.server.engine
        bind = engine.memory.bind_child

        def stop(*args, **kwargs):
            timer.set(owner, flow["id"], {"revision": flow["revision"], "enabled": False})
            bind(*args, **kwargs)

        with patch.object(engine.memory, "bind_child", side_effect=stop), patch.object(engine, "_launch") as worker:
            timer.tick(due)
        worker.assert_not_called()
        self.assertFalse(timer.status(owner, flow["id"])["enabled"])
        self.assertEqual(self.history(flow), [])
        with self.server.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM memory_tasks WHERE owner=?", (owner,)).fetchone(), (0,))

    def test_stop_at_webhook_admission_rolls_back_task_and_keeps_the_event_retryable(self):
        owner = self.server.engine.memory.owner(self.access())
        flow = self.save("可停用的事件流程", webhook.graph())
        _, hook = self.enable(flow)
        engine = self.server.engine
        bind = engine.memory.bind_child
        content = webhook.body({"message": "短消息", "parameters": {"count": 1}})

        def stop(*args, **kwargs):
            self.server.workflow_webhooks.set(owner, flow["id"], {"revision": flow["revision"], "enabled": False})
            bind(*args, **kwargs)

        with patch.object(engine.memory, "bind_child", side_effect=stop), patch.object(engine, "_launch") as worker:
            self.assertEqual(self.post(hook, "stopped", content).status_code, 409)
        worker.assert_not_called()
        self.assertEqual(self.history(flow), [])
        self.assertEqual(self.post(hook, "stopped", content).status_code, 403)
        self.enable(flow)
        accepted = self.post(hook, "stopped", content).raise_for_status().json()
        self.assertFalse(accepted["duplicate"])
        self.assertEqual(self.result(accepted["id"]), "事件 短消息 1")
        self.assertEqual(self.post(hook, "stopped", content).json(), {**accepted, "duplicate": True})

    def test_integration_failure_before_commit_rolls_back_receipt_and_task_together(self):
        token = self.access()
        flow = self.save("模拟仓库事件", github.graph())
        _, hook = self.activate(flow)
        real = workflow_webhook.record_submission

        def rollback(*args):
            real(*args)
            raise ServiceError("BUSY", "模拟提交失败", True)

        with patch.object(workflow_webhook, "record_submission", side_effect=rollback):
            self.assertEqual(self.send(hook, github.push()).status_code, 503)
        self.assertEqual(self.history(flow), [])
        self.restart_console(token)
        accepted = self.send(hook, github.push()).raise_for_status().json()
        self.assertFalse(accepted["duplicate"])
        self.assertEqual(self.terminal(accepted["id"])["status"]["state"], "completed")
        duplicate = self.send(hook, github.push(), event="delivery-2").json()
        self.assertEqual(duplicate, {**accepted, "duplicate": True})
        self.assertEqual([run["id"] for run in self.history(flow)], [accepted["id"]])

    def test_identical_event_ids_do_not_cross_owners_or_erase_prior_receipts(self):
        records = []
        content = webhook.body({"parameters": {"count": 2}})
        for name in ("甲", "乙"):
            token = self.access()
            flow = self.save("同名流程", webhook.graph(name))
            _, hook = self.enable(flow)
            result = self.post(hook, "same", content).raise_for_status().json()
            self.assertIn(name, self.result(result["id"]))
            records.append((token, flow, hook, result))
        self.assertNotEqual(records[0][-1]["id"], records[1][-1]["id"])
        for token, flow, hook, result in records:
            self.client.headers["X-Memory-Key"] = token
            self.assertEqual(self.post(hook, "same", content).json(), {**result, "duplicate": True})
            self.assertEqual([run["id"] for run in self.history(flow)], [result["id"]])
            other = next(item[1] for item in records if item[0] != token)
            self.assertEqual(self.client.get(f"{chat.BASE}/{other['id']}/runs", headers=chat.MODE).status_code, 404)

    def test_legacy_accepted_slot_with_missing_receipt_is_repaired_after_grace(self):
        token, owner, flow, timer, due = self.armed()
        timer.tick(due)
        tid = timer.status(owner, flow["id"])["last_task"]
        self.assertEqual(self.terminal(tid)["status"]["state"], "completed")
        with self.server.store.db() as con:
            con.execute("""UPDATE workflow_schedules SET next_at=?,last_at=NULL,last_task=NULL,last_status=NULL
                WHERE owner=? AND flow=?""", (due, owner, flow["id"]))
        self.restart_console(token)
        recovered = self.server.workflow_schedules
        recovered.tick(due + MAX_DELAY + 1)
        repaired = recovered.status(owner, flow["id"])
        self.assertEqual((repaired["last_task"], repaired["last_status"]), (tid, "submitted"))
        self.assertEqual([run["id"] for run in self.history(flow)], [tid])

    def test_legacy_accepted_event_with_missing_receipt_returns_duplicate(self):
        token = self.access()
        flow = self.save("旧版回执修复", webhook.graph())
        _, hook = self.enable(flow)
        content = webhook.body({"parameters": {"count": 3}})
        first = self.post(hook, "legacy", content).raise_for_status().json()
        self.terminal(first["id"])
        with self.server.store.db() as con:
            con.execute("UPDATE workflow_webhook_events SET task=NULL WHERE task=?", (first["id"],))
        self.restart_console(token)
        with patch.object(self.server.engine, "_launch") as worker:
            retried = self.post(hook, "legacy", content).raise_for_status().json()
        worker.assert_not_called()
        self.assertEqual(retried, {**first, "duplicate": True})
        self.assertEqual([run["id"] for run in self.history(flow)], [first["id"]])
