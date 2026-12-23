"""Exercise publishing, revocation and library operations against disposable, encrypted SQLite stores."""
import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

import httpx

from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.server import make_server
from stock_predict_mailer.private_knowledge.embedding import LOCAL_EMBEDDING
from stock_predict_mailer.private_knowledge.service import Knowledge
from stock_predict_mailer.private_knowledge.worker import run
from test_private_knowledge import META, Fixture


def vectors(_config, texts):
    return [[1., 0.] for _ in texts]


class LifecycleTests(TestCase):
    def setUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.kb, self.owner = self.f.kb, self.f.owner

    def search(self, query="Synthetic", **filters):
        return self.kb.search(self.owner, query, preset="general", retrieval="lexical", **filters)["results"]

    def test_archive_revokes_access_keeps_scope_and_empty_delete_is_fenced(self):
        library = self.kb.create_library(self.owner, {"name": "Synthetic"})["id"]
        namespace = self.kb.library_owner(self.owner, library)
        raw = b"Local research"
        item = self.kb.upload(namespace, "note.txt", raw, META)
        with self.assertRaises(ServiceError):
            self.kb.library_action(self.owner, library, "archive")
        self.kb.process_one()
        card = next(item for item in self.kb.libraries(self.owner) if item["id"] == library)
        self.assertEqual((card["total"], card["active_count"], card["chunks"]), (1, 1, 1))
        for owner, key in ((self.f.other, library), (self.owner, "default")):
            with self.assertRaises(ServiceError):
                self.kb.library_action(owner, key, "archive")
        self.kb.library_action(self.owner, library, "archive")
        self.assertEqual([x["id"] for x in self.kb.libraries(self.owner)], ["default"])
        self.assertTrue(self.kb.libraries(self.owner, include_archived=True)[1]["archived"])
        for operation, args in ((self.kb.library_owner, (self.owner, library)), (self.kb.search, (namespace, "Local")),
                                (self.kb.library_action, (self.owner, library, "delete"))):
            with self.assertRaises(ServiceError):
                operation(*args)
        self.kb.library_action(self.owner, library, "restore")
        self.assertEqual(self.kb.original(namespace, item["id"])[1], raw)
        self.kb.delete(namespace, item["id"])
        self.kb.library_action(self.owner, library, "delete")
        with self.assertRaises(ServiceError):
            self.kb.library_owner(self.owner, library)

    def test_rules_are_per_library_and_round_trip_without_changing_existing_documents(self):
        original = self.f.ready("source.txt", b"Synthetic")
        rules = self.kb.import_rules(self.owner, {"chunk_size": 600, "segmentation": {"mode": "financial", "overlap": 32}})
        self.assertEqual(Knowledge(self.f.store).import_rules(self.owner), rules)
        self.assertEqual(self.kb.import_rules(self.f.other)["chunk_size"], 1600)
        self.assertNotIn("segmentation", self.kb.document(self.owner, original)["metadata"])
        with self.assertRaises(ServiceError):
            self.kb.import_rules(self.owner, {"chunk_size": 400, "segmentation": {"overlap": 401}})
        self.assertEqual(self.kb.import_rules(self.owner), rules)

    def test_disabled_version_blocks_every_cutoff_and_does_not_fall_back(self):
        self.f.ready("note.txt", b"Synthetic old", {**META, "available_date": "2026-10-02"})
        did = self.f.ready("note.txt", b"Synthetic current", {**META, "available_date": "2026-10-03"})
        hit = self.search()[0]
        self.kb.document_action(self.owner, [did], "disable")
        self.assertFalse(self.search())
        self.assertFalse(self.search(as_of="2026-10-02"))
        with self.assertRaises(ServiceError):
            self.kb.check_hit(self.owner, hit, as_of="2026-11-04")
        with self.assertRaises(ServiceError):
            self.kb.upload(self.owner, "note.txt", b"Synthetic cannot resume", META)
        self.assertEqual(self.kb.citation(self.owner, hit["citation_id"])["chunk"]["text"], "Synthetic current")
        self.assertEqual(self.kb.catalog(self.owner, status="disabled")["total"], 1)
        self.kb.document_action(self.owner, [did], "enable")
        self.assertEqual(self.search()[0]["document_id"], did)
        self.assertEqual(self.search(as_of="2026-10-02")[0]["text"], "Synthetic old")

    def test_batch_atomicity_and_cancelled_jobs_are_durable_and_resumable(self):
        a = self.f.ready("a.txt", b"Synthetic")
        b = self.kb.upload(self.owner, "b.txt", b"Waiting", META)["id"]
        other = self.kb.upload(self.f.other, "other.txt", b"other", META)["id"]
        for ids in ([a, b], [a, other], [], [a, a], [a] * 51):
            with self.subTest(ids=len(ids)), self.assertRaises(ServiceError):
                self.kb.document_action(self.owner, ids, "disable")
            self.assertEqual(self.search()[0]["document_id"], a)
        self.kb.document_action(self.owner, [b], "cancel")
        self.assertIsNone(self.kb.process_one(target=(self.owner, b)))
        self.assertEqual(Knowledge(self.f.store).queue(self.owner)["counts"]["cancelled"], 1)
        self.kb.retry(self.owner, b)
        self.assertTrue(self.kb.process_one(target=(self.owner, b))["active"])

    def test_cancel_while_embedding_fences_the_old_claim(self):
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=vectors):
            self.kb.rebuild(self.owner)
            old = self.f.ready("same.txt", b"Synthetic unchanged")
        new = self.kb.upload(self.owner, "same.txt", b"\n".join(f"row {i}".encode() for i in range(20)), META)["id"]
        calls = []

        def cancel(config, texts):
            calls.append(len(texts))
            self.kb.document_action(self.owner, [new], "cancel")
            return vectors(config, texts)

        with patch.object(self.kb.adapter, "embed", side_effect=cancel):
            result = self.kb.process_one()
        self.assertEqual((result["status"], calls), ("cancelled", [16]))
        self.assertEqual(self.search()[0]["document_id"], old)
        self.assertFalse(self.kb.document(self.owner, new, True)["vector_index"]["indexed"])

    def test_label_confirmation_does_not_backdate_new_company_attribution(self):
        original = self.f.ready("report.txt", b"Synthetic correction test")
        before = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        labels = ["合成甲股份有限公司"]
        current = self.kb.stage_company_labels(self.owner, original, labels)["id"]
        self.assertTrue(self.kb.process_one()["active"])
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                if legacy:  # Versions produced before label timestamps were recorded.
                    with self.kb.db() as con:
                        con.execute("UPDATE documents SET metadata=json_remove(metadata,'$.revised_at') WHERE id=?", (current,))
                self.assertEqual(self.search()[0]["document_id"], current)
                older = self.search(cutoff_at=before)[0]
                self.assertEqual((older["document_id"], older["metadata"]["companies"]), (original, []))
                self.assertFalse(self.search(cutoff_at=before, metadata_filters={"company": labels[0]}))
                with self.assertRaises(ServiceError):
                    self.kb.citation(self.owner, current + ":0", cutoff_at=before)
                self.assertEqual(self.kb.citation(self.owner, original + ":0")["chunk"]["text"], older["text"])
                repeated = self.kb.upload(self.owner, "report.txt", b"Synthetic correction test", {**META, "companies": labels})
                self.assertEqual((repeated["duplicate"], repeated["id"]), (True, current))
        derived = self.kb.revise(self.owner, current, {"action": "reparse", "chunk_size": 720, "segmentation": None})
        self.assertTrue(self.kb.process_one()["active"])
        self.assertEqual(self.search()[0]["document_id"], derived["id"])
        self.assertEqual(self.search(cutoff_at=before)[0]["document_id"], original)

    def test_published_revision_cannot_rewrite_an_old_citation_or_backdate_new_text(self):
        raw = b"Synthetic old excerpt\nOther original text"
        did = self.f.ready("memo.txt", raw)
        now = datetime.now(timezone.utc)
        request = {"action": "edit", "index": 0, "text": "Synthetic human correction"}
        new = self.kb.revise(self.owner, did, request)
        self.assertEqual(self.kb.revise(self.owner, did, request)["id"], new["id"])
        self.assertEqual(self.search()[0]["document_id"], did)
        self.assertTrue(self.kb.process_one()["active"])
        self.assertEqual(self.kb.revise(self.owner, did, request)["id"], new["id"])
        self.assertEqual(self.search()[0]["text"], request["text"])
        self.assertEqual(self.search(cutoff_at=(now - timedelta(seconds=1)).isoformat())[0]["document_id"], did)
        self.assertEqual(self.kb.citation(self.owner, did + ":0")["chunk"]["text"], "Synthetic old excerpt")
        self.assertEqual(self.kb.original(self.owner, new["id"])[1], raw)
        self.assertTrue(self.kb.document(self.owner, new["id"], True)["chunks"][0]["manual"])
        with self.assertRaises(ServiceError):
            self.kb.revise(self.owner, did, {**request, "text": "different stale edit"})
        with self.assertRaises(ServiceError):
            self.kb.revise(self.f.other, new["id"], request)

    def test_split_merge_disable_and_reenable_never_reintroduce_hidden_parent(self):
        did = self.f.ready("memo.txt", b"Synthetic visible HiddenToken")
        for change, expected in [
            ({"action": "split", "index": 0, "offset": 17}, ["Synthetic visible", "HiddenToken"]),
            ({"action": "disable", "index": 1}, ["Synthetic visible"]),
            ({"action": "enable", "index": 1}, ["Synthetic visible", "HiddenToken"]),
            ({"action": "merge", "index": 0}, ["Synthetic visible\nHiddenToken"]),
            ({"action": "disable", "index": 0}, []),
            ({"action": "enable", "index": 0}, ["Synthetic visible\nHiddenToken"]),
        ]:
            with self.subTest(action=change):
                pending = self.kb.revise(self.owner, did, change)
                did = pending["id"]
                self.assertTrue(self.kb.process_one()["active"])
                detail = self.kb.document(self.owner, did, True)
                self.assertEqual([x["text"] for x in detail["chunks"]], expected)
                self.assertEqual(bool(self.search("HiddenToken")), change["action"] != "disable")
                self.assertEqual(len(detail["disabled_chunks"]), int(change["action"] == "disable"))
        self.kb.revise(self.owner, did, {"action": "reparse", "chunk_size": 400, "segmentation": {"mode": "heading"}})
        self.assertTrue(self.kb.process_one()["active"])
        self.assertEqual(self.search()[0]["text"], "Synthetic visible HiddenToken")

    def test_structured_rows_and_different_sections_cannot_be_joined_by_edit(self):
        did = self.f.ready("rows.csv", b"date,metric\n2026-01-01,Gross\n2026-01-02,Detail")
        for op in ({"action": "merge", "index": 0}, {"action": "edit", "index": 0, "text": "new"},
                   {"action": "split", "index": 0, "offset": 1}, {"action": "enable", "index": 0}):
            with self.assertRaises(ServiceError):
                self.kb.revise(self.owner, did, op)
        self.assertEqual(len(self.kb.versions(self.owner, "rows.csv")), 1)
        did = self.f.ready("different.md", b"# CompanyOne\nGross\n# CompanyTwo\nNet")
        with self.assertRaises(ServiceError):
            self.kb.revise(self.owner, did, {"action": "merge", "index": 1})

    def test_newer_publication_fences_revision_retry_and_old_draft(self):
        did = self.f.ready("note.txt", b"Synthetic original")
        job = self.kb.revise(self.owner, did, {"action": "edit", "text": "Replacement", "index": 0})
        newer = self.kb.upload(self.owner, "note.txt", b"Synthetic latest", META)
        self.kb.process_one(target=(self.owner, newer["id"]))
        self.assertEqual(self.kb.process_one(target=(self.owner, job["id"]))["error"], "REVISION_CHANGED")
        with self.assertRaises(ServiceError):
            self.kb.retry(self.owner, job["id"])
        self.assertEqual(self.search()[0]["document_id"], newer["id"])

    def test_corrupted_original_cannot_be_indexed_or_cloned(self):
        did = self.kb.upload(self.owner, "file.txt", b"Synthetic", META)["id"]
        file = self.kb.root / self.owner / f"{did}.bin"
        file.write_bytes(self.f.store.cipher.encrypt(b"Altered"))
        self.assertEqual(self.kb.process_one()["error"], "ORIGINAL_INVALID")
        with self.assertRaises(ServiceError):
            self.kb.original(self.owner, did)

    def test_retirement_revokes_all_citation_reads_without_erasing_original(self):
        old = self.f.ready("source.txt", b"Synthetic old")
        new = self.f.ready("source.txt", b"Synthetic new")
        self.assertEqual(self.kb.citation(self.owner, old+":0")["document"]["id"], old)
        self.kb.retire(self.owner, new)
        for did in (old, new):
            with self.assertRaises(ServiceError) as error:
                self.kb.citation(self.owner, did+":0")
            self.assertEqual(error.exception.code, "NOT_FOUND")
        self.assertEqual(self.kb.original(self.owner, old)[1], b"Synthetic old")

    def test_rebuild_is_batched_and_cancelled_work_never_becomes_visible(self):
        self.f.ready("many.txt", "\n".join(f"Synthetic row {i}" for i in range(35)).encode())
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=vectors):
            active = self.kb.rebuild(self.owner)["id"]
        calls = []

        def interrupt(cfg, texts):
            calls.append(len(texts))
            job = self.kb.indexes(self.owner)[0]
            self.assertEqual((job["status"], job["total"], job["completed"]), ("building", 35, sum(calls[:-1])))
            self.assertEqual(self.kb.config(self.owner)["active_index"], active)
            with self.assertRaises(ServiceError):
                self.kb.cancel_index(self.f.other, job["id"])
            if len(calls) == 2:
                self.kb.cancel_index(self.owner, job["id"])
            return vectors(cfg, texts)

        with patch.object(self.kb.adapter, "embed", side_effect=interrupt), self.assertRaises(ServiceError) as failure:
            self.kb.rebuild(self.owner)
        self.assertEqual(failure.exception.code, "CANCELLED")
        self.assertEqual(calls, [16, 16])
        job = self.kb.indexes(self.owner)[0]
        self.assertEqual(job["status"], "cancelled")
        self.assertEqual(self.kb.config(self.owner)["active_index"], active)
        with self.kb.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM vectors WHERE generation=?", (job["id"],)).fetchone()[0], 0)
        self.assertTrue(self.kb.verify_index(self.owner)["ok"])

    def test_cannot_overwrite_live_build_and_recovers_expired_shadow_only(self):
        self.f.ready("ready.txt", b"Visible")
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        start, release = threading.Event(), threading.Event()

        def wait_batch(cfg, texts):
            start.set()
            self.assertTrue(release.wait(5))
            return vectors(cfg, texts)

        with patch.object(self.kb.adapter, "embed", side_effect=wait_batch), ThreadPoolExecutor(max_workers=1) as pool:
            build = pool.submit(self.kb.rebuild, self.owner)
            try:
                self.assertTrue(start.wait(3))
                self.kb.recover()
                with self.assertRaises(ServiceError) as error:
                    self.kb.rebuild(self.owner)
                self.assertEqual(error.exception.code, "INDEX_BUSY")
            finally:
                release.set()
            active = build.result()["id"]
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        with self.kb.db() as con:
            con.execute("INSERT INTO generations SELECT 'lost',owner,config,NULL,'building',NULL FROM generations WHERE id=?", (active,))
            con.execute("INSERT INTO generation_jobs VALUES ('lost',?,?,1,3)", (old, old))
            con.execute("INSERT INTO vectors SELECT 'lost',chunk,vector FROM vectors WHERE generation=?", (active,))
        self.kb.recover()
        info = self.kb.indexes(self.owner)
        self.assertEqual((info[0]["status"], info[0]["error"], info[1]["id"]), ("failed", "INTERRUPTED", active))
        with self.kb.db() as con:
            self.assertFalse(con.execute("SELECT 1 FROM vectors WHERE generation='lost'").fetchone())

    def test_resume_after_rebuild_restores_history_but_does_not_send_paused_text_during_rebuild(self):
        self.f.ready("note.txt", b"Synthetic old", {**META, "available_date": "2026-10-02"})
        did = self.f.ready("note.txt", b"Synthetic current", {**META, "available_date": "2026-10-03"})
        self.kb.document_action(self.owner, [did], "disable")
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=vectors) as adapter:
            self.kb.rebuild(self.owner)
            self.assertNotIn("Synthetic", str(adapter.call_args_list))
            self.assertEqual(self.kb.verify_index(self.owner)["chunks"], 0)
            with patch.object(self.kb.adapter, "embed", return_value=[[1., 0., 0.]] * 2), self.assertRaises(ServiceError):
                self.kb.document_action(self.owner, [did], "enable")
            self.assertFalse(self.search())
            self.kb.document_action(self.owner, [did], "enable")
            self.assertEqual(self.kb.verify_index(self.owner)["vectors"], 2)
            self.assertEqual(self.kb.search(self.owner, "Synthetic", as_of="2026-10-02")["retrieval_mode"], "hybrid")

    def test_verification_detects_missing_fts_and_damaged_vectors_without_model_calls(self):
        self.f.ready("bad.txt", b"Synthetic")
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=vectors):
            self.kb.rebuild(self.owner)
        with self.kb.db() as con:
            con.execute("UPDATE vectors SET vector='[1,1]'")
            con.execute("DELETE FROM chunk_fts")
        with patch.object(self.kb.adapter, "embed", side_effect=AssertionError):
            result = self.kb.verify_index(self.owner)
        self.assertFalse(result["ok"])
        self.assertEqual((result["vectors"], result["fts"], result["chunks"]), (0, 0, 1))

    def test_rebuilding_with_invalid_second_batch_keeps_last_good_generation(self):
        self.f.ready("many.txt", "\n".join(f"Synthetic row {i}" for i in range(18)).encode())
        self.kb.config(self.owner, LOCAL_EMBEDDING)
        with patch.object(self.kb.adapter, "embed", side_effect=vectors):
            active = self.kb.rebuild(self.owner)["id"]
        for response in ([[0., 1., 0.]] * 2, [[float("nan"), 0.]] * 2, [[0., 0.]] * 2):
            with patch.object(self.kb.adapter, "embed", side_effect=[[[1., 0.]] * 16, response]), self.assertRaises(ServiceError):
                self.kb.rebuild(self.owner)
            self.assertEqual(self.kb.config(self.owner)["active_index"], active)
            self.assertTrue(self.kb.verify_index(self.owner)["ok"])

    def test_worker_remains_online_during_a_slow_import(self):
        self.kb.upload(self.owner, "slow.txt", b"Synthetic", META)
        beats = []
        observed = threading.Event()
        heartbeat = Knowledge.heartbeat

        def record(kb, *args, **kwargs):
            value = heartbeat(kb, *args, **kwargs)
            if kwargs["state"] == "busy":
                beats.append(kwargs["current"])
                if len(beats) >= 2:
                    observed.set()
            return value

        def slow(_cfg, texts):
            self.assertTrue(observed.wait(5))
            return vectors(_cfg, texts)

        with (patch.dict("os.environ", {"STOCK_PREDICT_MAILER_MASTER_KEY": self.f.key.decode()}),
              patch("stock_predict_mailer.private_knowledge.worker.BEAT_EVERY", .05),
              patch.object(Knowledge, "heartbeat", record),
              patch("stock_predict_mailer.private_knowledge.embedding.EmbeddingAdapter.embed", side_effect=slow)):
            self.assertEqual(run(self.f.root, once=True), 0)
        self.assertTrue(observed.is_set())
        self.assertEqual(len(set(beats)), 1)
        self.assertEqual(self.kb.worker_status()["state"], "stopped")


