"""Knowledge lifecycle checks against real local SQLite connections and encrypted originals."""
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.operations import backup_inventory
from stock_predict_mailer.private_knowledge.embedding import LOCAL_EMBEDDING
from stock_predict_mailer.private_knowledge.service import Knowledge
from stock_predict_mailer.private_knowledge.worker import run
from test_knowledge_import import ImportFixture
from test_private_knowledge import META, Fixture


def embed(cfg, texts):
    return [[0.6, 0.8] for _ in texts]


class StorageResilienceTests(TestCase):
    def setUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.kb, self.owner = self.f.kb, self.f.owner

    def test_existing_import_preview_explains_unsupported_sqlite_and_preserves_source(self):
        fixture = ImportFixture()
        self.addCleanup(fixture.close)
        fixture.write("statement.txt")
        fixture.run(available="2026-04-20")
        before = {p: p.read_bytes() for p in fixture.root.rglob("*") if p.is_file()}
        connect = backup_inventory.connect
        invoked = []

        def incompatible(path, readonly=False):
            con = connect(path, readonly)
            self.assertEqual(con.execute("PRAGMA trusted_schema").fetchone()[0], 0)
            # Simulate a SQLite build where JSON functions lack the innocuous flag.
            con.create_function("json_valid", 1, lambda value: invoked.append(True) or 1, deterministic=True)
            return con

        with patch.object(backup_inventory, "connect", side_effect=incompatible), self.assertRaises(ServiceError) as failure:
            fixture.run(available="2026-04-20", dry_run=True)
        self.assertEqual(failure.exception.code, "BACKUP_DATABASE")
        self.assertIn("SQLite", str(failure.exception))
        self.assertIn("JSON", str(failure.exception))
        self.assertNotIn("task_execution_history", str(failure.exception))
        self.assertFalse(invoked)
        self.assertEqual({p: p.read_bytes() for p in fixture.root.rglob("*") if p.is_file()}, before)

    def test_same_upload_race_publishes_once_even_with_concurrent_consumers(self):
        join = threading.Barrier(6)

        def upload(_):
            join.wait(timeout=10)
            return self.kb.upload(self.owner, "same.txt", b"BatchReceipt", META)

        with ThreadPoolExecutor(6) as pool:
            items = list(pool.map(upload, range(6)))
            self.assertEqual(len({row["id"] for row in items}), 1)
            self.assertEqual(sum(not row["duplicate"] for row in items), 1)
            claims = [pool.submit(self.kb.process_one) for _ in range(6)]
            self.assertEqual(sum(future.result() is not None for future in claims), 1)
        self.assertEqual(self.kb.catalog(self.owner)["total"], 1)
        self.assertTrue(self.kb.verify_index(self.owner)["ok"])

    def test_locked_write_stays_retryable_and_readers_do_not_request_a_write_lock(self):
        did = self.f.ready("prior.txt", b"Synthetic stable version")
        connect = sqlite3.connect

        def fast_timeout(path, *args, **kwargs):
            if str(path).endswith("knowledge.sqlite3"):
                kwargs["timeout"] = .03
            return connect(path, *args, **kwargs)

        with self.kb.db() as other, patch.object(sqlite3, "connect", side_effect=fast_timeout):
            other.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.kb.catalog(self.owner)["total"], 1)
            self.assertEqual(self.kb.profile(self.owner)["top_k"], 8)
            self.assertTrue(self.kb.document(self.owner, did)["enabled"])
            with self.assertRaises(ServiceError) as busy:
                self.kb.upload(self.owner, "prior.txt", b"Synthetic new version", META)
            self.assertTrue(busy.exception.retryable)
            self.assertEqual(busy.exception.code, "BUSY")
        self.assertEqual(self.kb.catalog(self.owner)["total"], 1)
        self.assertEqual(len(list((self.kb.root / self.owner).glob("*.bin"))), 1)
        updated = self.f.ready("prior.txt", b"Synthetic new version")
        self.assertTrue(self.kb.document(self.owner, updated)["enabled"])

    def test_worker_retries_lock_before_claim_and_stops_after_bounded_once_attempts(self):
        doc = self.kb.upload(self.owner, "pending.txt", b"Worker queue entry", META)
        process = Knowledge.process_one
        attempts = []

        def blocked(kb, *args, **kwargs):
            attempts.append(1)
            if len(attempts) <= 2:
                raise ServiceError("BUSY", "contention", True)
            return process(kb, *args, **kwargs)

        with (patch.dict("os.environ", {"STOCK_PREDICT_MAILER_MASTER_KEY": self.f.key.decode()}),
              patch("stock_predict_mailer.private_knowledge.worker.Component.wait", return_value=False)):
            with patch.object(Knowledge, "process_one", blocked):
                self.assertEqual(run(self.f.root, once=True, require_embeddings=False), 0)
            self.assertTrue(self.kb.document(self.owner, doc["id"])["enabled"])
            self.assertEqual(len(attempts), 4)  # two locks, a claim, then idle
            with (patch.object(Knowledge, "recover", side_effect=ServiceError("BUSY", "contention", True)) as startup,
                  self.assertRaises(ServiceError) as busy):
                run(self.f.root, once=True, require_embeddings=False)
            self.assertEqual((busy.exception.code, startup.call_count), ("BUSY", 3))
            self.assertEqual(self.kb.worker_status()["state"], "stopped")

    def test_worker_recovers_from_busy_failure_record_without_consuming_the_next_job(self):
        old = self.f.ready("a.txt", b"Prior version")
        failed = self.kb.upload(self.owner, "a.txt", b"Updated version", META)["id"]
        pending = self.kb.upload(self.owner, "b.txt", b"Another document", META)["id"]
        connect, checkpoint = sqlite3.connect, Knowledge._checkpoint
        held = []

        def fast_timeout(path, *args, **kwargs):
            if str(path).endswith("knowledge.sqlite3"):
                kwargs["timeout"] = .01
            return connect(path, *args, **kwargs)

        def conflict(kb, owner, did, *args):
            if did == failed:
                lock = connect(self.kb.root / "knowledge.sqlite3")
                lock.execute("BEGIN IMMEDIATE")
                held.append(lock)
                self.addCleanup(lock.close)
            return checkpoint(kb, owner, did, *args)

        def release(_component, delay):
            self.assertGreater(delay, 0)
            self.assertEqual(self.kb.document(self.owner, pending)["status"], "pending")
            held.pop().close()
            return False

        with (patch.dict("os.environ", {"STOCK_PREDICT_MAILER_MASTER_KEY": self.f.key.decode()}),
              patch.object(sqlite3, "connect", side_effect=fast_timeout),
              patch.object(Knowledge, "_checkpoint", conflict),
              patch("stock_predict_mailer.private_knowledge.worker.Component.wait", release)):
            self.assertEqual(run(self.f.root, once=True, require_embeddings=False), 2)
        self.assertFalse(held)
        self.assertTrue(self.kb.document(self.owner, pending)["enabled"])
        self.assertTrue(self.kb.document(self.owner, old)["enabled"])
        state = self.kb.document(self.owner, failed)
        self.assertEqual((state["status"], state["error"]), ("failed", "BUSY"))
        self.kb.document_action(self.owner, [failed], "retry")
        self.assertEqual(self.kb.process_one()["status"], "ready")
        self.assertTrue(self.kb.document(self.owner, failed)["enabled"])

    def test_key_rotation_timeout_and_revocation_do_not_persist_secrets_in_new_generations(self):
        self.f.ready("sample.txt", b"Quarterly margin report.")
        initial = {**LOCAL_EMBEDDING, "api_key": "synthetic-test-only", "timeout_seconds": 2}
        self.kb.config(self.owner, initial)
        with patch.object(self.kb.adapter, "embed", side_effect=embed) as calls:
            active = self.kb.rebuild(self.owner)["id"]
            public = self.kb.config(self.owner, {**LOCAL_EMBEDDING, "timeout_seconds": 7})
            self.assertTrue(public["has_secret"])
            self.assertNotIn("api_key", public)
            self.assertEqual(public["active_index"], active)
            self.kb.search(self.owner, "margin")
            self.assertEqual(calls.call_args.args[0]["timeout_seconds"], 7)
            self.assertEqual(calls.call_args.args[0]["api_key"], initial["api_key"])
            with self.kb.db() as con:
                generation = self.kb.opened(con.execute("SELECT config FROM generations WHERE id=?", (active,)).fetchone()[0])
                self.assertNotIn("api_key", generation)
            with self.assertRaises(ServiceError):
                self.kb.config(self.owner, {**initial, "clear_api_key": True})
            cleared = self.kb.config(self.owner, {**LOCAL_EMBEDDING, "clear_api_key": True})
            self.assertFalse(cleared["has_secret"])
            self.assertEqual(cleared["index_state"], "ready")
            self.kb.search(self.owner, "margin")
            self.assertFalse(calls.call_args.args[0].get("api_key"))

    def test_rebuilding_replaces_mismatched_fts_terms_without_rewriting_evidence(self):
        did = self.f.ready("f.txt", "财报销售额为23亿元。".encode())
        before = self.kb.document(self.owner, did, detail=True)
        with self.kb.db() as con:
            con.execute("UPDATE chunk_fts SET terms='unrelated'")
        with patch.object(self.kb.adapter, "embed", side_effect=AssertionError):
            check = self.kb.verify_index(self.owner)
            self.assertFalse(check["ok"])
            self.assertEqual((check["fts"], check["chunks"]), (0, 1))
        self.kb.rebuild(self.owner)
        self.assertTrue(self.kb.verify_index(self.owner)["ok"])
        self.assertEqual(self.kb.document(self.owner, did, detail=True)["chunks"], before["chunks"])
        hit = self.kb.search(self.owner, "销售额", retrieval="lexical")["results"][0]
        self.assertEqual(hit["document_id"], did)

    def test_changed_model_blocks_optional_worker_from_sending_to_previous_service(self):
        did = self.f.ready("sample.txt", b"Synthetic old")
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=embed):
            first = self.kb.rebuild(self.owner)
        self.kb.config(self.owner, {**LOCAL_EMBEDDING, "version": "different-weights"})
        item = self.kb.upload(self.owner, "sample.txt", b"Synthetic secret after model change", META)
        with patch.object(self.kb.adapter, "embed", side_effect=embed) as adapter:
            state = self.kb.verify_index(self.owner)
            result = self.kb.process_one()
            adapter.assert_not_called()
        self.assertFalse(state["ok"])
        self.assertFalse(state["compatible"])
        self.assertEqual(state["id"], first["id"])
        self.assertEqual(result["status"], "failed")
        self.assertTrue(self.kb.document(self.owner, did)["enabled"])
        self.assertEqual(result["id"], item["id"])
        with patch.object(self.kb.adapter, "embed", side_effect=embed):
            self.kb.rebuild(self.owner)
            self.kb.document_action(self.owner, [item["id"]], "retry")
            self.assertTrue(self.kb.process_one()["enabled"])
        self.assertTrue(self.kb.verify_index(self.owner)["ok"])

    def test_deletion_during_rebuild_removes_every_vector_and_cannot_publish_stale_work(self):
        removed = self.f.ready("a.txt", b"WithdrawnMaterial")
        kept = self.f.ready("b.txt", b"RetainedMaterial")
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=embed):
            prior = self.kb.rebuild(self.owner)
        with self.kb.db() as con:
            cid = con.execute("SELECT id FROM chunks WHERE doc=?", (removed,)).fetchone()[0]

        def replace(cfg, texts):
            self.kb.delete(self.owner, removed)
            return embed(cfg, texts)

        with patch.object(self.kb.adapter, "embed", side_effect=replace), self.assertRaises(ServiceError) as stale:
            self.kb.rebuild(self.owner)
        self.assertEqual(stale.exception.code, "INDEX_CHANGED")
        with self.kb.db() as con:
            self.assertFalse(con.execute("SELECT 1 FROM vectors WHERE chunk=?", (cid,)).fetchone())
            self.assertFalse(con.execute("SELECT 1 FROM chunk_fts WHERE rowid=?", (cid,)).fetchone())
        final = self.kb.verify_index(self.owner)
        self.assertTrue(final["ok"])
        self.assertEqual((final["id"], final["vectors"]), (prior["id"], 1))
        self.assertTrue(self.kb.document(self.owner, kept)["enabled"])
        self.assertFalse((self.kb.root / self.owner / (removed + ".bin")).exists())

    def test_disabling_the_last_chunk_does_not_reveal_the_old_version(self):
        did = self.f.ready("a.txt", b"OneSecretPhrase")
        old = self.kb.search(self.owner, "OneSecretPhrase", retrieval="lexical")["results"][0]
        self.kb.revise(self.owner, did, {"action": "disable", "index": 0})
        hidden = self.kb.document(self.owner, self.kb.process_one()["id"], detail=True)
        self.assertEqual(hidden["status"], "ready")
        self.assertFalse(hidden["chunks"])
        self.assertEqual(len(hidden["disabled_chunks"]), 1)
        self.assertFalse(self.kb.search(self.owner, "OneSecretPhrase", retrieval="lexical")["results"])
        self.assertIn("OneSecretPhrase", json.dumps(self.kb.citation(self.owner, old["citation_id"])))
        self.kb.revise(self.owner, hidden["id"], {"action": "enable", "index": 0})
        restored = self.kb.document(self.owner, self.kb.process_one()["id"], detail=True)
        self.assertEqual(restored["chunks"][0]["text"], "OneSecretPhrase")

    def test_revision_with_invalid_number_is_an_input_error_and_does_not_create_a_version(self):
        did = self.f.ready("note.txt", b"Unmodified")
        for value in (float("nan"), float("inf"), -1, True, []):
            with self.subTest(index=value):
                with self.assertRaises(ServiceError) as err:
                    self.kb.revise(self.owner, did, {"action": "disable", "index": value})
                self.assertEqual(err.exception.code, "INVALID_INPUT")
        self.assertEqual(self.kb.catalog(self.owner)["total"], 1)

    def test_archiving_between_namespace_lookup_and_read_blocks_all_document_views(self):
        library = self.kb.create_library(self.owner, {"name": "Snapshot"})["id"]
        scope = self.kb.library_owner(self.owner, library)
        did = self.kb.upload(scope, "test.txt", b"PrivateSample", META)["id"]
        self.kb.process_one()
        self.kb.recall(scope, query="PrivateSample", retrieval="lexical")
        self.kb.library_action(self.owner, library, "archive")
        # Simulate a successful namespace check immediately before archival.
        reads = [
            ("document", did, True), ("original", did), ("citation", did + ":0"),
            ("versions", "test.txt"), ("catalog",), ("recall_history", 1), ("queue",),
            ("model_attachment", did, 1024), ("review", did), ("stage_company_labels", did, ["Late"]),
            ("import_rules",), ("config",), ("profile",), ("private_config",), ("verify_index",), ("indexes",),
        ]
        with patch.object(self.kb, "check_owner", return_value=False), patch.object(self.kb, "ensure"):
            for method, *args in reads:
                with self.subTest(operation=method):
                    with self.assertRaises(ServiceError) as err:
                        getattr(self.kb, method)(scope, *args)
                    self.assertEqual(err.exception.code, "NOT_FOUND")
        self.kb.library_action(self.owner, library, "restore")
        self.assertEqual(len(self.kb.versions(scope, "test.txt")), 1)
        self.assertEqual(self.kb.citation(scope, did + ":0")["chunk"]["text"], "PrivateSample")

    def test_archived_and_deleted_namespaces_cannot_be_reopened_by_late_requests(self):
        library = self.kb.create_library(self.owner, {"name": "Race"})["id"]
        scope = self.kb.library_owner(self.owner, library)
        for op in ("archive", "delete"):
            self.kb.library_action(self.owner, library, op)
            with patch.object(Knowledge, "check_owner", return_value=False):
                with self.assertRaises(ServiceError):
                    self.kb.config(scope, LOCAL_EMBEDDING)
                with self.assertRaises(ServiceError):
                    self.kb.upload(scope, "late.txt", b"TooLate", META)
        with self.kb.db() as con:
            self.assertFalse(con.execute("SELECT 1 FROM owners WHERE owner=?", (scope,)).fetchone())
