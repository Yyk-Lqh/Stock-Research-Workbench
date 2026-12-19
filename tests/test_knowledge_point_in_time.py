"""Time, publication and withdrawal checks against isolated encrypted stores."""
import asyncio
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.knowledge_rag import generate_answer
from stock_predict_mailer.control.workflow_knowledge import _available_context, merge_hits
from stock_predict_mailer.control.workflow_knowledge import retrieve as workflow_retrieve
from stock_predict_mailer.core import Config
from stock_predict_mailer.knowledge_api import _context, ingest_document, retrieve, revoke, validate_citations
from stock_predict_mailer.private_knowledge import evaluation
from stock_predict_mailer.private_knowledge.embedding import EmbeddingAdapter
from test_private_knowledge import Fixture

EARLY = "2025-03-01T08:15:00+08:00"
ISSUED = "2025-03-01T01:00:00Z"
LATE = "2025-03-01T09:00:00.000001+08:00"
NEXT = "2025-03-02T00:00:00Z"


def metadata(available):
    return {"published_at": EARLY, "available_at": available}


class KnowledgePointInTimeTests(TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.addCleanup(self.fixture.close)
        self.kb, self.owner = self.fixture.kb, self.fixture.owner

    def insert(self, text, stamp, **extra):
        return self.fixture.ready("data.txt", ("Synthetic " + text).encode(), {**metadata(stamp), **extra})

    def hits(self, **filters):
        return self.kb.search(self.owner, "Synthetic", **filters)["results"]

    def test_same_day_versions_selected_by_availability_even_if_imported_backwards(self):
        latest = self.insert("late", LATE, companies=["新资料公司"])
        early = self.insert("early", EARLY, companies=["旧标签公司"])
        self.assertEqual([hit["document_id"] for hit in self.hits(cutoff_at=ISSUED)], [early])
        self.assertEqual([hit["document_id"] for hit in self.hits(as_of="2025-03-01")], [latest])
        self.assertEqual([hit["document_id"] for hit in self.hits(cutoff_at=NEXT)], [latest])
        result = self.kb.search(self.owner, "旧标签公司", cutoff_at=NEXT)
        self.assertFalse(result["anchors"])

    def test_republication_never_reactivates_retired_evidence_or_indexes_it_again(self):
        self.insert("first", EARLY)
        withdrawn = self.insert("withdrawn", ISSUED)
        previous = self.hits(cutoff_at=ISSUED)[0]
        self.kb.retire(self.owner, withdrawn)
        active = self.insert("replacement", LATE)
        self.assertEqual(self.hits(cutoff_at=ISSUED), [])
        self.assertEqual(self.hits(cutoff_at=EARLY), [])
        self.assertEqual([hit["document_id"] for hit in self.hits(cutoff_at=NEXT)], [active])
        self.assertEqual(self.kb.original(self.owner, withdrawn)[1], b"Synthetic withdrawn")
        self.assertEqual(_available_context(self.kb, self.owner, [previous]), [])
        with patch.object(self.kb.adapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]) as embed:
            self.kb.rebuild(self.owner)
        self.assertEqual(embed.call_args.args[1], ["Synthetic replacement"])

    def test_pending_delete_blocks_citation_and_deleting_current_does_not_restore_older_hits(self):
        self.insert("first", EARLY)
        withdrawn = self.insert("second", ISSUED)
        citation = self.hits(cutoff_at=ISSUED)[0]["citation_id"]
        with patch.object(Path, "unlink", side_effect=PermissionError("fixture lock")), self.assertRaises(ServiceError):
            self.kb.delete(self.owner, withdrawn)
        with self.assertRaises(ServiceError):
            self.kb.citation(self.owner, citation)
        self.assertEqual(self.kb.document(self.owner, withdrawn)["status"], "deleting")
        for inspect in (self.kb.original, self.kb.review, lambda owner, did: self.kb.document(owner, did, detail=True)):
            with self.subTest(inspect=inspect), self.assertRaises(ServiceError):
                inspect(self.owner, withdrawn)
        self.kb.delete(self.owner, withdrawn)
        self.insert("third", LATE)
        self.assertFalse(self.hits(cutoff_at=ISSUED))

    def test_revalidate_after_vector_call_if_document_was_deleted(self):
        did = self.insert("first", EARLY)
        with patch.object(self.kb.adapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]):
            self.kb.rebuild(self.owner)

        def remove(cfg, texts):
            self.kb.delete(self.owner, did)
            return [[1., 0.]]

        with patch.object(self.kb.adapter, "embed", side_effect=remove) as embed:
            with self.assertRaises(ServiceError) as caught:
                self.hits(cutoff_at=ISSUED)
            self.assertEqual(caught.exception.code, "INDEX_CHANGED")
            embed.assert_called_once()
        self.assertEqual(self.hits(cutoff_at=ISSUED), [])

    def test_submicrosecond_availability_is_rejected_before_import_or_search(self):
        late = "2025-03-01T09:00:00.0000001+08:00"
        with self.assertRaises(ServiceError) as caught:
            self.kb.upload(self.owner, "future.txt", b"Synthetic", metadata(late))
        self.assertEqual(caught.exception.code, "INVALID_INPUT")

    def test_row_available_after_cutoff_is_not_rounded_back_into_view(self):
        source = "date,available_at,text\n2025-02-28,2025-03-01T09:00:00.0000001+08:00,SyntheticFuture\n"
        self.fixture.ready("precise.csv", source.encode(), metadata(EARLY))
        self.assertEqual(self.kb.search(self.owner, "SyntheticFuture", cutoff_at=ISSUED, prior_day_only=True)["results"], [])

    def test_row_time_excludes_late_and_invalid_values_in_both_retrieval_modes(self):
        source = f"date,available_at,text\n2025-02-28,{ISSUED},SyntheticEarly\n2025-02-28,{LATE},SyntheticLate\n"
        source += "not-a-date,2025-02-28T12:00:00Z,SyntheticUnknown\n2025-02-28,invalid,SyntheticBadTime\n"
        self.fixture.ready("rows.csv", source.encode(), metadata(EARLY))
        with patch.object(self.kb.adapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]):
            self.kb.rebuild(self.owner)
            for mode in ("lexical", "auto"):
                found = self.kb.search(self.owner, "SyntheticEarly SyntheticLate SyntheticUnknown SyntheticBadTime",
                                       retrieval=mode, cutoff_at=ISSUED, prior_day_only=True)
                self.assertEqual([hit["fields"]["text"] for hit in found["results"]], ["SyntheticEarly"])

    def test_precise_row_cutoff_matches_while_same_day_date_without_its_own_time_is_hidden(self):
        source = f"date,available_at,text\n2025-03-01,{ISSUED},SyntheticEarly\n2025-03-01,{LATE},SyntheticLate\n"
        self.fixture.ready("timed.csv", source.encode(), metadata(EARLY))
        self.fixture.ready("dated.csv", b"date,text\n2025-03-01,SyntheticUnknown\n", metadata(EARLY))
        rows = self.kb.search(self.owner, "SyntheticEarly SyntheticLate SyntheticUnknown",
                              cutoff_at=ISSUED, prior_day_only=True)["results"]
        self.assertEqual([row["fields"]["text"] for row in rows], ["SyntheticEarly"])
        self.kb.check_hits(self.owner, rows, as_of="2025-03-01", cutoff_at=ISSUED, prior_day_only=True)

    def test_evaluation_marks_a_late_or_unverified_row_unsafe_before_scoring(self):
        self.insert("audit", EARLY)
        cases = self.fixture.root / "cases.json"
        cases.write_text(json.dumps({"version": 1, "cases": [
            {"id": "guard", "query": "Synthetic", "as_of": "2025-03-01",
             "expect": {"logical": ["data.txt"], "keywords": ["Synthetic"]}},
        ]}), encoding="utf-8")
        normal_search = self.kb.search

        def leaking_search(*args, **kwargs):
            result = normal_search(*args, **kwargs)
            result["results"][0]["metadata"]["row_timing"] = {"available_at": LATE}
            result.update(cutoff_at=ISSUED, prior_day_only=True)
            return result

        with patch.object(evaluation, "open_store", return_value=(self.kb, self.owner)), patch.object(
                self.kb, "search", side_effect=leaking_search):
            report = evaluation.run(self.fixture.root, cases, progress=False)
        self.assertEqual(report["verdict"], "unsafe")
        self.assertFalse(report["gates"]["safe"])
        self.assertEqual(len(report["gates"]["leaks"]), 1)
        for timing in ({"data_date": "2025-03-02"}, {"row_timing": {"可用时间": "invalid"}},
                       {"available_date": None}):
            with self.subTest(timing=timing):
                entry = {"citation_id": "demo:0", "metadata": {"document_date": None, "available_date": "2025-02-28", **timing}}
                self.assertTrue(evaluation._leaks([entry], "2025-03-01"))

    def test_workflow_context_rechecks_scope_version_hash_chunk_and_text(self):
        self.insert("first", EARLY)
        item = self.hits(cutoff_at=ISSUED)[0]
        hits = merge_hits([[("default", item)]], 2)
        self.assertEqual(_available_context(self.kb, self.owner, hits), hits)
        self.assertEqual(_available_context(self.kb, self.fixture.other, hits), [])
        for invalid in ({"text": "fabricated"}, {"source_version": "0" * 32}, {"source_hash": "0" * 64},
                        {"location": {"line": 200}}, {"filename": "spoof.txt"}):
            with self.subTest(invalid=invalid):
                self.assertEqual(_available_context(self.kb, self.owner, [{**hits[0], **invalid}]), [])

    def test_rag_rechecks_before_and_after_generation_and_clears_stale_response(self):
        for phase in ("before", "during"):
            with self.subTest(phase=phase):
                did = self.insert("confidential_" + phase, EARLY)
                found = self.kb.search(self.owner, "Synthetic", cutoff_at=ISSUED)
                engine = Mock(knowledge=self.kb, store=self.fixture.store)
                engine.models.profile.return_value = {"name": "offline", "provider": "mock", "parameters": {"max_tokens": 128}}

                async def withdraw(*args, document=did, **kwargs):
                    self.kb.retire(self.owner, document)
                    return {"sections": [{"text": "obsolete", "sources": ["S1"]}]}

                engine.models.workflow_generate = AsyncMock(side_effect=withdraw)
                if phase == "before":
                    self.kb.retire(self.owner, did)
                answer = asyncio.run(generate_answer(engine, found, "Synthetic", "offline", owner=self.owner))
                self.assertEqual(engine.models.workflow_generate.await_count, int(phase == "during"))
                self.assertEqual(answer["status"], "failed")
                self.assertEqual(answer["sections"], [])
                for field in ("results", "groups", "relations", "anchors"):
                    self.assertEqual(found[field], [])
                self.assertNotIn("confidential", str(found))
                self.assertNotIn("obsolete", str(answer))

    def test_unavailable_table_cannot_create_company_or_stock_anchors(self):
        queries = ("合成公司", "000001.SZ")
        baseline = {q: self.kb.search(self.owner, q, cutoff_at=ISSUED, prior_day_only=True)["anchors"] for q in queries}
        raw = "日期,可用时间,摘要\n2025-02-28,2025-03-01T01:00:01Z,Synthetic\n".encode()
        self.fixture.ready("rows.csv", raw, {**metadata(EARLY), "companies": ["合成公司"], "stock_codes": ["000001.SZ"]})
        for query in queries:
            with self.subTest(query=query):
                found = self.kb.search(self.owner, query, cutoff_at=ISSUED, prior_day_only=True)
                self.assertEqual(found["results"], [])
                self.assertEqual(found["anchors"], baseline[query])
                later = self.kb.search(self.owner, query, cutoff_at=NEXT, prior_day_only=True)["anchors"]
                self.assertTrue(any(row["slots"] for row in later))

    def test_workflow_uses_the_requested_historical_version_after_a_newer_release(self):
        self.insert("old", EARLY)
        hit = self.hits(as_of="2025-03-01")[0]
        dated = merge_hits([[("default", hit)]], 1, as_of="2025-03-01")
        self.insert("new", NEXT)
        self.assertEqual(_available_context(self.kb, self.owner, dated), dated)
        self.assertFalse(_available_context(self.kb, self.owner, [{**dated[0], "as_of": "2025-03-02"}]))
        self.assertFalse(_available_context(self.kb, self.owner, [{**dated[0], "parent_context": "fabricated"}]))

    def test_live_workflow_binds_all_libraries_to_the_same_instant(self):
        early = self.insert("old", EARLY)
        self.insert("late", LATE)
        with patch("stock_predict_mailer.control.workflow_knowledge.utcnow", return_value=datetime.fromisoformat(ISSUED)):
            output = asyncio.run(workflow_retrieve(self.kb, {"default": self.owner}, "Synthetic",
                                                   {"limit": 2}, "2025-03-01", Mock(), "search"))
        self.assertEqual([hit["document_id"] for hit in output["hits"]], [early])
        self.assertEqual(_available_context(self.kb, self.owner, output["hits"]), output["hits"])

    def test_contradictory_row_publication_stamps_are_not_valid_evidence(self):
        source = "date,published_at,available_at,text\n2025-02-28,2025-03-01T00:00:00Z,2025-02-28T23:00:00Z,Synthetic\n"
        self.fixture.ready("times.csv", source.encode(), metadata(EARLY))
        self.assertFalse(self.hits(cutoff_at=ISSUED))

    def test_expired_document_stays_auditable_but_cannot_drive_active_relationships(self):
        relationship = [{"subject": "甲公司", "predicate": "供应商", "object": "乙公司", "valid_from": "2025-01-01"}]
        self.fixture.ready("chain.json", json.dumps(relationship, ensure_ascii=False).encode(),
                           {**metadata(EARLY), "valid_to": "2025-03-01"})
        self.fixture.ready("event.txt", "乙公司发生停产事件".encode(), metadata(EARLY))
        query = "甲公司乙公司供应链风险"
        self.assertTrue(self.kb.answer(self.owner, query, cutoff_at=ISSUED)["inferences"])
        later = self.kb.answer(self.owner, query, cutoff_at=NEXT)
        self.assertTrue(any(hit["expired"] for hit in later["results"]))
        self.assertFalse(later["relations"])
        self.assertFalse(later["inferences"])

    def test_expired_event_is_not_combined_with_a_current_relationship(self):
        relationship = [{"subject": "甲公司", "predicate": "供应商", "object": "乙公司", "valid_from": "2025-01-01"}]
        self.fixture.ready("chain.json", json.dumps(relationship, ensure_ascii=False).encode(), metadata(EARLY))
        self.fixture.ready("event.txt", "乙公司发生停产事件".encode(), {**metadata(EARLY), "valid_to": "2025-03-01"})
        current = self.kb.answer(self.owner, "甲公司供应链风险", cutoff_at=NEXT)
        self.assertTrue(current["relations"])
        self.assertTrue(any(hit["expired"] for hit in current["results"]))
        self.assertFalse(current["inferences"])

    def test_pending_earlier_upload_does_not_return_after_a_retirement(self):
        early = self.kb.upload(self.owner, "data.txt", b"Synthetic old", metadata(EARLY))
        late = self.kb.upload(self.owner, "data.txt", b"Synthetic later", metadata(ISSUED))
        self.kb.process_one(target=(self.owner, late["id"]))
        self.kb.retire(self.owner, late["id"])
        self.kb.process_one(target=(self.owner, early["id"]))
        self.insert("replacement", LATE)
        self.assertFalse(self.hits(cutoff_at=ISSUED))

    def test_source_snapshot_uses_verified_fetch_time_without_inventing_publication(self):
        item = self.kb.upload(self.owner, "source.txt", b"Synthetic offline snapshot",
                              {"available_date": "2025-03-01"}, origin={"fetched_at": LATE})
        self.kb.process_one()
        self.assertFalse(self.hits(cutoff_at=ISSUED))
        hit = self.hits(cutoff_at=LATE, prior_day_only=True)[0]
        self.assertEqual(hit["document_id"], item["id"])
        self.assertNotIn("published_at", hit["metadata"])
        self.assertEqual(hit["metadata"]["origin"]["fetched_at"], LATE)
        self.kb.check_hit(self.owner, hit, as_of="2025-03-01", cutoff_at=LATE, prior_day_only=True)


class HistoricalCitationTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(EmbeddingAdapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]))
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.cfg = Config(folder / "state")
        self.path = folder / "memo.txt"

    def publish(self, text, stamp):
        self.path.write_text("Synthetic " + text, encoding="utf-8")
        return ingest_document(self.cfg, self.path, EARLY, stamp, ["owner", "peer"])["document_id"]

    def test_old_version_passes_at_its_own_cutoff_but_not_after_correction(self):
        self.publish("early", EARLY)
        self.publish("late", LATE)
        evidence = retrieve(self.cfg, "Synthetic", ISSUED)
        self.assertEqual(evidence[0]["content"], "Synthetic early")
        validate_citations(self.cfg, evidence, ISSUED)
        with self.assertRaises(ValueError):
            validate_citations(self.cfg, evidence, NEXT)

    def test_revoke_on_grant_survives_later_publish_and_covers_all_copies(self):
        self.publish("early", EARLY)
        did = self.publish("second", ISSUED)
        revoke(self.cfg, did)
        self.publish("late", LATE)
        for principal in ("owner", "peer"):
            cfg = Config(self.cfg.workspace, principal=principal)
            self.assertEqual(retrieve(cfg, "Synthetic", ISSUED), [])
            self.assertEqual([hit["content"] for hit in retrieve(cfg, "Synthetic", NEXT)], ["Synthetic late"])

    def test_issuer_can_revoke_peer_only_grant_without_reading_evidence(self):
        self.path.write_text("Synthetic peer-only memo", encoding="utf-8")
        did = ingest_document(self.cfg, self.path, EARLY, EARLY, ["peer", "second"])["document_id"]
        peer = Config(self.cfg.workspace, principal="peer")
        other = Config(self.cfg.workspace, principal="second")
        stranger = Config(self.cfg.workspace, principal="stranger")
        evidence = retrieve(peer, "Synthetic", ISSUED)
        self.assertEqual(evidence[0]["document_id"], did)
        self.assertTrue(retrieve(other, "Synthetic", ISSUED))
        self.assertFalse(retrieve(self.cfg, "Synthetic", ISSUED))
        kb, owner = _context(self.cfg)
        with self.assertRaises(ServiceError):
            kb.original(owner, did)
        with self.assertRaises(ValueError):
            validate_citations(self.cfg, evidence, ISSUED)
        for unrelated in (stranger, peer, other):
            with self.subTest(principal=unrelated.principal), self.assertRaises(ValueError):
                revoke(unrelated, did)
        self.assertTrue(retrieve(peer, "Synthetic", ISSUED))
        revoke(self.cfg, did)
        for recipient in (peer, other):
            self.assertFalse(retrieve(recipient, "Synthetic", ISSUED))
        with self.assertRaises(ValueError):
            validate_citations(peer, evidence, ISSUED)

    def test_forged_source_fields_never_validate_even_with_correct_content_digest(self):
        self.publish("early", EARLY)
        hit = retrieve(self.cfg, "Synthetic", ISSUED)[0]
        for change in ({"chunk_id": 9999}, {"document_id": "0" * 32}, {"title": "spoof.txt"},
                       {"available_at": LATE}, {"published_at": LATE}, {"ordinal": 42}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_citations(self.cfg, [{**hit, **change}], ISSUED)

    def test_company_label_only_change_preserves_hash_bound_source(self):
        did = self.publish("original", EARLY)
        evidence = retrieve(self.cfg, "Synthetic", ISSUED)
        kb, owner = _context(self.cfg)
        latest = kb.stage_company_labels(owner, did, ["合成甲公司"])["id"]
        self.assertTrue(kb.process_one(target=(owner, latest))["active"])
        with self.assertRaises(ServiceError):
            kb.stage_company_labels(owner, latest, ["合成乙公司"])
        validate_citations(self.cfg, evidence, ISSUED)
        revoke(self.cfg, did)
        self.assertFalse(kb.document(owner, latest)["active"])
        with self.assertRaises(ValueError):
            validate_citations(self.cfg, evidence, ISSUED)