class LifecycleAPITests(TestCase):
    def setUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.server = make_server(self.f.root, 0, self.f.key)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.server.server_port}", trust_env=False)
        self.addCleanup(self.client.close)
        self.client.get("/")
        self.client.headers["X-CSRF-Token"] = self.client.get("/api/session").json()["csrf_token"]
        self.client.headers["X-Memory-Key"] = self.f.access["key"]
        self.library = "a" * 32
        self.call("POST", "libraries", {"id": self.library, "name": "第二资料库"}, status=201)

    def call(self, method, path, payload=None, library="default", status=200):
        value = self.client.request(method, "/api/knowledge/" + path, json=payload,
                                    headers={"X-Knowledge-Library": library})
        self.assertEqual(value.status_code, status, value.text)
        return value.json()

    def test_single_library_sources_keep_the_same_version_and_scope_as_joint_retrieval(self):
        for library in ("default", self.library):
            uploaded = self.call("POST", "documents", {"filename": "report.csv", "metadata": META,
                                 "data": base64.b64encode(f"Subject,Code\nCorrection,{library}".encode()).decode()},
                                 library, 202)
            self.assertEqual(self.f.kb.process_one()["status"], "ready")
            for route in ("search", "answer"):
                for extra in ({}, {"libraries": [library]}):
                    with self.subTest(library=library, route=route, extra=extra):
                        found = self.call("POST", route, {"query": "Correction", "retrieval": "lexical", **extra}, library)
                        self.assertEqual(len(found["results"]), 1)
                        self.assertEqual(found["library_id"], library)
                        hit = found["results"][0]
                        self.assertEqual(hit["library_id"], library)
                        self.assertEqual(hit["source_version"], uploaded["id"])
                        self.assertEqual(hit["document_id"], uploaded["id"])
                        self.assertEqual(found["groups"][0]["library_id"], library)

    def test_url_encoded_citation_still_requires_the_same_library_and_exact_ordinal(self):
        did = self.f.ready("version.txt", b"LocalReferenceAnchor", META)
        plain = self.call("GET", f"citations/{did}:0")
        for encoded in ("%3A", "%3a"):
            with self.subTest(encoded=encoded):
                key = f"citations/{did}{encoded}0"
                self.assertEqual(self.call("GET", key), plain)
                self.call("GET", key, library=self.library, status=404)
                self.call("GET", f"citations/{did}{encoded}1", status=404)
        for invalid in ("%253A0", "%2F0", "%3A-1", "%3A0%3A0"):
            self.call("GET", f"citations/{did}{invalid}", status=400)

    def test_library_routes_document_revisions_batch_jobs_and_index(self):
        lib = self.library
        self.call("PUT", "import/rules", {"chunk_size": 800, "segmentation": {"mode": "financial"}}, lib)
        self.assertEqual(self.call("GET", "import/options", library=lib)["segmentation"]["mode"], "financial")
        self.assertEqual(self.call("GET", "import/options")["chunk_size"], 1600)
        self.call("POST", f"libraries/{lib}/archive", {})
        self.assertEqual(len(self.call("GET", "libraries")["items"]), 1)
        self.assertTrue(self.call("GET", "libraries?include_archived=1")["items"][1]["archived"])
        self.call("POST", f"libraries/{lib}/restore", {})
        doc = self.call("POST", "documents", {"filename": "test.txt", "metadata": META,
                                              "data": base64.b64encode(b"Synthetic original").decode()}, lib, 202)
        self.assertEqual(self.call("GET", "queue", library=lib)["jobs"][0]["id"], doc["id"])
        self.assertEqual(self.call("GET", "queue")["jobs"], [])
        self.assertEqual(self.f.kb.process_one()["status"], "ready")
        self.call("POST", "documents/batch", {"action": "disable", "ids": [doc["id"]]}, lib)
        self.assertEqual(self.call("GET", "documents?status=disabled", library=lib)["total"], 1)
        self.call("POST", "documents/batch", {"action": "enable", "ids": [doc["id"]]}, lib)
        job = self.call("POST", "documents/" + doc["id"] + "/revisions",
                        {"action": "metadata", "metadata": {"report_period": "2025FY"}}, lib, 202)
        for action in ("cancel", "retry"):
            self.call("POST", "documents/batch", {"action": action, "ids": [job["id"]]}, lib)
        self.assertEqual(self.f.kb.process_one()["status"], "ready")
        self.assertEqual(len(self.call("GET", "documents/" + job["id"] + "/versions", library=lib)), 2)
        self.assertEqual(self.call("POST", "indexes/verify", {}, lib)["fts"], 2)
        self.call("DELETE", f"libraries/{lib}", status=400)
        for item in (job, doc):
            self.call("DELETE", "documents/" + item["id"], library=lib)
        self.assertTrue(self.call("DELETE", f"libraries/{lib}")["deleted"])

    def test_federated_recall_replays_filters_and_rejects_access_before_any_embedding(self):
        for lib in ("default", self.library):
            version = self.call("POST", "documents", {"filename": "financial.txt", "metadata": {**META, "report_type": "年报"},
                                                      "data": base64.b64encode(("Synthetic " + lib).encode()).decode()}, lib, 202)
            self.assertEqual(self.f.kb.process_one()["id"], version["id"])
        opts = {"query": "Synthetic", "libraries": ["default", self.library], "metadata_filters": {"report_type": "年报"},
                "retrieval": "lexical", "candidate_limit": 20, "limit": 2, "rerank": "local", "score_threshold": 0}
        result = self.call("POST", "search", {**opts, "record": True})
        self.assertEqual({r["library_id"] for r in result["results"]}, set(opts["libraries"]))
        self.assertNotIn("Synthetic default", json.dumps(self.call("GET", "recall-history")))
        self.assertEqual(self.call("GET", "recall-history")["items"][0]["filters"]["metadata_filters"], opts["metadata_filters"])
        self.assertEqual(len(self.call("POST", "answer", opts)["results"]), 2)
        with patch.object(self.server.engine.knowledge, "search", side_effect=AssertionError):
            for libraries in ([self.library, "default"], ["default"] * 2, [], "default"):
                self.call("POST", "search", {**opts, "libraries": libraries}, status=400)
            self.call("POST", "search", {**opts, "as_of": "2099-01-01"}, status=400)
            self.call("POST", "search", {**opts, "cutoff_at": "2099-01-01T00:00:00Z"}, status=400)
            self.call("POST", "search", {**opts, "prior_day_only": False}, status=400)
            self.call("POST", f"libraries/{self.library}/archive", {})
            self.call("POST", "search", opts, status=404)

    def test_calendar_search_at_beijing_midnight_cannot_read_an_extra_microsecond(self):
        now = datetime.fromisoformat("2025-12-31T16:00:00Z")
        previous, exact, future = [self.f.ready(name + ".txt", b"CalendarMarker " + name.encode(),
                                               {"published_at": stamp, "available_at": stamp}) for name, stamp in (
            ("before", "2025-12-31T15:59:59.999999Z"), ("exact", "2025-12-31T08:00:00-08:00"),
            ("future", "2025-12-31T16:00:00.000001Z"))]
        unknown = self.f.ready("day.txt", b"CalendarMarker day precision", {"available_date": "2026-01-01"})
        opts = {"query": "CalendarMarker", "retrieval": "lexical", "limit": 6}
        with patch("stock_predict_mailer.control.server.utcnow", return_value=now):
            for route in ("search", "answer"):
                for scope in ({}, {"libraries": ["default", self.library]}):
                    for window, expected in (
                        ({"as_of": "2025-12-31"}, {previous}), ({"as_of": "2026-01-01"}, {previous, exact, unknown}),
                        ({}, {previous, exact, unknown}), ({"cutoff_at": "2026-01-01T00:00:00+08:00"}, {previous, exact}),
                    ):
                        with self.subTest(route=route, scope=scope, window=window):
                            found = self.call("POST", route, {**opts, **scope, **window})
                            ids = {hit["document_id"] for hit in found["results"]}
                            self.assertNotIn(future, ids)
                            self.assertEqual(ids, expected)
                            self.assertLessEqual(datetime.fromisoformat(found["cutoff_at"]), now)
                            self.assertEqual(found["as_of"], window.get("as_of", "2026-01-01"))
            for extra in ({"as_of": "2026-01-02"}, {"cutoff_at": "2026-01-01T00:00:00.000001+08:00"}):
                self.call("POST", "search", {**opts, **extra}, status=400)

    def test_analysis_preview_uses_the_same_prediction_window_without_task_admission(self):
        p = MockPredictionAdapter().fetch()
        now = datetime.fromisoformat(p["generated_at"])
        for i, stamp in enumerate([now - timedelta(hours=1), now + timedelta(minutes=1)]):
            self.f.ready(f"finance-{i}.txt", f"Synthetic case {i}".encode(), {
                "published_at": stamp.isoformat(), "available_at": stamp.isoformat()})
        payload = {"prediction": p, "knowledge_query": "Synthetic", "knowledge_libraries": ["default", self.library],
                   "knowledge_options": {"retrieval": "lexical", "limit": 3}}
        with patch.object(self.server.engine, "submit", side_effect=AssertionError):
            data = self.call("POST", "analysis-preview", payload)
            self.assertEqual([row["filename"] for row in data["results"]], ["finance-0.txt"])
            self.assertEqual(self.call("GET", "recall-history")["total"], 0)
            for changes in ({"knowledge_to_model": True}, {"knowledge_libraries": []}, {"knowledge_libraries": True},
                            {"knowledge_options": {"as_of": "2099-01-01"}}, {"notify": True}, {"_knowledge_owner": self.f.other}):
                self.call("POST", "analysis-preview", {**payload, **changes}, status=400)
