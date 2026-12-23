"""Contract checks for the fixed synthetic retrieval benchmark."""
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import benchmark_knowledge_answers as answers
from scripts import benchmark_knowledge_quality as bench

from stock_predict_mailer.agent_service.contracts import ServiceError


class BenchmarkTests(TestCase):
    def test_post_tuning_check_uses_the_archived_inputs(self):
        self.assertEqual(bench.suite_digest(bench.load_suite("transfer")),
                         "4465d086f38204a8c6e6e62a71975b851196d872a33b1a4d7e976de34a678c31")

    def test_suite_digest_changes_with_order_or_query(self):
        suite = bench.load_suite("financial")
        digest = bench.suite_digest(suite)
        self.assertEqual(digest, bench.suite_digest(bench.load_suite("financial")))
        reverse = {**suite, "documents": dict(reversed(suite["documents"].items()))}
        self.assertNotEqual(digest, bench.suite_digest(reverse))
        suite["cases"][0]["query"] += "?"
        self.assertNotEqual(digest, bench.suite_digest(suite))

    def test_all_suites_have_frozen_case_ids_and_targets(self):
        for name, count in (("financial", 42), ("general", 11), ("holdout", 17), ("ranking", 10),
                            ("variants", 24), ("transfer", 22)):
            with self.subTest(name=name):
                suite = bench.load_suite(name)
                self.assertEqual(len(suite["cases"]), count)
                for case in suite["cases"]:
                    self.assertTrue(case["query"].strip())
                    self.assertEqual(len(case["gold"]), len(set(case["gold"])))
                    for key in case["gold"]:
                        doc = suite["documents"][key]
                        self.assertIn(doc.get("library", "default"), case.get("libraries", ["default"]))
                        self.assertIn(case.get("contains", ""), doc["text"])

    def test_repeated_chunks_do_not_multiply_recall_or_gain(self):
        kb = Mock()
        hit = {"library_id": "default", "citation_id": "a:0", "document_id": "a", "source_hash": "hash", "text": "synthetic"}
        result = ([hit, {**hit, "citation_id": "a:1"}], {"lexical"}, [], 7.1)
        data = {"a": ("file", "default", "hash", {"available_date": "2026-01-01"})}
        case = {"id": "test", "gold": ["file", "different"]}
        with patch.object(bench, "retrieve", return_value=result):
            row = bench.measure(kb, {"default": "owner"}, data, case, {"as_of": "2026-01-02", "limit": 3}, repeat=2)
        self.assertEqual((row["recall"], row["precision"], row["reciprocal_rank"]), (.5, 1 / 3, 1.))
        self.assertAlmostEqual(row["ndcg"], .613147, places=6)
        self.assertEqual(row["verified"], 2)
        self.assertFalse(row["passed"])
        self.assertIsNone(bench.summary([row])["false_positive_rate"])

    def test_zero_hit_query_counts_each_rejected_citation_and_boundary(self):
        kb = Mock()
        kb.check_hit.side_effect = ServiceError("NOT_FOUND", "stale")
        hit = {"library_id": "default", "citation_id": "a:0", "document_id": "a", "source_hash": "hash", "text": "synthetic"}
        data = {"a": ("file", "default", "hash", {"available_at": "2026-01-01T00:00:01+08:00"})}
        case = {"id": "negative", "gold": []}
        window = {"as_of": "2025-12-31", "cutoff_at": "2025-12-31T16:00:00Z", "limit": 3}
        with patch.object(bench, "retrieve", return_value=([hit], {"lexical"}, [], 1)):
            row = bench.measure(kb, {"default": "owner"}, data, case, window, repeat=1)
        summary = bench.summary([row])
        self.assertEqual((summary["false_positive_rate"], summary["future_leaks"], summary["citation_integrity"]), (1., 1, 0.))
        self.assertIsNone(summary["mrr"])
        self.assertFalse(bench.too_late(data["a"][-1], {**window, "cutoff_at": "2025-12-31T16:00:01Z"}))


class AnswerBenchmarkTests(TestCase):
    def test_result_does_not_count_a_retrieved_source_as_an_answer(self):
        case = {"id": "q", "query": "Question", "gold": []}
        hit = {"citation_id": "article:1", "document_id": "article"}
        found = {"as_of": "2026-05-01", "results": [hit]}
        for status, code in (("failed", "BAD_RESPONSE"), ("insufficient", None)):
            row = answers.observation(case, found, {"status": status, "sections": [], "code": code}, {"article": ("doc",)})
            self.assertEqual((row["status"], row["code"], row["retrieved"], row["sections"]), (status, code, ["doc"], []))

    def test_answer_benchmark_requires_real_answers_and_retrieved_identifiers(self):
        case = {"id": "q", "query": "Question", "gold": ["doc"]}
        hit = {"citation_id": "article:1", "document_id": "article"}
        found = {"as_of": "2026-05-01", "results": [hit]}
        section = {"text": "synthetic", "citation_ids": ["article:1"]}
        result = {"status": "answered", "sections": [section]}
        versions = {"article": ("doc",)}
        for invalid in ({**result, "simulated": True}, {**result, "sections": []},
                        {**result, "sections": [{**section, "citation_ids": ["article:2"]}]}):
            with self.assertRaises(RuntimeError):
                answers.observation(case, found, invalid, versions)
        row = answers.observation(case, found, result, versions)
        self.assertEqual(row["sections"], [{"text": "synthetic", "sources": ["doc"]}])

    def test_no_loopback_calls_without_explicit_ollama_option(self):
        with patch.object(answers, "replay") as replay, patch("sys.stderr"):
            for argv in (["benchmark"], ["benchmark", "--ollama", "--port", "0"], ["benchmark", "--ollama", "--port", "90000"]):
                with patch("sys.argv", argv), self.assertRaises(SystemExit) as result:
                    answers.main()
                self.assertEqual(result.exception.code, 2)
            replay.assert_not_called()
