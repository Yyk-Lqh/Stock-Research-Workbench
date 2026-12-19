"""Restore into disposable workspaces, including triggers, ownership and historical review evidence."""
import hmac
import json
import os
import tempfile
import time
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet

import test_forecast_review as reviews
import test_workflow_github as github
import test_workflow_schedule as scheduled
import test_workflow_webhook as webhooks
import test_workspace_backup as snapshots
from stock_predict_mailer.agent_service.config import load
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control import forecast_review
from stock_predict_mailer.control.orchestrator import Orchestrator, a2a_task
from stock_predict_mailer.control.store import Store
from stock_predict_mailer.control.workflow_chat import WorkflowChat
from stock_predict_mailer.control.workflow_github import GitHubIntegration
from stock_predict_mailer.control.workflow_schedule import WorkflowSchedule
from stock_predict_mailer.control.workflow_webhook import WorkflowWebhook
from stock_predict_mailer.operations import backup, migration_preflight, schema_planning
from stock_predict_mailer.operations.schema_models import APPLICATION_ID, DATABASE_VERSION
from test_workflow_extended_nodes import chain
from test_workflow_nodes import node


def open_console(root):
    engine = Orchestrator(Store(root))
    chat = WorkflowChat(engine)
    return SimpleNamespace(engine=engine, store=engine.store, chat=chat, timer=WorkflowSchedule(chat),
                           webhook=WorkflowWebhook(chat), github=GitHubIntegration(chat))


def signed_receipt(entry):
    payload = b"LOCAL-FIXTURE"
    signature = "sha256=" + hmac.digest(entry["secret"].encode(), payload, "sha256").hex()
    return entry["path"].rsplit("/", 1)[1], signature, payload


