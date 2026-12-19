"""个人预测回执在本地写入冲突、回环中断与工作区恢复时的一致性。"""
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

import httpx

import test_mode_isolation as modes
import test_workspace_backup as snapshots
from stock_predict_mailer.agent_service import forecast_archive
from stock_predict_mailer.agent_service.forecast_contracts import registration
from stock_predict_mailer.agent_service.input_evidence import canonical, fingerprint
from stock_predict_mailer.control.server import make_server
from stock_predict_mailer.core import Config
from stock_predict_mailer.delivery import process_lock
from stock_predict_mailer.operations import backup
from test_forecast_journey import ForecastJourney, after_two_hours


class ForecastSaveTests(ForecastJourney, unittest.TestCase):
    setUp = modes.ModeIsolationTests.setUp
    tearDown = modes.ModeIsolationTests.tearDown

    def test_concurrent_duplicate_saves_and_readers_see_a_single_receipt(self):
        self.owner()
        path = self.research("parallel")
        start = threading.Barrier(8, timeout=15)

        def save():
            start.wait()
            return self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body)

        def read():
            start.wait()
            return self.read(path)

        with after_two_hours():
            body = self.preview(path, 112)
            with ThreadPoolExecutor(max_workers=8) as pool:
                writers = [pool.submit(save) for _ in range(4)]
                readers = [pool.submit(read) for _ in range(4)]
            saved = []
            for writer in writers:
                response = writer.result()
                if response.status_code == 400:
                    self.assertEqual(response.json()["error"]["code"], "FORECAST_BUSY")
                else:
                    saved.append(response.raise_for_status().json()["evaluation"])
            self.assertTrue(saved)
            first = saved[0]
            self.assertTrue(all(receipt == first for receipt in saved))
            for reader in readers:
                detail = reader.result()
                self.assertIn((detail["state"], detail["evaluations"]), (("due", []), ("evaluated", [first])))
            self.assertEqual(self.confirm(path, body), first)
            self.assertEqual(self.read(path)["evaluations"], [first])
            self.assertEqual(len(list((self.f.root / "forecasts/evaluations").rglob("*.json"))), 1)

    def test_lock_and_failed_publish_keep_preview_retryable(self):
        self.owner()
        path = self.research("retry")
        with after_two_hours():
            body = self.preview(path, 115)
            with process_lock(Config(self.f.root)):
                blocked = self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body)
                self.assertEqual(blocked.status_code, 400)
                self.assertEqual(blocked.json()["error"]["code"], "FORECAST_BUSY")
                self.assertEqual(self.read(path)["evaluations"], [])
            with patch.object(forecast_archive, "atomic_create", side_effect=OSError("PRIVATE-DETAIL")):
                failed = self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body)
                self.assertEqual(failed.status_code, 400)
                self.assertEqual(failed.json()["error"]["code"], "FORECAST_PUBLISH")
                self.assertNotIn("PRIVATE-DETAIL", failed.text)
            self.assertEqual(self.read(path)["state"], "due")
            self.assertEqual(self.read(path)["evaluations"], [])
            self.assertEqual(self.confirm(path, body)["metrics"]["absolute_error"], 5)

    def test_replaced_archive_between_preview_and_save_refuses_old_score(self):
        self.owner()
        path = self.research("replaced")
        with after_two_hours():
            body = self.preview(path, 112)
            record = self.read(path)["record"]
            # Simulate a different, independently valid snapshot restored over this test archive.
            del record["integrity_id"]
            record["prediction"]["value"] = 124
            record["content_id"] = fingerprint({"prediction": record["prediction"], "definition": record["definition"]})
            changed = registration(forecast_archive.seal(record))
            self.assertNotEqual(changed["integrity_id"], body["forecast_record_id"])
            file = self.f.root / "forecasts/records" / (record["forecast_id"] + ".json")
            file.write_bytes(canonical(changed))
            for response in (self.client.get(path, headers=modes.STANDARD),
                             self.client.post(path + "/preview", headers=modes.STANDARD, json=body["preview"])):
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "FORECAST_CONFLICT")
            denied = self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body)
            self.assertEqual(denied.status_code, 400)
            self.assertEqual(denied.json()["error"]["code"], "FORECAST_CONFLICT")
            self.assertFalse(list((self.f.root / "forecasts/evaluations").rglob("*.json")))

    def test_deleted_task_invalidates_preview_and_cached_list(self):
        self.owner()
        path = self.research("removed")
        with after_two_hours():
            body = self.preview(path, 112)
            self.assertEqual(self.review()["total"], 1)
            self.client.delete(path.removesuffix("/forecast"), headers=modes.STANDARD).raise_for_status()
            denied = self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body)
            self.assertEqual(denied.status_code, 404)
            self.assertEqual(self.review()["total"], 0)
            self.assertFalse(list((self.f.root / "forecasts/evaluations").rglob("*.json")))

    def test_short_database_lock_does_not_bypass_owner_check_or_duplicate_save(self):
        self.owner()
        path = self.research("sqlite-lock")
        memory = self.server.engine.memory
        task_owner = memory.task_owner
        entered, authorized = threading.Event(), threading.Event()

        def lookup(tid):
            entered.set()
            result = task_owner(tid)
            authorized.set()
            return result

        with after_two_hours(), ThreadPoolExecutor(max_workers=1) as pool:
            body = self.preview(path, 112)
            with snapshots.database(self.server.store.db_path) as locker, patch.object(memory, "task_owner", lookup):
                locker.execute("BEGIN EXCLUSIVE")
                job = pool.submit(self.confirm, path, body)
                self.assertTrue(entered.wait(10))
                self.assertFalse(authorized.wait(.1))
                self.assertFalse(list((self.f.root / "forecasts/evaluations").rglob("*.json")))
            first = job.result()
            self.assertTrue(authorized.is_set())
            self.assertEqual(self.confirm(path, body), first)
            self.assertEqual(self.read(path)["evaluations"], [first])

    def test_lost_response_retry_returns_the_original_commit(self):
        self.owner()
        path = self.research("network")
        handler = self.server.RequestHandlerClass
        output = handler.output
        committed = []

        def drop_ack(server, value, *args, **kwargs):
            if server.path == path + "/evaluate" and value.get("persisted"):
                committed.append(value["evaluation"])
                server.close_connection = True
                return
            return output(server, value, *args, **kwargs)

        with after_two_hours():
            body = self.preview(path, 105)
            with patch.object(handler, "output", drop_ack), self.assertRaises(httpx.RemoteProtocolError):
                self.client.post(path + "/evaluate", headers=modes.STANDARD, json=body)
            self.assertEqual(len(committed), 1)
            self.assertEqual(self.read(path)["evaluations"], committed)
            self.assertEqual(self.confirm(path, body), committed[0])
            self.assertEqual(self.read(path)["evaluations"], committed)


