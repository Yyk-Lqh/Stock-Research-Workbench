"""旧任务回执丢失时保留查重，首次提交无需扫描全部报告。"""
import json
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import test_mode_isolation as modes
import test_task_submission_integrity as admission
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.task_submission import replay


class SubmissionLookupTests(unittest.TestCase):
    setUp = admission.AdmissionTests.setUp
    tearDown = admission.AdmissionTests.tearDown
    owner = admission.AdmissionTests.owner
    new = admission.AdmissionTests.new
    terminal = admission.AdmissionTests.terminal
    submit = admission.AdmissionTests.submit

    def test_fresh_identifier_uses_an_index_for_each_mode(self):
        store = self.server.store
        for mode in ("standard", "professional"):
            with self.subTest(mode=mode), store.db() as con:
                queries = []
                with patch.object(store, "db", return_value=nullcontext(con)):
                    con.set_trace_callback(queries.append)
                    try:
                        self.assertIsNone(replay(store, mode, None, None, "a" * 64, "unseen"))
                    finally:
                        con.set_trace_callback(None)
                sql, = [query for query in queries if "FROM tasks" in query]
                plan = [row[-1] for row in con.execute("EXPLAIN QUERY PLAN " + sql)]
                self.assertTrue(any("SEARCH tasks" in step and "INDEX" in step for step in plan), plan)
                self.assertFalse(any("SCAN tasks" in step for step in plan), plan)

    def test_missing_marker_after_upgrade_must_detect_ambiguous_or_unique_legacy_receipts(self):
        for header in (modes.STANDARD, modes.PROFESSIONAL):
            with self.subTest(header=header):
                tid, owner, payload = self.submit(header, "legacy-lookup")
                store, engine = self.server.store, self.server.engine
                other = "duplicate-" + tid
                original = store.task(tid)
                with store.db() as con:
                    self.assertEqual(con.execute("DELETE FROM state WHERE id GLOB 'task-submit:v1:*' AND body=?", (tid,)).rowcount, 1)
                    con.execute("INSERT INTO tasks VALUES (?,?)", (other, json.dumps({**original, "id": other, "contextId": other})))
                    con.execute("INSERT OR IGNORE INTO tasks VALUES ('damaged','{broken')")
                with patch.object(engine, "_launch") as launch:
                    with self.assertRaises(ServiceError) as error:
                        engine.submit(payload, owner)
                    self.assertEqual(error.exception.code, "TASK_CONFLICT" if header == modes.STANDARD else "WORKFLOW_CONFLICT")
                    with store.db() as con:
                        con.execute("DELETE FROM tasks WHERE id=?", (other,))
                    self.assertEqual(engine.submit(payload, owner)["id"], tid)
                    with store.db() as con:
                        self.assertEqual(con.execute("SELECT count(*) FROM state WHERE id GLOB 'task-submit:v1:*' AND body=?",
                                                     (tid,)).fetchone(), (1,))
                    launch.assert_not_called()
