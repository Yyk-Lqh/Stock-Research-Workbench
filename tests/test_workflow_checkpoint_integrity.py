"""Recovery boundaries for persisted professional workflow approvals."""
import time
import unittest
import uuid
from dataclasses import replace
from unittest.mock import patch

import test_prediction_review as review
import test_workflow_extended_nodes as extended
from stock_predict_mailer.agent_service.contracts import ServiceError
from test_workflow_chat import MODE
from test_workflow_extended_nodes import chain, field, node


class CheckpointIntegrityTests(unittest.TestCase):
    setUp = extended.ExtendedWorkflowTests.setUp
    tearDown = extended.ExtendedWorkflowTests.tearDown
    access = extended.ExtendedWorkflowTests.access
    save = extended.ExtendedWorkflowTests.save
    submit = extended.ExtendedWorkflowTests.submit
    terminal = extended.ExtendedWorkflowTests.terminal
    waiting = extended.ExtendedWorkflowTests.waiting
    restart_console = extended.ExtendedWorkflowTests.restart_console
    result = extended.ExtendedWorkflowTests.result
    events = extended.ExtendedWorkflowTests.events

    def start(self, count=1):
        self.key = self.access()
        graph = chain(node("start", "input", fields=[]),
                      node("review", "human", prompt="复核", wait_seconds=300, fields=[field("choice", "text")]),
                      node("output", "output", source="review.choice", format="text"))
        flow = self.save("暂停恢复核对", graph)
        tasks = [self.submit(flow, {"revision": flow["revision"], "key": uuid.uuid4().hex,
                                    "message": f"第 {i} 份", "parameters": {}}) for i in range(count)]
        for tid in tasks:
            self.waiting(tid)
        return [self.server.engine.pauses.get(tid) for tid in tasks]

    def answer(self, pending, value):
        return self.client.post(f"/api/tasks/{pending.task}/continue", headers=MODE, json={
            "node": pending.node, "request_id": pending.request_id, "values": {"choice": value}})

    def assert_rejected(self, pending):
        task = self.server.store.task(pending.task)
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_CHECKPOINT_INVALID")
        self.assertFalse(task["artifacts"])
        self.assertIsNone(self.server.engine.pauses.get(pending.task))
        events = self.server.store.events(pending.task)
        self.assertFalse(any(event.get("step") == "output" for event in events))
        self.assertEqual(events[-1]["code"], "WORKFLOW_CHECKPOINT_INVALID")

    def test_response_is_bound_to_one_request_and_legacy_values_cannot_replace_a_new_response(self):
        first, other, legacy = self.start(3)
        engine = self.server.engine
        with patch.object(engine, "_launch", side_effect=RuntimeError("simulate interrupted handoff")):
            for item, value in ((first, "同意"), (other, "拒绝"), (legacy, "待核实")):
                self.assertEqual(self.answer(item, value).status_code, 202)
            accepted = engine.pauses.get(first.task)
            self.assertNotIn("同意".encode(), accepted.response)
            with self.server.store.db() as con:
                con.execute("UPDATE workflow_pauses SET response=? WHERE task=?", (accepted.response, other.task))
                con.execute("UPDATE workflow_pauses SET response=? WHERE task=?",
                            (engine.pauses._seal({"choice": "同意"}), legacy.task))
            self.restart_console(self.key)
        self.assertEqual(self.result(self.terminal(first.task)), "同意")
        for item in (other, legacy):
            with self.subTest(task=item.task):
                self.assert_rejected(item)

    def test_approval_stays_bound_to_frozen_snapshot_request_and_deadline(self):
        graph, request, deadline, index = self.start(4)
        task = self.server.store.task(graph.task)
        task["metadata"]["workflow"]["flow"]["revision"] = "other-revision"
        self.server.store.task(graph.task, task)
        pauses = self.server.engine.pauses
        checkpoint = pauses._open(index.checkpoint)
        checkpoint["runner"]["index"] = -1
        with self.server.store.db() as con:
            con.execute("UPDATE workflow_pauses SET request_id='new-request' WHERE task=?", (request.task,))
            con.execute("UPDATE workflow_pauses SET expires=expires+100 WHERE task=?", (deadline.task,))
            con.execute("UPDATE workflow_pauses SET checkpoint=? WHERE task=?", (pauses._seal(checkpoint), index.task))
        for item in (graph, request, deadline, index):
            with self.subTest(task=item.task):
                result = self.answer(pauses.get(item.task), "确认")
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.json()["error"]["code"], "WORKFLOW_CHECKPOINT_INVALID")
                self.assert_rejected(item)

    def test_owner_and_mode_checked_again_before_recovering_accepted_values(self):
        owner, mode = self.start(2)
        with patch.object(self.server.engine, "_launch", side_effect=RuntimeError("executor full")):
            for item in (owner, mode):
                self.assertEqual(self.answer(item, "已确认").status_code, 202)
            with self.server.store.db() as con:
                con.execute("UPDATE memory_tasks SET owner='other' WHERE task=?", (owner.task,))
                con.execute("UPDATE tasks SET body=json_set(body,'$.metadata.mode','standard') WHERE id=?", (mode.task,))
            self.restart_console(self.key)
        for item in (owner, mode):
            with self.subTest(task=item.task):
                self.assert_rejected(item)

    def test_stale_waiter_cannot_accept_time_out_claim_or_finish_a_changed_pause(self):
        waiting, = self.start()
        pauses = self.server.engine.pauses
        stale = replace(waiting, expires=waiting.expires + 10)
        with self.assertRaises(ServiceError) as error:
            pauses.accept(stale, {"choice": "过时的回复"}, time.time())
        self.assertEqual(error.exception.code, "WORKFLOW_CONFLICT")
        self.assertIsNone(pauses.timeout(stale, stale.expires))
        with self.server.engine.lock:
            accepted = pauses.accept(waiting, {"choice": "确认"}, time.time())
            self.assertFalse(pauses.claim(replace(accepted, response=b"old reply")))
            self.assertFalse(pauses.claim(replace(accepted, checkpoint=b"old checkpoint")))
            pauses.finish(stale, self.server.store.task(waiting.task), "canceled")
            self.assertEqual(pauses.get(waiting.task), accepted)
            self.server.engine.cancel(waiting.task)
            self.assertFalse(pauses.claim(accepted))
        self.restart_console(self.key)
        self.assertEqual(self.terminal(waiting.task)["status"]["state"], "canceled")

    def test_already_terminal_run_is_never_overwritten_or_reclaimed(self):
        waiting, = self.start()
        pauses = self.server.engine.pauses
        with self.server.engine.lock:
            accepted = pauses.accept(waiting, {"choice": "确认"}, time.time())
            old_task = self.server.store.task(waiting.task)
            terminal = {**old_task, "status": {"state": "canceled"}}
            self.server.store.task(waiting.task, terminal)
            self.assertFalse(pauses.claim(accepted))
            pauses.finish(accepted, old_task, "failed", ServiceError("TEST", "stale error"))
            self.assertEqual(self.server.store.task(waiting.task), terminal)
        self.restart_console(self.key)
        self.assertIsNone(self.server.engine.pauses.get(waiting.task))

    def test_version_one_pending_and_accepted_records_recover_after_upgrade(self):
        waiting, ready = self.start(2)
        pauses = self.server.engine.pauses
        with self.server.engine.lock, self.server.store.db() as con:
            for item in (waiting, ready):
                old_state = pauses._open(item.checkpoint)
                old_state["version"] = 1
                old_state.pop("binding", None)
                response = pauses._seal({"choice": "之前的确认"}) if item == ready else None
                con.execute("UPDATE workflow_pauses SET checkpoint=?,response=? WHERE task=?",
                            (pauses._seal(old_state), response, item.task))
        self.restart_console(self.key)
        self.assertEqual(self.result(self.terminal(ready.task)), "之前的确认")
        self.assertEqual(self.answer(waiting, "重启后确认").status_code, 202)
        self.assertEqual(self.result(self.terminal(waiting.task)), "重启后确认")

    def test_legacy_reply_cannot_substitute_an_unrelated_form(self):
        waiting, = self.start()
        pauses = self.server.engine.pauses
        with self.server.engine.lock, self.server.store.db() as con:
            state = pauses._open(waiting.checkpoint)
            state["version"] = 1
            state.pop("binding")
            con.execute("UPDATE workflow_pauses SET checkpoint=?,response=? WHERE task=?",
                        (pauses._seal(state), pauses._seal({"choice": "保留", "reviewer": "另一个表单"}), waiting.task))
        self.restart_console(self.key)
        self.assert_rejected(waiting)