class ForecastRestoreTests(ForecastJourney, unittest.TestCase):
    setUp = snapshots.BackupTests.setUp
    plan = snapshots.BackupTests.plan
    create = snapshots.BackupTests.create
    restore = snapshots.BackupTests.restore

    @contextmanager
    def console(self, root, key=None):
        self.server = make_server(root, 0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{self.server.server_port}", trust_env=False, timeout=30) as client:
                self.client = client
                client.get("/").raise_for_status()
                client.headers["X-CSRF-Token"] = client.get("/api/session").json()["csrf_token"]
                if key:
                    client.headers["X-Memory-Key"] = key
                yield
        finally:
            self.server.shutdown()
            self.server.server_close()
            thread.join(timeout=2)

    def test_pre_index_workspace_restart_backup_and_owner_replay(self):
        with self.console(self.app):
            store = self.server.store
            profile = store.put("models", {"name": "Mock", "provider": "mock"})
            store.save_settings({**store.settings(), "default_model_id": profile["id"]})
            self.owner()
            key = self.client.headers["X-Memory-Key"]
            path = self.research("recovery")
            with after_two_hours():
                body = self.preview(path, 112)
                saved = self.confirm(path, body)
                self.assertEqual(self.read(path)["evaluations"], [saved])

        # Model the prior schema on the disposable, closed fixture only.
        with snapshots.database(store.db_path) as con:
            con.execute("DROP INDEX personal_forecast_task")
            con.execute("DROP INDEX personal_forecast_event")
            con.execute("DROP INDEX IF EXISTS forecast_scope_task")
            con.execute("DROP INDEX IF EXISTS forecast_scope_event")
            con.execute("DELETE FROM state WHERE id=?", ("forecast-scope:" + saved["forecast_id"],))

        def verify(root):
            with self.console(root, key), after_two_hours():
                self.assertEqual(self.read(path)["evaluations"], [saved])
                self.assertEqual(self.confirm(path, body), saved)
                self.assertEqual(self.review("summary")["counts"], {"pending": 0, "due": 0, "evaluated": 1})
                self.assertEqual(self.review()["items"][0]["forecast_id"], saved["forecast_id"])
                self.assertEqual(self.review("stats")["groups"][0]["numeric_count"], 1)
                self.owner()
                self.assertEqual(self.client.get(path, headers=modes.STANDARD).status_code, 403)
                self.assertEqual(self.review()["total"], 0)

        verify(self.app)
        with snapshots.database(store.db_path) as con:
            indexes = {name for name, in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertTrue({"personal_forecast_task", "personal_forecast_event", "forecast_scope_task", "forecast_scope_event"} <= indexes)
        created = self.create()
        verified = backup.verify(self.archive, key_env="TEST_BACKUP_KEY")
        self.assertEqual(verified["archive_sha256"], created["archive_sha256"])
        self.assertEqual(self.restore()["services_started"], 0)
        verify(self.target / "app")