class RestoreReliabilityTests(unittest.TestCase):
    setUp = snapshots.BackupTests.setUp
    plan = snapshots.BackupTests.plan
    create = snapshots.BackupTests.create
    restore = snapshots.BackupTests.restore
    code = snapshots.BackupTests.code
    link = reviews.ForecastReviewTests.link
    seed = reviews.ForecastReviewTests.seed

    def triggers(self):
        source = open_console(self.app)
        owner = source.engine.memory.create_owner()["owner"]

        def enable(trigger, graph):
            flow = source.chat.save(owner, {"name": "合成入口", "graph": graph()})
            entry = trigger.set(owner, flow["id"], {"enabled": True, "revision": flow["revision"]})
            self.assertTrue(entry["enabled"])
            return flow["id"], entry

        timer, due = enable(source.timer, scheduled.graph)
        hook, webhook = enable(source.webhook, webhooks.graph)
        subscription, integration = enable(source.github, github.graph)
        source.github.observe_delivery(owner, subscription, integration["revision"])
        with source.store.db() as con:
            con.execute("UPDATE workflow_schedules SET last_status='submitted',last_task='old-run'")
            con.execute("INSERT INTO workflow_webhook_events VALUES (?,?,?,?,?)",
                        (webhook["path"].rsplit("/", 1)[1], "event", "digest", webhook["revision"], "original"))
        return source, owner, timer, datetime.fromisoformat(due["next_at"]).timestamp(), hook, webhook, subscription, integration

    def test_restored_triggers_require_manual_enable_and_keep_original_receipts(self):
        source, owner, timer, due, hook, webhook, subscription, integration = self.triggers()
        plan = self.plan()
        created = self.create(plan)
        self.assertTrue(backup.verify(self.archive, key_env="TEST_BACKUP_KEY")["valid"])
        result = self.restore()
        self.assertEqual(result["archive_sha256"], created["archive_sha256"])
        self.assertEqual(result["services_started"], 0)
        self.assertEqual(self.plan()["plan_id"], plan["plan_id"])
        self.assertTrue(source.timer.status(owner, timer)["enabled"])
        with patch.object(Orchestrator, "_launch", side_effect=AssertionError("unexpected replay")):
            restored = open_console(self.target / "app")
        with self.subTest(component="timer"):
            with patch.object(restored.timer, "submit", return_value={"id": "unexpected"}) as submit:
                restored.timer.tick(due)
            submit.assert_not_called()
            status = restored.timer.status(owner, timer)
            self.assertFalse(status["enabled"])
            self.assertEqual((status["last_status"], status["last_task"]), ("submitted", "old-run"))
        for service, flow, entry in (("webhook", hook, webhook), ("github", subscription, integration)):
            with self.subTest(component=service):
                original = getattr(source, service)
                isolated = getattr(restored, service)
                signed = signed_receipt(entry)
                self.assertEqual(original.authenticate(*signed), (owner, flow, entry["revision"]))
                self.code("FORBIDDEN", isolated.authenticate, *signed)
                self.assertFalse(isolated.status(owner, flow)["enabled"])
        self.assertIsNone(restored.github.status(owner, subscription)["verified_at"])
        with restored.store.db() as con:
            self.assertEqual(con.execute("SELECT task FROM workflow_webhook_events").fetchall(), [("original",)])
        receipt = json.loads((self.target / "restore-receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["quarantined"], result["quarantined"])
        for table in ("workflow_schedules", "workflow_webhooks", "workflow_integrations"):
            self.assertEqual(receipt["quarantined"][table], 1)
        for private in (webhook["secret"], integration["secret"], owner):
            self.assertNotIn(private, json.dumps(receipt))
        # Re-enabling is a separate owner action. The old slot never advances in the source.
        revision = source.timer.status(owner, timer)["revision"]
        restored.timer.set(owner, timer, {"enabled": True, "revision": revision}, now=due)
        next_at = datetime.fromisoformat(restored.timer.status(owner, timer)["next_at"]).timestamp()
        self.assertGreater(next_at, due)
        restored.timer.tick(next_at)
        task = restored.timer.status(owner, timer)["last_task"]
        self.wait_for_end(restored, task)
        self.assertEqual(restored.store.task(task)["status"]["state"], "completed")
        self.assertEqual(source.timer.status(owner, timer)["last_task"], "old-run")

    def test_enabled_workflows_pass_read_only_upgrade_checks_before_and_after_restore(self):
        self.triggers()
        planned = schema_planning.plan(self.cfg, crawler_workspace=self.crawler)
        self.assertEqual(planned["state"], "current", planned["databases"])
        created = self.create()
        checked = migration_preflight.check(self.cfg, self.config, self.archive, planned["plan_id"],
                                            crawler_workspace=self.crawler, port=self.port, key_env="TEST_BACKUP_KEY")
        self.assertEqual(checked["state"], "no_changes", checked["blockers"])
        self.assertTrue(checked["backup_verified"])
        self.assertEqual(checked["archive_sha256"], created["archive_sha256"])
        self.assertEqual((checked["source_writes"], checked["services_started"]), (0, 0))
        restored = self.restore()
        config = load(Path(restored["config"]))
        crawler = self.target / "crawler"
        current = schema_planning.plan(config, crawler_workspace=crawler)
        self.assertEqual(current["state"], "current", current["databases"])
        checked = schema_planning.plan(config, crawler_workspace=crawler, rehearse=True, expected_plan=current["plan_id"])
        self.assertEqual({item["store"] for item in checked["rehearsal"]}, {"development", "knowledge"})
        self.assertTrue(all(item["target_verified"] for item in checked["rehearsal"]))
        self.assertEqual(checked["source_writes"], 0)

    def wait_for_end(self, app, task):
        until = time.monotonic() + 10
        while task in app.engine.active and time.monotonic() < until:
            time.sleep(.02)
        self.assertNotIn(task, app.engine.active)

    def test_restored_private_forecasts_and_task_submission_state_survive_two_restarts(self):
        source = open_console(self.app)
        self.f = SimpleNamespace(root=self.app, store=source.store)
        first, other = (source.engine.memory.create_owner() for _ in range(2))
        expected = self.seed(first["owner"], "first", value=105)
        self.seed(other["owner"], "second", subject="000001.SZ", value=99)
        self.seed(None, "unbound", subject="600000.SH")
        self.seed(first["owner"], "professional", subject="000002.SZ", mode="professional")
        graph = chain(node("start", "input", fields=[]),
                      node("review", "human", prompt="PRIVATE_APPROVAL", fields=[], wait_seconds=600),
                      node("output", "output", template="通过", format="text"))
        flow = source.chat.save(first["owner"], {"name": "等待审批", "graph": graph})
        payload = {"revision": flow["revision"], "key": uuid.uuid4().hex, "message": "", "parameters": {}}
        task = source.chat.submit(first["owner"], flow["id"], payload)["id"]
        self.wait_for_end(source, task)
        self.assertIsNotNone(source.engine.pauses.get(task))
        simple = chain(node("start", "input", fields=[]), node("end", "output", template="原任务", format="text"))
        discarded = source.chat.save(first["owner"], {"name": "已删除的任务", "graph": simple})
        old_input = {**payload, "revision": discarded["revision"], "key": uuid.uuid4().hex}
        old = source.chat.submit(first["owner"], discarded["id"], old_input)["id"]
        self.wait_for_end(source, old)
        source.engine.delete_task(old, "professional")
        query = "SELECT id,body FROM state WHERE id GLOB 'task-submit:v1:*' OR id GLOB 'task-owner:v1:*'"
        with source.store.db() as con:
            markers = dict(con.execute(query))
        self.assertEqual(markers["task-owner:v1:" + task], first["owner"])
        self.assertEqual(markers["task-submit:v1:indexed"], "1")
        submissions = [value for name, value in markers.items()
                       if name.startswith("task-submit:v1:") and name != "task-submit:v1:indexed"]
        self.assertCountEqual(submissions, [task, ""])
        self.create()
        restored = self.restore()
        self.assertNotIn("PRIVATE", json.dumps(restored))
        with snapshots.database(self.target / "app" / "control-development.sqlite3") as con:
            self.assertEqual(dict(con.execute(query)), markers)
        # Startup registers owner receipts for older bound tasks. Unbound history must remain unclaimed.
        after_start = {**markers, "task-owner:v1:first": first["owner"], "task-owner:v1:second": other["owner"],
                       "task-owner:v1:professional": first["owner"]}
        for _ in range(2):
            with patch.object(Orchestrator, "_launch", side_effect=AssertionError("auto-resume")):
                app = open_console(self.target / "app")
            self.assertEqual(app.engine.memory.owner(first["key"]), first["owner"])
            self.assertEqual(app.engine.memory.owner(other["key"]), other["owner"])
            self.assertIsNone(app.engine.pauses.get(task))
            self.assertEqual(app.store.task(task)["metadata"]["error"]["code"], "RESTORED_REVIEW_REQUIRED")
            with patch.object(app.engine, "_launch", side_effect=AssertionError("duplicate submit")):
                previous = app.chat.submit(first["owner"], flow["id"], payload)
                self.assertEqual((previous["id"], previous["status"]["state"]), (task, "failed"))
                self.code("WORKFLOW_CONFLICT", app.chat.submit, first["owner"], discarded["id"], old_input)
            with app.store.db() as con:
                self.assertEqual(dict(con.execute(query)), after_start)
            items = forecast_review.review(app.store, first["owner"], {"review": ["1"]})["items"]
            self.assertEqual([item["forecast_id"] for item in items], [expected["forecast_id"]])
            self.assertEqual(items[0]["evaluation_count"], 1)
            self.assertEqual(items[0]["forecast_record_id"], expected["integrity_id"])
            self.assertEqual(forecast_review.review(app.store, other["owner"], {"review": ["1"]})["total"], 1)
        self.assertIsNotNone(source.engine.pauses.get(task))
        self.assertEqual(source.store.task(task)["status"]["state"], "working")

    def test_an_unreadable_directory_must_not_disappear_from_the_snapshot(self):
        receipts = self.app / "forecasts" / "evaluations"
        receipts.mkdir(parents=True)
        (receipts / "one.json").write_text("{}", encoding="utf-8")
        scandir = os.scandir

        def deny(path):
            if isinstance(path, (str, os.PathLike)) and Path(path) == receipts:
                raise PermissionError("PRIVATE_SYNTHETIC_PATH")
            return scandir(path)

        with patch.object(os, "scandir", side_effect=deny):
            with self.assertRaises(ServiceError) as blocked:
                self.plan()
        self.assertEqual(blocked.exception.code, "BACKUP_SOURCE")
        self.assertNotIn("PRIVATE_SYNTHETIC_PATH", blocked.exception.message)
        self.assertFalse(self.archive.exists())

    def long_receipt(self):
        # The final path fits in 259 UTF-16 units. A private staging directory adds another 16-20.
        self.target = self.base / "nested" / "restored"
        self.target.parent.mkdir()
        folder = Path("forecasts") / "evaluations" / ("a" * 64)
        name = self.target / "app" / folder / ".json"
        padding = max(1, 250 - len(str(name).encode("utf-16-le")) // 2)
        relative = folder / ("b" * padding + ".json")
        (self.app / folder).mkdir(parents=True)
        (self.app / relative).write_bytes(b'{"synthetic":true}')
        return relative

    def test_long_receipt_survives_backup_plan_create_and_verification(self):
        self.triggers()
        self.long_receipt()
        with patch.object(tempfile, "tempdir", str(self.target.parent)):
            plan = self.plan()
            created = self.create(plan)
            verified = backup.verify(self.archive, key_env="TEST_BACKUP_KEY")
            self.assertEqual(verified["archive_sha256"], created["archive_sha256"])
            self.assertEqual(self.plan()["plan_id"], plan["plan_id"])
        self.assertEqual(list(self.target.parent.iterdir()), [])

    def test_long_receipt_survives_restore_staging_and_interruption(self):
        self.triggers()
        relative = self.long_receipt()
        self.create()
        with patch.object(backup, "quarantine", side_effect=ServiceError("INTERRUPTED", "synthetic")):
            self.code("INTERRUPTED", self.restore)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.target.parent.glob(".restore-*")))
        result = self.restore()
        self.assertEqual(result["target"], str(self.target))
        self.assertEqual((self.target / "app" / relative).read_bytes(), (self.app / relative).read_bytes())
        self.assertEqual(result["quarantined"]["workflow_schedules"], 1)
        self.code("BACKUP_EXISTS", self.restore)

    def test_overlong_final_receipt_is_published_only_when_readable_by_normal_clients(self):
        relative = self.long_receipt()
        self.create()
        with backup._staging("receipt-test-", self.base) as temporary:
            folder = Path(temporary)
            ordinary = Path(temporary.removeprefix("\\\\?\\"))
            self.target = ordinary / "restored"
            probe = folder / "original" / "app" / relative
            probe.parent.mkdir(parents=True)
            probe.write_bytes(b"sample")
            try:
                (ordinary / "original" / "app" / relative).read_bytes()
            except OSError:
                self.code("BACKUP_TARGET", self.restore)
                self.assertFalse(self.target.exists())
                self.assertFalse(list(ordinary.glob(".restore-*")))
            else:
                self.restore()
                self.assertEqual((self.target / "app" / relative).read_bytes(), (self.app / relative).read_bytes())

    def test_current_application_must_not_rewrite_future_or_partial_database_versions(self):
        store = Store(self.app)
        for app, version in ((APPLICATION_ID, DATABASE_VERSION + 1), (0, DATABASE_VERSION), (APPLICATION_ID, 0)):
            with self.subTest(app=app, version=version):
                with store.db() as con:
                    con.execute(f"PRAGMA application_id={app}")
                    con.execute(f"PRAGMA user_version={version}")
                plan = self.plan()
                self.assertFalse(plan["ready"])
                self.assertIn("BACKUP_VERSION", [b["code"] for b in plan["blockers"]])
        with store.db() as con:
            con.execute("PRAGMA application_id=0")
            con.execute("PRAGMA user_version=0")
        self.assertTrue(self.plan()["ready"])

    def test_mismatched_task_id_cannot_be_reassigned_to_another_owner_during_restore(self):
        source = open_console(self.app)
        owner = source.engine.memory.create_owner()["owner"]
        task = a2a_task("other", "working", mode="standard", brief={"subject": "PRIVATE_OTHER"})
        with source.store.db() as con:
            con.execute("INSERT INTO tasks VALUES (?,?)", ("owned", json.dumps(task)))
            con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", ("owned", owner, ""))
        plan = self.plan()
        self.assertFalse(plan["ready"])
        self.assertIn("BACKUP_SCHEMA", [item["code"] for item in plan["blockers"]])
        self.assertNotIn("PRIVATE_OTHER", json.dumps(plan))

    def test_restore_and_verify_recheck_markers_even_for_an_archive_made_before_the_guard(self):
        store = Store(self.app)
        with store.db() as con:
            con.execute(f"PRAGMA application_id={APPLICATION_ID}")
            con.execute(f"PRAGMA user_version={DATABASE_VERSION + 1}")
        # Simulate the earlier writer. The read path must independently check the packaged snapshot.
        with patch.object(backup, "validate_databases"):
            self.create()
        before = self.archive.read_bytes()
        self.code("BACKUP_VERSION", backup.verify, self.archive, key_env="TEST_BACKUP_KEY")
        self.code("BACKUP_VERSION", self.restore)
        self.assertEqual(self.archive.read_bytes(), before)
        self.assertFalse(self.target.exists())

    def test_both_vaults_are_paused_and_older_integrations_lacking_verification_still_restore(self):
        master = Fernet.generate_key()
        for store in (Store(self.app), Store(self.app, master)):
            with store.db() as con:
                con.executescript("""
                    CREATE TABLE workflow_schedules(next_at REAL);
                    CREATE TABLE workflow_webhooks(enabled INTEGER);
                    CREATE TABLE workflow_integrations(enabled INTEGER);
                    INSERT INTO workflow_schedules VALUES (123),(NULL);
                    INSERT INTO workflow_webhooks VALUES (1),(0);
                    INSERT INTO workflow_integrations VALUES (1),(0);
                """)
        with patch.dict(os.environ, {"STOCK_PREDICT_MAILER_MASTER_KEY": master.decode()}):
            self.create()
            result = self.restore()
        for table in ("workflow_schedules", "workflow_webhooks", "workflow_integrations"):
            self.assertEqual(result["quarantined"][table], 2)
        for filename in ("control-development.sqlite3", "control.sqlite3"):
            with snapshots.database(self.target / "app" / filename) as con:
                self.assertEqual(con.execute("SELECT count(next_at) FROM workflow_schedules").fetchone()[0], 0)
                for table in ("workflow_webhooks", "workflow_integrations"):
                    self.assertEqual(con.execute(f"SELECT sum(enabled) FROM {table}").fetchone()[0], 0)

    def test_quarantine_failure_does_not_publish_or_expose_raw_database_messages(self):
        source, owner, timer, *_ = self.triggers()
        with source.store.db() as con:
            con.execute("""CREATE TRIGGER interrupted BEFORE UPDATE ON workflow_webhooks
                           BEGIN SELECT RAISE(ABORT,'PRIVATE_SQL_TRIGGER'); END""")
        self.create()
        before = self.archive.read_bytes()
        with self.assertRaises(ServiceError) as failure:
            self.restore()
        self.assertEqual(failure.exception.code, "BACKUP_DATABASE")
        self.assertNotIn("PRIVATE_SQL_TRIGGER", failure.exception.message)
        self.assertEqual(self.archive.read_bytes(), before)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.base.glob(".restore-*")))
        self.assertTrue(source.timer.status(owner, timer)["enabled"])

    def test_a_silently_ignored_pause_must_not_publish_a_live_timer(self):
        source, owner, timer, *_ = self.triggers()
        with source.store.db() as con:
            con.execute("""CREATE TRIGGER unchanged BEFORE UPDATE ON workflow_schedules
                           BEGIN SELECT RAISE(IGNORE); END""")
        self.create()
        self.code("BACKUP_DATABASE", self.restore)
        self.assertFalse(self.target.exists())
        self.assertTrue(source.timer.status(owner, timer)["enabled"])

    def test_case_insensitive_sqlite_table_names_cannot_bypass_pause(self):
        source, owner, timer, *_ = self.triggers()
        with source.store.db() as con:
            con.execute("ALTER TABLE workflow_schedules RENAME TO schedules_copy")
            con.execute("ALTER TABLE schedules_copy RENAME TO Workflow_Schedules")
        self.assertTrue(source.timer.status(owner, timer)["enabled"])
        self.create()
        result = self.restore()
        restored = open_console(self.target / "app")
        self.assertFalse(restored.timer.status(owner, timer)["enabled"])
        self.assertEqual(result["quarantined"]["workflow_schedules"], 1)

    def test_disabled_subscription_must_not_keep_previous_verification_in_a_restore(self):
        source, owner, _, _, _, _, subscription, integration = self.triggers()
        status = source.github.set(owner, subscription, {"enabled": False, "revision": integration["revision"]})
        self.assertFalse(status["enabled"])
        self.assertIsNotNone(status["verified_at"])
        with source.store.db() as con:
            con.execute("""CREATE TRIGGER unchanged BEFORE UPDATE ON workflow_integrations
                           BEGIN SELECT RAISE(IGNORE); END""")
        self.create()
        self.code("BACKUP_DATABASE", self.restore)
        self.assertFalse(self.target.exists())

    def test_unchanged_pending_mail_cannot_be_published_in_a_restore(self):
        snapshots.BackupTests.populate(self)
        with snapshots.database(self.app / "agent-mail.sqlite3") as con:
            con.execute("""CREATE TRIGGER unchanged BEFORE UPDATE ON mail
                           BEGIN SELECT RAISE(IGNORE); END""")
        self.create()
        self.code("BACKUP_DATABASE", self.restore)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.mail.get(self.mid)["status"], "pending")
