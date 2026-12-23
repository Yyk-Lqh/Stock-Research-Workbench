"""Retrieval controls, issuer and period precision, ranking and verification gates."""
from __future__ import annotations

import json
from unittest import TestCase
from unittest.mock import patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.private_knowledge import evaluation
from stock_predict_mailer.private_knowledge.aliases import expand
from stock_predict_mailer.private_knowledge.query import Query
from stock_predict_mailer.private_knowledge.retrieval import ranked_candidates, validate_options
from stock_predict_mailer.private_knowledge.service import Knowledge
from test_private_knowledge import META, Fixture


class RetrievalQualityTests(TestCase):
    def setUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.kb, self.owner = self.f.kb, self.f.owner

    def add(self, name, text, **tags):
        return self.f.ready(name + ".txt", text.encode(), {**META, **tags})

    def search(self, query, **options):
        return self.kb.search(self.owner, query, as_of="2026-11-30", **options)

    def vectors(self):
        self.kb = self.f.kb = Knowledge(self.f.store, require_embeddings=True)
        return self.enterContext(patch.object(self.kb.adapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]))

    def test_equal_fusion_scores_never_prefer_a_random_document_uuid(self):
        # Re-importing the same corpus yields new version UUIDs. Neither the
        # candidate cutoff nor the local reranker should use them as evidence.
        for ids in ("abc", "cba", "bac"):
            for mode in ("off", "local"):
                with self.subTest(ids=ids, mode=mode):
                    hits = [{"citation_id": tag * 32 + ":0", "chunk_id": key, "score": .02,
                             "ranking": {"vector_similarity": cosine}, "anchored": False,
                             "text": "Same excerpt", "matched_terms": []}
                            for tag, key, cosine in zip(ids, (3, 1, 2), (.6, .6, .8), strict=True)]
                    ranked, _ = ranked_candidates(hits, limit=1, candidate_limit=2, rerank=mode, query_words=set())
                    self.assertEqual([(h["chunk_id"], h["fused_rank"]) for h in ranked], [(2, 1), (1, 2)])

    def test_financial_disagreement_is_scoped_to_the_same_row_subject_period_and_unit(self):
        values = [("甲公司", "2024FY", "万元", "956"), ("甲公司", "2025FY", "万元", "1,230.00"),
                  ("乙公司", "2025FY", "万元", "1050"), ("甲公司", "2025FY", "亿元", "8.25"),
                  ("甲公司", "2025FY", "万元", "1230")]
        docs = []
        for i, (company, period, unit, value) in enumerate(values):
            row = f'公司,报告期,单位,营业收入\n{company},{period},{unit},"{value}"\n'
            docs.append(self.f.ready(f"finance-{i}.csv", row.encode(), {**META, "report_type": "年度报告"}))
        initial = self.kb.answer(self.owner, "营业收入", limit=12, retrieval="lexical")
        self.assertEqual(len(initial["results"]), len(values))
        self.assertEqual(initial["conflicts"], [])
        revision = "公司,报告期,单位,营业收入\n甲公司,2025FY,万元,1248.65\n"
        other = self.f.ready("another.csv", revision.encode(), {**META, "report_type": "年度报告"})
        for preset in ("stock", "general"):
            with self.subTest(preset=preset):
                result = self.kb.answer(self.owner, "营业收入", limit=12, retrieval="lexical", preset=preset)
                conflict, = result["conflicts"]
                self.assertEqual((conflict["subject"], conflict["field"], conflict["period"], conflict["unit"]),
                                 ("甲公司", "营业收入", "2025FY", "万元"))
                self.assertEqual({s["document_id"] for s in conflict["sources"]}, {docs[1], docs[4], other})
                self.assertEqual({s["value"] for s in conflict["sources"]}, {"1,230.00", "1230", "1248.65"})
                self.assertTrue(all(self.kb.citation(self.owner, s["citation_id"])["document"]["id"] == s["document_id"]
                                    for s in conflict["sources"]))

    def test_document_period_and_row_metric_identify_separate_values_even_with_a_shared_column_name(self):
        for i, (period, metric, value) in enumerate([("2023FY", "营业收入", 23), ("2025FY", "营业收入", 25),
                                                     ("2025FY", "净利润", 3)]):
            self.f.ready(f"row-{i}.csv", f"项目,本期\n{metric},{value}".encode(),
                         {**META, "report_period": period, "companies": ["合成股份"]})
        initial = self.kb.answer(self.owner, "本期", retrieval="lexical")
        self.assertEqual(len(initial["results"]), 3)
        self.assertEqual(initial["conflicts"], [])
        self.f.ready("alternate.csv", "项目,本期\n营业收入,27".encode(),
                     {**META, "report_period": "2025FY", "companies": ["合成股份"]})
        conflict, = self.kb.answer(self.owner, "本期", retrieval="lexical")["conflicts"]
        self.assertEqual((conflict["metric"], conflict["period"], conflict["field"]), ("营业收入", "2025FY", "本期"))
        self.assertEqual({s["value"] for s in conflict["sources"]}, {"25", "27"})

    def test_elapsed_time_needs_duration_evidence_in_any_unit(self):
        def accepts(question, evidence, *, stock=False, mode="auto"):
            intent = Query(question, stock=stock, retrieval=mode, anchors=[], focus=question)
            return intent.supports({"text": evidence, "logical": "资料", "filename": "资料.txt", "metadata": {}})

        for question in ("保修期为多少年", "租用几个月", "服务需要几个工作日", "How many weeks is the trial?"):
            for evidence in ("共三年半", "自入库起24个月", "2.5 小时内", "a two-week trial", "48 hours",
                             "有效期为2024年10月2日至2026年10月1日", "2024-03-15 — 2024-07-31",
                             "3 个工作日", "持续 90 日", "长期有效", "尚未确定", "无固定期限", "indefinite duration"):
                with self.subTest(question=question, evidence=evidence):
                    self.assertTrue(accepts(question, evidence))
            for evidence in ("2025年7月1日发布，费率为3.6%，每年调整。", "2024-08-11", "8月11日", "Deposit of $150 annually."):
                with self.subTest(question=question, evidence=evidence):
                    self.assertFalse(accepts(question, evidence))
        for question in ("过去几年费用走势", "最近几年有哪些变化", "每隔几天复查", "几月几日公布", "哪几年检修"):
            self.assertTrue(accepts(question, "费用降至1200元"))
        self.assertTrue(accepts("租赁几年", "每年调整", mode="lexical"))
        self.assertFalse(accepts("租赁几年", "每年调整", stock=True, mode="vector"))

    def test_duration_check_excludes_dates_before_vector_ranking(self):
        self.vectors()
        actual = self.add("计划", "场地租赁服务合同从签约之日起持续十二个月。")
        self.add("通知", "场地租赁服务合同于2025年11月2日公布，每年调整价格。")
        found = self.search("场地租赁服务合同为几年", preset="general")
        self.assertEqual([row["document_id"] for row in found["results"]], [actual])

    def test_combined_filters_exclude_invalid_vectors_before_querying(self):
        embed = self.vectors()
        tags = {"companies": ["澄渡新材"], "stock_codes": ["601257.SH"], "topics": ["业绩"],
                "industries": ["新材料"], "source": "研究所甲", "report_type": "季报", "report_period": "2025Q1",
                "published_at": "2026-03-01T16:00:00+08:00", "available_at": "2026-03-02T07:00:00+08:00"}
        did = self.f.ready("业绩.txt", "EPS 为 0.17 元".encode(), tags, "财报/业绩")
        other = self.f.ready("业绩附录.txt", "EPS 为 1.47 元".encode(), {**tags, "report_period": "2025Q2"}, "财报/附录")
        with self.kb.db() as con:
            con.execute("UPDATE vectors SET vector='[0,0]' WHERE chunk IN (SELECT id FROM chunks WHERE doc=?)", (other,))
            uploaded = con.execute("SELECT uploaded FROM documents WHERE id=?", (did,)).fetchone()[0][:10]
        filters = {"company": "澄渡新材", "filename": "业绩", "source": "研究所", "industry": "新材料",
                   "report_type": "季报", "report_period": "2025q1", "document_date_from": "2026-03-01",
                   "published_to": "2026-03-01", "uploaded_from": uploaded, "uploaded_to": uploaded, "available_to": "2026-03-02"}
        scope = {"topic": "业绩", "domains": ["财报"], "document_format": "txt", "stock_code": "601257"}
        embed.reset_mock()
        result = self.search("EPS", metadata_filters=filters, **scope)
        self.assertEqual([row["document_id"] for row in result["results"]], [did])
        self.assertEqual(result["retrieval_mode"], "hybrid")
        self.assertEqual(result["diagnostics"]["eligible_chunks"], 1)
        for key, wrong in (("version", other), ("industry", "能源"), ("company", "澄渡"), ("published_to", "2026-02-28"),
                           ("available_to", "2026-03-01"), ("source", "未授权来源"), ("uploaded_to", "2000-01-01")):
            with self.subTest(key=key):
                narrowed = {**filters, key: wrong}
                if key == "uploaded_to":
                    narrowed.pop("uploaded_from")
                excluded = self.search("EPS", metadata_filters=narrowed, **scope)
                self.assertEqual(excluded["diagnostics"]["reason_code"], "NO_ELIGIBLE")
                self.assertEqual(excluded["anchors"][0]["slots"], [])
        self.assertEqual(embed.call_count, 1)

    def test_a_version_filter_cannot_revive_old_or_disabled_evidence(self):
        old = self.f.ready("v.txt", b"previous amount", META, "record")
        new = self.f.ready("v.txt", b"current amount", {**META, "available_date": "2026-11-01"}, "record")
        self.assertFalse(self.search("amount", metadata_filters={"version": old})["results"])
        self.assertFalse(self.kb.search(self.owner, "amount", as_of="2026-10-05", metadata_filters={"version": new})["results"])
        historical = self.kb.search(self.owner, "amount", as_of="2026-10-05", metadata_filters={"version": old})
        self.assertEqual(historical["results"][0]["document_id"], old)
        self.kb.document_action(self.owner, [new], "disable")
        self.assertFalse(self.kb.search(self.owner, "amount", as_of="2026-10-05")["results"])

    def test_alias_boundaries_and_nested_financial_measures(self):
        self.assertEqual(expand("STEPS heroic")[1], [])
        self.assertEqual(expand("2025q3")[1][0]["alias"], "Q3")
        self.add("a", "2025年一季报，归属于上市公司股东的净利润22万元。")
        self.add("b", "2025年三季报，净利润30万元，投资活动产生的现金流量净额12万元。")
        self.assertFalse(self.search("2025Q3归母净利")["results"])
        self.assertFalse(self.search("经营现金流净额")["results"])
        self.assertEqual(self.search("2025Q1归母净利")["results"][0]["filename"], "a.txt")
        self.assertEqual(self.search("2025年三季报净利")["results"][0]["filename"], "b.txt")

    def test_legal_stem_ambiguity_does_not_override_a_specific_subject(self):
        embed = self.vectors()
        self.add("first", "上年营业收入42万元。", companies=["赤桥造纸集团"])
        self.add("second", "上年营业收入55万元。", companies=["赤桥造纸有限公司"])
        embed.reset_mock()
        for preset in ("stock", "general"):
            self.assertEqual(self.search("赤桥造纸营业收入", preset=preset)["diagnostics"]["reason_code"], "AMBIGUOUS_ENTITY")
        embed.assert_not_called()
        found = self.search("赤桥造纸集团的营业收入")
        self.assertEqual([a["value"] for a in found["anchors"]], ["赤桥造纸集团"])
        self.assertEqual(found["results"][0]["filename"], "first.txt")
        self.assertEqual([r["filename"] for r in self.search("营业收入", entity="赤桥造纸有限公司")["results"]], ["second.txt"])

    def test_wrong_topics_and_relationships_cannot_stand_in_for_an_answer(self):
        rows = [{"subject": "松涧造船", "predicate": "供应商", "object": "榆竹机床", "valid_from": "2025-01-01"}]
        self.f.ready("relations.json", json.dumps(rows).encode(), {**META, "companies": ["松涧造船"]})
        self.add("other", "净利润为 200 万元。", companies=["榆竹机床"])
        self.assertFalse(self.search("松涧造船净利润")["results"])
        self.assertFalse(self.search("主要办公地点", entity="松涧造船")["results"])
        self.assertTrue(self.search("松涧造船供应商")["relations"])

    def test_thresholds_are_verified_before_model_or_index_access(self):
        for option in ({"limit": True}, {"min_similarity": float("nan")}, {"score_threshold": 1.1},
                       {"candidate_limit": 1}, {"candidate_limit": 201}, {"rerank": "external"},
                       {"min_similarity": 0, "retrieval": "lexical"}, {"metadata_filters": {"status": "pending"}},
                       {"metadata_filters": {"version": "v1"}}, {"metadata_filters": {"filename": "x\n"}},
                       {"metadata_filters": {"available_to": "20260201"}},
                       {"metadata_filters": {"uploaded_from": "2026-01-02", "uploaded_to": "2026-01-01"}}):
            with self.subTest(option=option), self.assertRaises(ServiceError):
                validate_options(**{"limit": 3, **option})

    def test_vector_mode_uses_no_keyword_or_graph_fallback(self):
        embed = self.vectors()
        self.add("one", "询价编号 2026", companies=["风雪重工"])
        embed.side_effect = None
        embed.return_value = [[.6, .8]]
        low = self.search("询价编号", retrieval="vector", min_similarity=.61)
        self.assertEqual(low["diagnostics"]["reason_code"], "BELOW_THRESHOLD")
        hit = self.search("询价编号", retrieval="vector", min_similarity=.6)["results"][0]
        self.assertEqual(hit["ranking"], {"vector_similarity": .6, "vector_rank": 1, "keyword_rank": None, "stock_context": False})
        self.assertFalse(self.search("询价编号", retrieval="vector", score_threshold=.5)["results"])
        unrelated = self.search("风雪重工毛利率", retrieval="vector")
        self.assertFalse(unrelated["diagnostics"]["model_called"])
        self.assertFalse(unrelated["results"])
        embed.side_effect = ServiceError("EMBEDDING_UNAVAILABLE", "synthetic secret")
        auto = self.search("询价编号")
        pure = self.search("询价编号", retrieval="vector")
        self.assertEqual((auto["retrieval_mode"], pure["retrieval_mode"]), ("lexical", "unavailable"))
        self.assertIn("降级", auto["warnings"][0])
        self.assertNotIn("synthetic secret", str(pure["warnings"]))
        self.assertTrue(auto["results"])
        self.assertFalse(pure["results"])

    def test_model_and_persisted_vector_errors_are_visible(self):
        embed = self.vectors()
        self.add("ok", "示例数据")
        embed.side_effect = None
        for response, error in (([], "EMBEDDING_INVALID"), ([[float("nan"), 0]], "EMBEDDING_INVALID"),
                                ([[1., 0., 0.]], "EMBEDDING_DIMENSION")):
            embed.return_value = response
            self.assertEqual(self.search("示例")["diagnostics"]["vector_error"], error)
        embed.reset_mock()
        with self.kb.db() as con:
            con.execute("UPDATE vectors SET vector='[1,1]'")
        result = self.search("示例", retrieval="vector")
        self.assertEqual(result["diagnostics"]["vector_error"], "EMBEDDING_INVALID")
        self.assertFalse(result["results"])
        embed.assert_not_called()

    def test_index_revision_during_query_blocks_stale_hits(self):
        embed = self.vectors()
        did = self.add("ok", "可检索文本")

        def withdraw(cfg, texts):
            self.kb.retire(self.owner, did)
            return [[1., 0.]]

        embed.side_effect = withdraw
        with self.assertRaises(ServiceError) as error:
            self.search("检索")
        self.assertEqual(error.exception.code, "INDEX_CHANGED")

    def test_reranker_order_and_bounded_candidate_set(self):
        self.add("a", "冷凝器的功率是多少？详见会议提纲。")
        self.add("b", "冷凝器的额定功率为 50 千瓦。")
        query = "冷凝器的功率是多少？"
        default = self.search(query, preset="general", limit=1)
        capped = self.search(query, preset="general", limit=1, rerank="local", candidate_limit=1)
        ranked = self.search(query, preset="general", limit=1, rerank="local", candidate_limit=2)
        self.assertEqual([r["results"][0]["filename"] for r in (default, capped, ranked)], ["a.txt", "a.txt", "b.txt"])
        item = ranked["results"][0]
        self.assertEqual((item["fused_rank"], item["rerank_rank"], item["display_rank"]), (2, 1, 1))
        self.assertIn("包含数值", item["rerank_reasons"])
        self.assertLessEqual(item["rerank_score"], 1)

    def test_lexical_phrase_cannot_match_only_an_incidental_han_character(self):
        other = self.kb.library_owner(self.owner, self.kb.create_library(self.owner, {"name": "资料复本"})["id"])
        tags = {**META, "companies": ["星瀚科技"], "report_period": "2024FY"}
        text = ("# 星瀚科技 2024 年年度报告 · 主要经营指标\n星瀚科技 2024 年营业收入为 28.65 亿元，"
                "同比增长 12.2%。经营活动现金流量净额为 4.10 亿元。")
        options = {"preset": "general", "retrieval": "lexical", "rerank": "local", "candidate_limit": 12,
                   "limit": 3, "as_of": "2026-11-30"}
        for owner in (self.owner, other):
            item = self.kb.upload(owner, "年度报告.txt", text.encode(), tags)
            self.assertEqual(self.kb.process_one(target=(owner, item["id"]))["status"], "ready")
            scores = []
            for filters in ({}, {"company": "星瀚科技", "report_period": "2024FY"}):
                def hits(query, *, owner=owner, filters=filters):
                    return self.kb.search(owner, query, **options, metadata_filters=filters)["results"]
                for query in ("月球背面玄武岩锆石结晶温度是多少", "温度", "锆石", "海洋生物学"):
                    with self.subTest(owner=owner, filters=filters, query=query):
                        self.assertEqual([hit["matched_terms"] for hit in hits(query)], [])
                self.assertEqual(hits("度")[0]["matched_terms"], ["度"])
                self.assertTrue(hits("现金"))
                self.assertTrue(hits("营业收入 预算"))
                hit = hits("星瀚科技 2024 年营业收入")[0]
                scores.append((hit["matched_terms"], hit["score"], hit["rerank_score"]))
            self.assertEqual(scores[0], scores[1])

    def test_lexical_disconnected_characters_need_local_body_support(self):
        match = self.add("short", "车间泵房需要更换主轴润滑油。")
        direct = self.add("direct", "油泵备件须入库。")
        self.add("distant", "车间泵房每天都需要完成例行巡视和现场作业登记记录，清点润滑油。")
        self.add("tag", "泵房设备维护。", topics=["三轮车", "钻油厂"])
        self.add("repeated", "油、油、油、油，泵房。")
        result = self.search("车用油泵", preset="general", retrieval="lexical")
        self.assertEqual([row["document_id"] for row in result["results"]], [direct, match])
        self.assertEqual(set(result["results"][1]["matched_terms"]), {"车", "油", "泵"})

    def test_local_rerank_separates_dates_and_measurements(self):
        def reasons(text):
            hit = {"chunk_id": 1, "text": text, "anchored": False, "score": 1/61, "matched_terms": ["报告"],
                   "ranking": {"vector_similarity": None}}
            ranked, _ = ranked_candidates([hit], limit=1, candidate_limit=1, rerank="local", query_words={"报告"})
            return ranked[0]["rerank_reasons"]

        for text in ("# 星瀚科技 2024 年年度报告", "2024年10月31日披露", "2024-06-10", "2025Q2", "FY 2024",
                     "3月31日", "2024 年第 3 季度", "2024/10/31 10:30", "Q4 2023"):
            with self.subTest(text=text):
                self.assertNotIn("包含数值", reasons(text))
        for text in ("2024 年营业收入 2024 万元", "营业收入为 2024.5 万元", "2024Q2 产量 2024 吨",
                     "增长12.2%", "本季度交付了十台", "每两周一次", "温度 82 摄氏度"):
            with self.subTest(text=text):
                self.assertIn("包含数值", reasons(text))

    def test_history_keeps_only_encrypted_controls_and_aggregate_diagnostics(self):
        self.add("report", "贴现率由内部团队记录。")
        result = self.search("贴现率")
        result["diagnostics"] = {"libraries": [{"id": "default", "raw": "secret detail", **result["diagnostics"]}]}
        self.kb.record_recall(self.owner, {"query": "贴现率", "libraries": ["default"], "allow_external": True}, result)
        saved = self.kb.recall_history(self.owner, 1)["items"][0]
        self.assertEqual(saved["diagnostics"]["candidate_count"], 1)
        self.assertEqual(saved["filters"]["libraries"], ["default"])
        for hidden in ("secret detail", "allow_external", "内部团队"):
            self.assertNotIn(hidden, str(saved))
        with self.kb.db() as con:
            self.assertNotIn("贴现率", str(con.execute("SELECT body FROM recall_history").fetchone()[0]))

    def test_evaluation_v2_distinct_gains_integrity_gate_and_blocked_model(self):
        self.add("gold", "目标资料披露核算流水。", topics=["核算"])
        cases = self.f.root / "v2.json"
        cases.write_text(json.dumps({"version": 2, "cases": [
            {"id": "positive", "query": "核算流水", "as_of": "2026-11-30", "topic": "核算",
             "retrieval": "lexical", "rerank": "local", "candidate_limit": 3, "score_threshold": 0,
             "metadata_filters": {"filename": "gold"}, "expect": {"logical": ["gold.txt"]}},
            {"id": "vector", "query": "unknown", "as_of": "2026-11-30", "retrieval": "vector", "expect": {"no_hits": True}},
        ]}), encoding="utf-8")
        with patch.object(evaluation, "open_store", return_value=(self.kb, self.owner)):
            report = evaluation.run(self.f.root, cases, progress=False, limit=2)
            self.assertEqual((report["totals"]["passed"], report["totals"]["blocked"]), (1, 1))
            self.assertEqual(report["metrics"]["no_hit_cases"], 0)
            self.assertEqual(report["metrics"]["precision_at_k"], .5)
            self.assertEqual(report["metrics"]["citation_integrity"], 1.)
            self.assertGreater(report["metrics"]["p95_ms"], 0)
            original = self.kb.search

            def changed(*args, **kwargs):
                response = original(*args, **kwargs)
                for hit in response["results"]:
                    hit["text"] = "tampered"
                return response

            with patch.object(self.kb, "search", side_effect=changed):
                invalid = evaluation.run(self.f.root, cases, progress=False, limit=2)
            self.assertEqual(invalid["verdict"], "unsafe")
            self.assertEqual(invalid["metrics"]["citation_integrity"], 0.)
            self.assertEqual(len(invalid["gates"]["invalid_citations"]), 1)

    def test_same_domain_or_keyword_cannot_substitute_for_an_annotated_slot(self):
        rows = [{"logical": slot} for slot in ("研报/错", "研报/对", "研报/对")]
        scores = evaluation._ranking(rows, {"logical": ["研报/对", "研报/次"], "domains": ["研报"]}, 3)
        self.assertEqual((scores["mrr"], scores["precision_at_k"]), (.5, 1 / 3))
        self.assertAlmostEqual(scores["ndcg_at_k"], .38685, places=5)

    def test_disabled_corpus_cannot_pass_a_negative_evaluation(self):
        doc = self.add("held", "样本不参与召回")
        self.kb.document_action(self.owner, [doc], "disable")
        inventory = evaluation._corpus(self.kb, self.owner)
        self.assertEqual(inventory["held.txt"]["status"], "disabled")
        case = evaluation._case(1, {"id":"none","query":"核对","expect":{"no_hits":True}}, "2026-11-30")
        self.assertEqual(evaluation._resolution(case, inventory)[0]["status"], "no_searchable_documents")
