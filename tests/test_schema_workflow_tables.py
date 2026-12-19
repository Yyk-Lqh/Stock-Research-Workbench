"""The shipped catalogue must recognize all local workflow tables without opening original data."""
import json
import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

import test_schema_planning as fixtures
from stock_predict_mailer.control.server import make_server
from stock_predict_mailer.operations import schema_planning
from stock_predict_mailer.operations.schema_models import APPLICATION_ID, DATABASE_VERSION

TABLES = {
    "workflow_definitions", "workflow_deleted", "workflow_pauses", "workflow_schedules",
    "workflow_webhooks", "workflow_webhook_events", "workflow_integrations",
}
FEATURES = {"control." + name for name in TABLES if name != "workflow_webhook_events"}


class WorkflowSchemaTests(unittest.TestCase):
    setUp = fixtures.SchemaTests.setUp
    path = fixtures.SchemaTests.path
    plan = fixtures.SchemaTests.plan
    rehearse = fixtures.SchemaTests.rehearse
    create = fixtures.SchemaTests.create
    files = fixtures.SchemaTests.files
    code = fixtures.SchemaTests.code
    assert_blocked = fixtures.SchemaTests.assert_blocked

    def fresh(self, store="control"):
        with patch.dict(os.environ, {"STOCK_PREDICT_MAILER_MASTER_KEY": "", "SPM_MASTER_KEY": ""}):
            server = make_server(self.app, 0, Fernet.generate_key() if store == "control" else None)
            server.server_close()
        self.assertTrue(self.path(store).is_file())

    def assert_current(self, store, expected):
        before = self.files()
        report = schema_planning.report(self.cfg, crawler_workspace=self.crawler, store=store)
        self.assertTrue(report["ready"], report["databases"][0]["issues"])
        self.assertEqual(report["state"], "current")
        self.assertEqual((report["changes"], report["source_writes"]), (0, 0))
        found = {item["name"]: item["state"] for item in report["databases"][0]["features"]}
        for name in FEATURES:
            self.assertEqual(found[name], "current" if name in expected else "not_initialized")
        replay = self.rehearse(store)
        self.assertEqual((replay["source_writes"], replay["services_started"]), (0, 0))
        entry, = replay["rehearsal"]
        self.assertTrue(entry["target_verified"])
        self.assertFalse(entry["committed"])
        self.assertEqual(entry["operations"], [])
        self.assertEqual(entry["schema_before"], entry["schema_after"])
        self.assertEqual(self.files(), before)

    def test_fresh_control_and_development_catalogue_cover_all_seven_tables_and_their_indexes(self):
        for store in ("control", "development"):
            with self.subTest(store=store):
                self.fresh(store)
                with fixtures.database(self.path(store)) as con:
                    rows = [(kind, name) for kind, name, table in con.execute(
                        "SELECT type,name,tbl_name FROM sqlite_master") if table in TABLES]
                self.assertEqual({name for kind, name in rows if kind == "table"}, TABLES)
                self.assertEqual(sum(kind == "index" for kind, _ in rows), 12)
                self.assert_current(store, FEATURES)

    def test_legacy_groups_are_optional_and_never_install_a_missing_trigger(self):
        self.create("control", "control.base")
        self.assert_current("control", set())
        self.create("control", "control.workflow_pauses")
        self.assert_current("control", {"control.workflow_pauses"})
        self.create("control", "control.workflow_definitions", "control.workflow_schedules")
        with fixtures.database(self.path("control")) as con:
            con.execute(f"PRAGMA application_id={APPLICATION_ID}")
            con.execute(f"PRAGMA user_version={DATABASE_VERSION}")
        self.assert_current("control", {"control.workflow_pauses", "control.workflow_definitions", "control.workflow_schedules"})

    def test_missing_due_index_blocks_instead_of_treating_a_partial_schedule_as_optional(self):
        self.fresh()
        with fixtures.database(self.path("control")) as con:
            con.execute("DROP INDEX workflow_schedules_due")
        report = self.assert_blocked("control", "INCOMPLETE_FEATURE_GROUP")
        self.assertIn("control.workflow_schedules", {item["feature"] for item in report["databases"][0]["issues"]})

    def test_integration_requires_the_webhook_deduplication_tables(self):
        self.fresh()
        with fixtures.database(self.path("control")) as con:
            con.execute("DROP TABLE workflow_webhook_events")
            con.execute("DROP TABLE workflow_webhooks")
        report = self.assert_blocked("control", "INCOMPLETE_FEATURE_GROUP")
        self.assertIn("control.workflow_integrations", {item["feature"] for item in report["databases"][0]["issues"]})

    def test_unexpected_trigger_column_and_foreign_table_remain_blocked_without_disclosure(self):
        self.fresh()
        with fixtures.database(self.path("control")) as con:
            con.execute("ALTER TABLE workflow_integrations ADD COLUMN fixture_future_field TEXT")
            con.execute("CREATE TABLE fixture_unknown_module (private_data TEXT)")
            con.execute("INSERT INTO fixture_unknown_module VALUES ('PRIVATE_CONTENT_FIXTURE')")
        result = self.assert_blocked("control", "STRUCTURAL_DRIFT")
        unknown, = [issue for issue in result["databases"][0]["issues"] if issue["code"] == "UNKNOWN_SCHEMA_OBJECTS"]
        self.assertEqual(unknown["count"], 1)
        for value in ("fixture_future_field", "fixture_unknown_module", "PRIVATE_CONTENT_FIXTURE"):
            self.assertNotIn(value, json.dumps(result))

    def test_future_database_version_is_not_misidentified_as_a_foreign_application(self):
        self.fresh()
        with fixtures.database(self.path("control")) as con:
            con.execute(f"PRAGMA application_id={APPLICATION_ID}")
            con.execute(f"PRAGMA user_version={DATABASE_VERSION + 1}")
        report = self.assert_blocked("control", "UNREGISTERED_USER_VERSION")
        self.assertEqual([issue["code"] for issue in report["databases"][0]["issues"]], ["UNREGISTERED_USER_VERSION"])
        self.code("SCHEMA_BLOCKED", self.plan, "control", rehearse=True, expected_plan=report["plan_id"])