class PredictionReviewBindingTests(unittest.TestCase):
    setUp = review.PredictionReviewTests.setUp
    tearDown = review.PredictionReviewTests.tearDown
    access = review.PredictionReviewTests.access
    policy = review.PredictionReviewTests.policy
    save = review.PredictionReviewTests.save
    submit = review.PredictionReviewTests.submit
    start = review.PredictionReviewTests.start
    payload = review.PredictionReviewTests.payload
    await_review = review.PredictionReviewTests.await_review
    outbox = review.PredictionReviewTests.outbox
    terminal = review.PredictionReviewTests.terminal
    review = review.PredictionReviewTests.review
    restart_console = extended.ExtendedWorkflowTests.restart_console

    def test_unbound_legacy_send_cannot_dispatch_a_different_pending_report(self):
        self.start()
        pauses = self.server.engine.pauses
        with self.server.engine.lock, self.server.store.db() as con:
            state = pauses._open(self.pending.checkpoint)
            state["version"] = 1
            state.pop("binding")
            con.execute("UPDATE workflow_pauses SET checkpoint=?,response=? WHERE task=?",
                        (pauses._seal(state), pauses._seal({"@action": "send"}), self.tid))
        self.restart_console(self.key)
        task = self.terminal(self.tid)
        self.assertEqual(self.outbox(), [])
        self.assertEqual(task["status"]["state"], "failed")
        self.assertEqual(task["metadata"]["error"]["code"], "WORKFLOW_CHECKPOINT_INVALID")

    def test_another_owners_checkpoint_cannot_be_previewed_as_an_owned_review(self):
        self.start()
        first = self.pending
        self.assertEqual(self.review().status_code, 200)
        self.access()
        self.flow = self.save("其他人的复核", review.reviewed_graph(),
                              inputs={"prediction": True, "notify": False, "recipients": False, "context": False, "chart_data": False})
        self.start()
        self.assertNotEqual(self.tid, first.task)
        with self.server.store.db() as con:
            con.execute("UPDATE workflow_pauses SET checkpoint=? WHERE task=?", (first.checkpoint, self.tid))
        response = self.review()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "WORKFLOW_CHECKPOINT_INVALID")
        self.assertNotIn(review.ADDRESS, response.text)
        self.assertNotIn("report", response.json())
        self.assertEqual(self.outbox(), [])
