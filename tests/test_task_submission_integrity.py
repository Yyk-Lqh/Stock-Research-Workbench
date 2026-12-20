"""隔离历史坏行，丢失收据时不得重做已经执行过的请求。"""
import json
import unittest
from unittest.mock import patch

import test_mode_isolation as mode
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.orchestrator import Orchestrator, a2a_task


class AdmissionTests(unittest.TestCase):
    setUp = mode.ModeIsolationTests.setUp
    tearDown = mode.ModeIsolationTests.tearDown
    owner = mode.ModeIsolationTests.owner
    new = mode.ModeIsolationTests.new
    terminal = mode.ModeIsolationTests.terminal

    def submit(self, header, key):
        owner = self.owner()
        payload = {"prediction": MockPredictionAdapter().fetch(), "complexity": "simple",
                   "conversation_id": self.new(header)}
        if header == mode.STANDARD:
            payload["submission_id"] = key
        else:
            payload["workflow"] = {"mode": "system", "key": key}
        response = self.client.post("/api/tasks", headers=header, json=payload)
        self.assertEqual(response.status_code, 202, response.text)
        tid = response.json()["id"]
        self.terminal(tid, header)
        return tid, owner, payload

    def corrupt(self, tid, body):
        with self.server.store.db() as con:
            con.execute("INSERT INTO tasks VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body", (tid, body))

    def test_bad_rows_do_not_block_other_users_lists_or_fresh_keys(self):
        self.corrupt("broken", "{")
        self.corrupt("scalar", "42")
        self.corrupt("unrelated", json.dumps({"metadata": [], "status": "wrong"}))
        self.corrupt("misplaced", json.dumps(a2a_task("foreign", "completed", brief={"subject": "隐私"})))
        tid, _, _ = self.submit(mode.PROFESSIONAL, "fresh")
        for path in ("/api/tasks", "/api/tasks/records", "/api/workflows/runs", "/api/forecasts"):
            with self.subTest(path=path):
                res = self.client.get(path, headers=mode.PROFESSIONAL)
                self.assertEqual(res.status_code, 200, res.text)
                self.assertNotIn("隐私", res.text)
                if path != "/api/forecasts":
                    self.assertEqual([item["id"] for item in res.json()["items"]], [tid])
        self.assertEqual(self.client.get("/api/tasks/broken").status_code, 404)

    def test_restart_leaves_unreadable_history_untouched(self):
        values = {"broken": "{", "array": "[]", "scalar": "null", "empty": "{}",
                  "bad": '{"status":{},"metadata":4}', "mismatch": json.dumps(a2a_task("other", "submitted"))}
        for tid, body in values.items():
            self.corrupt(tid, body)
        Orchestrator(self.server.store)
        with self.server.store.db() as con:
            self.assertEqual(dict(con.execute("SELECT id,body FROM tasks")), values)

    def test_lost_binding_is_not_local_or_replayable(self):
        tid, owner, payload = self.submit(mode.PROFESSIONAL, "private")
        with self.server.store.db() as con:
            con.execute("DELETE FROM memory_tasks WHERE task=?", (tid,))
        self.owner()
        for path in ("/api/tasks", "/api/tasks/records", "/api/workflows/runs"):
            with self.subTest(path=path):
                self.assertNotIn(tid, self.client.get(path, headers=mode.PROFESSIONAL).text)
        for suffix in ("", "/events", "/report"):
            self.assertIn(self.client.get("/api/tasks/" + tid + suffix, headers=mode.PROFESSIONAL).status_code, (403, 404))
        with self.assertRaises(ServiceError):
            self.server.engine.submit(payload, owner)

    def test_malformed_task_does_not_open_by_id_with_or_without_a_mode_header(self):
        tid, _, _ = self.submit(mode.STANDARD, "shape")
        self.server.store.append_event(tid, {"kind": "evidence", "text": "损坏任务的事件"})
        raw = json.dumps(self.server.store.task(tid))
        for path, value in (("$.status.state", None), ("$.metadata.request", 22), ("$.metadata.mode", "bad-mode"),
                            ("$.metadata", "not-an-object")):
            with self.subTest(path=path):
                with self.server.store.db() as con:
                    con.execute("UPDATE tasks SET body=json_set(?,?,?) WHERE id=?", (raw, path, value, tid))
                for headers in (mode.STANDARD, {}):
                    for suffix in ("", "/events", "/report", "/analysis"):
                        response = self.client.get("/api/tasks/" + tid + suffix, headers=headers)
                        self.assertEqual(response.status_code, 404, (path, suffix, response.status_code))
                        self.assertNotIn("损坏任务的事件", response.text)

    def test_reassigned_binding_is_hidden_from_reports_and_tools(self):
        tid, _, _ = self.submit(mode.STANDARD, "reports")
        self.server.store.append_event(tid, {"kind": "tool", "step": "read", "tool": "demo:price",
            "status": "completed", "transport": "mcp", "timestamp": "2026-12-12T09:00:00+00:00", "duration_ms": 7})
        paths = ("/api/tasks/reports", "/api/tasks/research", "/api/tasks/records", "/api/memory/tools/history")
        for path in paths:
            self.assertIn(tid, self.client.get(path, headers=mode.STANDARD).raise_for_status().text, path)
        impostor = self.owner()
        with self.server.store.db() as con:
            con.execute("UPDATE memory_tasks SET owner=? WHERE task=?", (impostor, tid))
        for path in paths:
            self.assertNotIn(tid, self.client.get(path, headers=mode.STANDARD).raise_for_status().text, path)
        self.assertEqual(self.client.get("/api/tasks/" + tid, headers=mode.STANDARD).status_code, 403)

    def test_deleted_or_corrupt_receipt_never_relaunches(self):
        for header in (mode.STANDARD, mode.PROFESSIONAL):
            for damage in ("delete", "corrupt", "changed"):
                with self.subTest(header=header, damage=damage):
                    tid, owner, payload = self.submit(header, damage)
                    if damage == "delete":
                        self.assertEqual(self.client.delete("/api/tasks/" + tid, headers=header).status_code, 200)
                    elif damage == "corrupt":
                        self.corrupt(tid, "{")
                    else:
                        self.corrupt(tid, json.dumps(a2a_task(tid, "completed", brief={"subject": "其他任务"})))
                    engine = Orchestrator(self.server.store)
                    with patch.object(engine, "_launch") as launch:
                        with self.assertRaises(ServiceError) as exc:
                            engine.submit(payload, owner)
                        self.assertEqual(exc.exception.code, "TASK_CONFLICT" if header == mode.STANDARD else "WORKFLOW_CONFLICT")
                        launch.assert_not_called()
                    if damage == "delete":
                        # A deliberate new request with a different key is still accepted.
                        if header == mode.STANDARD:
                            payload["submission_id"] = "fresh"
                        else:
                            payload["workflow"]["key"] = "fresh"
                        latest = self.client.post("/api/tasks", json=payload, headers=header)
                        self.assertEqual(latest.status_code, 202, latest.text)
                        self.terminal(latest.json()["id"], header)

    def test_legacy_receipt_is_recovered_once_even_after_restart(self):
        tid, owner, payload = self.submit(mode.STANDARD, "legacy")
        with self.server.store.db() as con:
            con.execute("DELETE FROM state WHERE id GLOB 'task-submit:v1:*'")
        engine = Orchestrator(self.server.store)
        with self.server.store.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id GLOB 'task-submit:v1:*' AND body=?",
                                         (tid,)).fetchone(), (1,))
        with patch.object(engine, "_launch") as launch:
            self.assertEqual(engine.submit(payload, owner)["id"], tid)
            self.corrupt(tid, "{}")
            with self.assertRaises(ServiceError):
                engine.submit(payload, owner)
            launch.assert_not_called()

    def test_legacy_status_writes_use_only_the_outer_id_and_mismatches_roll_back(self):
        owner = self.owner()
        cid = self.new(mode.STANDARD)
        memory = self.server.engine.memory
        request = {"goal": "合成会话", "prediction": MockPredictionAdapter().fetch()}
        status = {"status": {"state": "completed"}}
        bad = {**status, "id": "other"}
        for action in (lambda: memory.begin(owner, cid, "unsafe", request, bad),
                       lambda: memory.bind_child(owner, cid, "unsafe", task=bad),
                       lambda: self.server.store.task("unsafe", bad)):
            with self.assertRaises(ServiceError) as exc:
                action()
            self.assertEqual(exc.exception.code, "INVALID_INPUT")
            with self.server.store.db() as con:
                self.assertIsNone(con.execute("SELECT 1 FROM tasks WHERE id='unsafe'").fetchone())
                self.assertIsNone(con.execute("SELECT 1 FROM memory_tasks WHERE task='unsafe'").fetchone())
                self.assertIsNone(con.execute("SELECT 1 FROM state WHERE id='task-owner:v1:unsafe'").fetchone())
                self.assertEqual(con.execute("SELECT count(*) FROM conversation_turns").fetchone()[0], 0)
        memory.begin(owner, cid, "turn", request, status)
        memory.bind_child(owner, cid, "child", task=status)
        self.server.store.task("local", status)
        for tid in ("turn", "child", "local"):
            self.assertEqual(self.server.store.task(tid), {"id": tid, **status})
        self.assertNotIn("id", status)

    def test_duplicate_claim_rolls_back_task_turn_and_conversation(self):
        owner = self.owner()
        cid = self.new(mode.STANDARD)
        payload = {"prediction": MockPredictionAdapter().fetch(), "complexity": "simple",
                   "conversation_id": cid, "submission_id": "atomic"}
        with self.server.store.db() as con:
            con.execute("""CREATE TRIGGER fail_index BEFORE INSERT ON state WHEN NEW.id GLOB 'task-submit:v1:*'
                        BEGIN SELECT RAISE(ABORT, 'state storage unavailable'); END""")
        with patch.object(self.server.engine, "_launch") as launch:
            result = self.client.post("/api/tasks", headers=mode.STANDARD, json=payload)
            self.assertNotEqual(result.status_code, 202)
            launch.assert_not_called()
        with self.server.store.db() as con:
            for table in ("tasks", "memory_tasks", "conversation_turns"):
                self.assertEqual(con.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.assertFalse(self.server.engine.memory.state(owner, cid).get("task"))
