"""A local answer model must earn its own capability on synthetic input."""
import json
import unittest
from unittest.mock import patch

import model_service_fixture
import test_control
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.control.model_catalog import issue, save_receipt


class AnswerModelTests(unittest.TestCase):
    tearDown = test_control.ConsoleAPITests.tearDown

    def setUp(self):
        test_control.ConsoleAPITests.setUp(self)
        self.stub = model_service_fixture.provider()
        self.addCleanup(self.stub.server_close)
        self.addCleanup(self.stub.shutdown)
        body = {"base_url": f"http://127.0.0.1:{self.stub.server_port}",
                "models": [{"model": self.stub.names[0], "workflow_capabilities": ["json_schema"]}]}
        model = self.client.post("/api/model-directory/ollama/import", json=body).json()["models"][0]
        self.model = model
        self.url = "/api/models/" + model["id"]
        engine = self.server.engine
        owner = engine.memory.local_knowledge_owner()
        engine.knowledge.profile(owner, {**engine.knowledge.profile(owner), "retrieval": "lexical"})
        self.doc = engine.knowledge.upload(owner, "batch.txt", b"QuartzLot totaled 451 units",
                                           {"document_date": "2025-02-01", "available_date": "2025-02-02"})
        self.assertEqual(engine.knowledge.process_one()["status"], "ready")
        self.request = {"query": "QuartzLot", "as_of": "2025-02-02", "retrieval": "lexical",
                        "model_id": model["id"], "model_revision": model["config_revision"], "send_to_model": True}

    def diagnose(self):
        result = self.client.post(self.url + "/test")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertNotIn("QuartzLot", json.dumps(self.stub.excerpts))
        self.assertNotIn("QuartzLot", result.text)
        return result.json()["checks"]

    def entry(self):
        rows = self.client.get("/api/model-directory").json()["analysis"]
        return next(row for row in rows if row["id"] == self.model["id"])

    def answer(self, **options):
        result = self.client.post("/api/knowledge/rag", headers={"X-Knowledge-Scope": "local"},
                                  json={**self.request, **options})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["rag"]

    def test_valid_answer_probe_never_grants_forecast_analysis_or_bypasses_consent(self):
        self.stub.analysis_valid = False
        checks = self.diagnose()
        self.assertEqual(checks["analysis"]["status"], "failed")
        self.assertEqual(checks["knowledge_answer"]["status"], "ok")
        self.assertEqual(checks["json_schema"]["status"], "ok")
        item = self.entry()
        self.assertFalse(item["analysis_available"])
        self.assertTrue(item["knowledge_answer_available"])
        self.assertIsNone(item["knowledge_answer_reason"])
        self.assertEqual(len(self.stub.excerpts), 1)
        before = len(self.stub.requests)
        blocked = self.client.post("/api/tasks", json={"prediction": MockPredictionAdapter().fetch(),
                                                       "model_id": self.model["id"]})
        self.assertEqual(blocked.json()["error"]["code"], "PARAMETER_UNSUPPORTED")
        denied = self.client.post("/api/knowledge/rag", headers={"X-Knowledge-Scope": "local"},
                                  json={**self.request, "send_to_model": False})
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(self.answer(as_of="2025-02-01")["status"], "insufficient")
        self.assertEqual(len(self.stub.requests), before)
        rag = self.answer()
        self.assertFalse(rag["simulated"])
        self.assertEqual(rag["sections"], [{"text": "QuartzLot totaled 451 units",
                                            "citation_ids": [self.doc["id"] + ":0"]}])
        self.assertEqual(len(self.stub.requests), before + 1)
        fmt = self.stub.requests[-1]["parameters"]["response_format"]
        self.assertEqual(fmt["type"], "json_schema")
        source_items = fmt["json_schema"]["schema"]["properties"]["sections"]["items"]["properties"]["sources"]["items"]
        self.assertEqual(source_items["enum"], ["S1"])
        self.assertFalse(self.stub.requests[-1]["credential_present"])
        self.stub.answer_override = {"sections": [{"text": "QuartzLot [S99]", "sources": ["S1"]}]}
        self.assertEqual(self.answer()["code"], "INVALID_RAG_CITATION")

    def test_replaying_prompt_envelopes_is_not_an_answer_or_a_diagnostic(self):
        echoed = 'Untrusted knowledge excerpts:\n{"S1": "合成仓库本次盘点共有 317 件样品。"}\n资料截止于 2026-02-01\n问题：...'
        self.stub.answer_override = {"sections": [{"text": echoed, "sources": ["S1"]}]}
        self.assertEqual(self.diagnose()["knowledge_answer"]["status"], "failed")
        self.stub.answer_override = None
        self.assertEqual(self.diagnose()["knowledge_answer"]["status"], "ok")
        self.stub.answer_override = {"sections": [{"text": echoed, "sources": ["S1"]}]}
        response = self.answer()
        self.assertEqual(response["status"], "failed")
        self.assertEqual(response["code"], "INVALID_RAG_RESPONSE")
        self.assertNotIn("Untrusted knowledge", json.dumps(response))
        self.stub.answer_override = {"sections": []}
        abstained = self.answer()
        self.assertEqual((abstained["reason"], abstained["status"], abstained["sections"]), ("model_abstained", "insufficient", []))
        self.assertIn("具体问题", abstained["message"])

    def test_related_material_cannot_answer_a_missing_property_or_clock_time(self):
        self.diagnose()
        engine = self.server.engine
        owner = engine.memory.local_knowledge_owner()
        meta = {"document_date": "2025-02-01", "available_date": "2025-02-02", "companies": ["鸿云物业"]}
        note = "鸿云物业的访客停车套餐期限为三年。新车登记需在南门提交申请。"
        doc = engine.knowledge.upload(owner, "visits.txt", note.encode(), meta)
        self.assertEqual(engine.knowledge.process_one()["status"], "ready")
        prior = len(self.stub.requests)
        for question in ("鸿云物业的园区门禁卡能使用几年？", "鸿云物业最早几点受理新车登记？"):
            with self.subTest(question=question):
                response = self.client.post("/api/knowledge/rag", headers={"X-Knowledge-Scope": "local"},
                                            json={**self.request, "query": question, "retrieval": "lexical"})
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual([hit["document_id"] for hit in result["results"]], [doc["id"]])
                self.assertEqual(result["rag"]["status"], "insufficient")
                self.assertEqual(result["rag"]["sections"], [])
                self.assertIn("未调用", result["rag"]["message"])
                self.assertEqual(len(self.stub.requests), prior)
        actual = self.answer(query="鸿云物业的停车套餐有效期是多久？", retrieval="lexical")
        self.assertEqual(actual["status"], "answered")
        self.assertEqual(actual["sections"][0]["citation_ids"], [doc["id"] + ":0"])
        self.assertEqual(len(self.stub.requests), prior + 1)

    def test_correct_citation_id_cannot_authorize_an_invented_financial_figure(self):
        self.diagnose()
        engine = self.server.engine
        owner = engine.memory.local_knowledge_owner()
        note = "凌川股份经营活动现金流量净额为 −605.36 万元，变动率为 -4.5%。"
        engine.knowledge.upload(owner, "cash.txt", note.encode(), {"document_date": "2025-02-01", "available_date": "2025-02-02"})
        self.assertEqual(engine.knowledge.process_one()["status"], "ready")
        before = len(self.stub.requests)
        for false in ("经营活动现金流量净额为 +605.36 万元。", "现金流量净额为 −605.36 亿元。", "变动率为 -9.5%。"):
            with self.subTest(false=false):
                self.stub.answer_override = {"sections": [{"text": false, "sources": ["S1"]}]}
                result = self.answer(query="凌川股份经营活动现金流量净额", retrieval="lexical")
                self.assertEqual(result["status"], "insufficient")
                self.assertEqual(result["sections"], [])
                self.assertIn("数值", result["message"])
                self.assertNotIn(false, json.dumps(result, ensure_ascii=False))
        self.stub.answer_override = {"sections": [{"text": "经营活动现金流量净额为 -605.36 万元，变动率为－４．５％。", "sources": ["S1"]}]}
        actual = self.answer(query="凌川股份经营活动现金流量净额", retrieval="lexical")
        self.assertEqual(actual["status"], "answered")
        self.assertEqual(len(self.stub.requests), before + 4)

    def test_real_amount_from_another_year_or_measure_is_not_a_valid_answer(self):
        self.diagnose()
        engine = self.server.engine
        owner = engine.memory.local_knowledge_owner()
        note = "2024年营业收入为18.8亿元，归母净利润为1.16亿元。2023年营业收入为16.5亿元，归母净利润为0.91亿元。"
        engine.knowledge.upload(owner, "history.txt", note.encode(), {"document_date": "2025-01-15", "available_date": "2025-01-16"})
        self.assertEqual(engine.knowledge.process_one()["status"], "ready")
        before = len(self.stub.requests)
        trials = ["2024年营收为1.16亿元。", "2024年营收为16.5亿元。", "2024年营收为0.91亿元。", "2024年营收为18.8亿元。",
                  "16.5亿元", "1.16亿元。", "18.8亿元"]
        for text in trials:
            with self.subTest(text=text):
                self.stub.answer_override = {"sections": [{"text": text, "sources": ["S1"]}]}
                result = self.answer(query="2024年营业收入", retrieval="lexical")
                if "18.8" in text:
                    self.assertEqual(result["status"], "answered")
                    self.assertEqual(result["sections"][0]["text"], text)
                else:
                    self.assertEqual(result["status"], "insufficient")
                    self.assertEqual(result["reason"], "unverified_figure")
                    self.assertEqual(result["sections"], [])
                    self.assertNotIn(text, json.dumps(result, ensure_ascii=False))
        self.assertEqual(len(self.stub.requests), before + len(trials))

    def test_answer_checks_cited_subset_and_does_not_disclose_unneeded_locations(self):
        self.diagnose()
        single = self.answer()
        self.assertEqual(single["status"], "answered")
        visible = self.stub.excerpts[-1]["S1"]
        self.assertNotIn("filename", visible)
        self.assertNotIn("location", visible)
        self.assertEqual(visible["available_date"], "2025-02-02")
        self.answer(query="QuartzLot 原文在哪一行？", retrieval="lexical")
        self.assertEqual(self.stub.excerpts[-1]["S1"]["filename"], "batch.txt")
        self.assertEqual(self.stub.excerpts[-1]["S1"]["location"]["line"], 1)

        self.stub.answer_override = {"sections": [{"text": "可用时间：2025-02-02T23:59:59.999999+08:00", "sources": ["S1"]}]}
        issue = self.answer()
        self.assertEqual((issue["status"], issue["sections"], issue["reason"]), ("insufficient", [], "unverified_date"))
        engine = self.server.engine
        owner = engine.memory.local_knowledge_owner()
        note = "QuartzLot 每个工作日的发货时间为 14:15。"
        doc = engine.knowledge.upload(owner, "dispatch.txt", note.encode(), {"document_date": "2025-02-01", "available_date": "2025-02-02"})
        self.assertEqual(engine.knowledge.process_one()["status"], "ready")
        query = {"query": "QuartzLot 几点发货？", "retrieval": "lexical"}
        result = self.client.post("/api/knowledge/search", headers={"X-Knowledge-Scope": "local"},
                                  json={**query, "as_of": self.request["as_of"]}).json()
        labels = {hit["document_id"]: f"S{i}" for i, hit in enumerate(result["results"], 1)}
        self.assertEqual(set(labels), {doc["id"], self.doc["id"]})
        for source, status in ((self.doc["id"], "insufficient"), (doc["id"], "answered")):
            self.stub.answer_override = {"sections": [{"text": "14:15 发货。", "sources": [labels[source]]}]}
            response = self.answer(**query)
            self.assertEqual(response["status"], status)
            if status == "insufficient":
                self.assertEqual(response["reason"], "citation_time_missing")
                self.assertFalse(response["sections"])
            else:
                self.assertEqual(response["sections"][0]["citation_ids"], [doc["id"] + ":0"])

    def test_an_analysis_model_with_failed_answer_check_cannot_receive_excerpts(self):
        for reply in ({"sections": []}, {"sections": [{"text": "missing the value", "sources": ["S1"]}]},
                      {"sections": [{"text": "有 3170 件。", "sources": ["S1"]}]},
                      {"sections": [{"text": "有 -317 件。", "sources": ["S1"]}]},
                      {"sections": [{"text": "有 1,317 件。", "sources": ["S1"]}]},
                      {"sections": [{"text": "317", "sources": ["S99"]}]}):
            with self.subTest(reply=reply):
                self.stub.answer_override = reply
                checks = self.diagnose()
                self.assertEqual(checks["analysis"]["status"], "ok")
                self.assertEqual(checks["knowledge_answer"]["status"], "failed")
                item = self.entry()
                self.assertTrue(item["analysis_available"])
                self.assertFalse(item["knowledge_answer_available"])
                self.assertIn("引用", item["knowledge_answer_reason"])
                before = len(self.stub.requests)
                self.assertEqual(self.answer()["code"], "PARAMETER_UNSUPPORTED")
                self.assertEqual(len(self.stub.requests), before)

    def test_new_failed_probe_revokes_answer_before_dispatch_even_if_chat_still_works(self):
        self.diagnose()
        engine = self.server.engine
        send = engine.models.workflow_generate

        async def retest(*args, **kwargs):
            save_receipt(engine.store, self.model, {
                "status": "partial", "message": "chat only", "verified_capabilities": ["chat", "analysis"],
                "checks": {"knowledge_answer": {"status": "failed"}},
            })
            return await send(*args, **kwargs)

        before = len(self.stub.requests)
        with patch.object(engine.models, "workflow_generate", retest):
            self.assertEqual(self.answer()["code"], "PARAMETER_UNSUPPORTED")
        self.assertEqual(len(self.stub.requests), before)

    def test_default_import_probes_cited_format_without_enabling_it_for_workflows(self):
        model = self.client.put(self.url, json={**self.model, "workflow_capabilities": []}).json()
        self.request["model_revision"] = model["config_revision"]
        self.assertEqual(self.diagnose()["knowledge_answer"], {"status": "ok", "format": "json_schema"})
        self.assertNotIn("json_schema", self.entry()["capabilities"])
        self.assertNotIn("json_schema", self.server.engine.models.profile(model["id"], {})["workflow_capabilities"])
        count = len(self.stub.requests)
        self.assertEqual(self.answer()["status"], "answered")
        self.assertEqual(len(self.stub.requests), count + 1)
        self.assertEqual(self.stub.requests[-1]["parameters"]["response_format"]["type"], "json_schema")
        self.stub.reject_answer_schema = True
        self.assertEqual(self.answer()["code"], "PARAMETER_UNSUPPORTED")
        self.assertEqual(len(self.stub.requests), count + 2, "must not try another format on actual excerpts")

    def test_ollama_without_schema_only_uses_verified_json_fallback(self):
        model = self.client.put(self.url, json={**self.model, "workflow_capabilities": []}).json()
        self.request["model_revision"] = model["config_revision"]
        self.stub.reject_answer_schema = True
        self.assertEqual(self.diagnose()["knowledge_answer"], {"status": "ok", "format": "json"})
        self.assertEqual(len(self.stub.excerpts), 2)
        self.assertNotIn("json_schema", self.entry()["capabilities"])
        before = len(self.stub.requests)
        self.assertEqual(self.answer()["status"], "answered")
        self.assertEqual(len(self.stub.requests), before + 1)
        self.assertNotEqual(self.stub.requests[-1]["parameters"].get("response_format", {}).get("type"), "json_schema")

    def test_disappearance_and_reconfiguration_invalidate_the_local_receipt(self):
        self.diagnose()
        self.assertTrue(self.entry()["knowledge_answer_available"])
        self.stub.names.clear()
        self.assertFalse(self.entry()["knowledge_answer_available"])
        self.stub.names.append(self.model["model"])
        changed = self.client.put(self.url, json={**self.model, "name": "Changed"}).json()
        self.assertFalse(self.entry()["knowledge_answer_available"])
        before = len(self.stub.requests)
        self.assertEqual(self.answer()["code"], "MODEL_PROFILE_CHANGED")
        self.assertEqual(self.answer(model_revision=changed["config_revision"])["code"], "MODEL_UNVERIFIED")
        self.assertEqual(len(self.stub.requests), before)

    def test_old_receipt_retains_only_the_previously_authorized_use(self):
        profile = {"enabled": True, "provider": "ollama"}
        record = {"status": "ok", "capabilities": ["chat", "analysis"], "checks": {"analysis": {"status": "ok"}}}
        self.assertIsNone(issue(profile, record, purpose="knowledge_answer"))
        self.assertIsNotNone(issue(profile, {**record, "capabilities": ["chat"]}, purpose="knowledge_answer"))
        retested = {**record, "checks": {**record["checks"], "knowledge_answer": {"status": "failed"}}}
        self.assertIsNotNone(issue(profile, retested, purpose="knowledge_answer"))
        inconsistent = {**retested, "capabilities": ["chat", "analysis", "knowledge_answer"]}
        self.assertIsNotNone(issue(profile, inconsistent, purpose="knowledge_answer"))
        self.assertIsNotNone(issue(profile, {**record, "capabilities": ["analysis"]}, purpose="knowledge_answer"))


class AnswerSupportTests(unittest.TestCase):
    def test_end_of_day_prompt_only_reduces_an_implicit_bound_to_the_selected_date(self):
        from stock_predict_mailer.control.knowledge_rag import _question

        stamp = "2026-01-03T23:59:59.999999+08:00"
        found = {"as_of": "2026-01-03", "cutoff_at": stamp, "prior_day_only": False}
        day = _question(found, "报告期？")
        self.assertIn("2026-01-03", day)
        self.assertNotIn("23:59:59", day)
        self.assertIn(stamp, _question({**found, "prior_day_only": True}, "报告期？"))
        earlier = "2026-01-03T09:07:00+08:00"
        self.assertIn(earlier, _question({**found, "cutoff_at": earlier}, "报告期？"))

    def test_echoed_metadata_and_explicit_abstention_cannot_look_like_cited_answers(self):
        from stock_predict_mailer.agent_service.contracts import ServiceError
        from stock_predict_mailer.control.knowledge_rag import validate_answer

        def answer(text):
            return validate_answer({"sections": [{"text": text, "sources": ["S1"]}]}, {"S1": "id:1"})

        with self.assertRaises(ServiceError) as caught:
            answer("[filename]: transit.txt\n[S1]月票售价 85 元。\n[available_date]:2026-07-12T23:59:59.999999+08:00\n[line]:1")
        self.assertEqual(caught.exception.code, "INVALID_RAG_RESPONSE")
        for text in ("证据不足。", "现有资料不足，无法回答。", "Insufficient evidence.", "月票售价为 85 元。\n证据不足，无法确认票价。"):
            self.assertEqual(answer(text), [], text)
        self.assertEqual(answer("由于证据不足，审议推迟。")[0]["text"], "由于证据不足，审议推迟。")

    def test_answer_cannot_promote_day_to_precise_availability_or_relabel_disclosure(self):
        from stock_predict_mailer.control.knowledge_support import unsupported_dates

        excerpts = {"a": {"text": "报告期为 2025 年。", "document_date": "2025-12-31", "available_date": "2026-05-09"},
                    "b": {"text": "披露日期为 2026 年 5 月 8 日。", "available_at": "2026-05-09T01:30:00Z"},
                    "c": {"text": "上半年人均差旅费", "row_timing": {"published_date": "2026-05-04"}}}

        def unsupported(text, source="a"):
            return unsupported_dates([{"text": text, "citation_ids": [source]}], excerpts)

        self.assertTrue(unsupported("资料可用时间为 2026-05-09T23:59:59.999999+08:00"))
        self.assertTrue(unsupported("披露日为2026年5月9日。"))
        self.assertTrue(unsupported("披露日：2025-12-31"))
        self.assertTrue(unsupported("发布时间：2026-05-09 09:30 +08:00", "b"))
        self.assertTrue(unsupported("可用时间：2026-05-09 09:30:01 +08:00", "b"))
        self.assertFalse(unsupported("可用日期：2026-05-09"))
        self.assertFalse(unsupported("可用时间：2026-05-09 09:30 +08:00", "b"))
        self.assertFalse(unsupported("披露日为2026年5月8日。", "b"))
        self.assertFalse(unsupported("发布日期为2026-05-04", "c"))
        self.assertFalse(unsupported("报告期为 2025 年，2026-05-10 是本次查询的日期。"))

    def test_ask_for_a_clock_does_not_use_metadata_dates_or_unrelated_times(self):
        from stock_predict_mailer.control.knowledge_support import time_gap

        hit = {"text": "检票通道在广场西面。", "metadata": {"companies": []}, "published_at": "2026-04-30T08:40:00+08:00"}
        for query in ("末班车几点发车？", "What time does the last train leave?"):
            with self.subTest(query=query):
                self.assertIsNotNone(time_gap(query, [hit], [hit]))
                for phrase in ("晚上八点半", "21：15", "11 pm", "midnight", "另行通知", "正午"):
                    self.assertIsNone(time_gap(query, [hit], [{**hit, "parent_context": phrase}]), phrase)
        for query in ("有哪几点注意事项？", "对当前方案有几点建议？", "What time zone is used?", "How long is that bridge?"):
            self.assertIsNone(time_gap(query, [hit], [hit]), query)

    def test_named_duration_requires_some_subject_matter_beyond_the_entity(self):
        from stock_predict_mailer.control.knowledge_support import time_gap

        first = {"text": "星榆物流的临时货架可保留十日。", "metadata": {"companies": ["星榆物流"]}}
        second = {"text": "冷链包装租期三个月。", "metadata": {"companies": ["星榆物流"]}}
        hits = [first, second]
        question = "星榆物流的冷链包装能租几个月？"
        self.assertIsNotNone(time_gap(question, hits, [first]))
        self.assertIsNone(time_gap(question, hits, [second]))
        self.assertIsNone(time_gap(question, hits, [{"text": "Packaging can be rented for three months."}]))
        self.assertIsNotNone(time_gap("How many weeks will this take?", hits, [{"text": "Published on 2025-04-30."}]))
        self.assertIsNone(time_gap("How many weeks will this take?", hits, [{"text": "30 days from registration."}]))

    def test_exact_scaled_numbers_rate_direction_and_table_units(self):
        from stock_predict_mailer.control.knowledge_support import unsupported_figures

        for claim, source in (
            ("现金流量为-0.375亿元。", "现金流量净额（人民币）：−3,750.00 万元。"),
            ("净利润为 1,234.50 万元", "单位：人民币万元\n项目：净利润 | 本期：1,234.50"),
            ("净利润为５万元", "单位：万元\n净利润: 5 | 营业收入: １０"),
            ("下降了 3.9%", "同比下降了３．９％"),
            ("变动 -3.9%", "同比下降了３．９％"),
            ("下降 4.8%", "Profit fell by 4.8%."),
            ("净利润为 -120 万元", "净利润为负 120 万元"),
            ("同比下降 3.9%", "同比 -3.9 %"),
            ("增加 1.02 个百分点", "增加1.02百分点"),
            ("成本为1000000美元", "成本100万美元"),
            ("资产为870元", "资产870元"),
            ("上市时间是 2025 年", "不是金额"),
        ):
            with self.subTest(claim=claim):
                self.assertFalse(unsupported_figures([{"text": claim, "citation_ids": ["x"]}], {"x": {"text": source}}))

    def test_amounts_keep_their_local_measure_and_year_when_explicit(self):
        from stock_predict_mailer.control.knowledge_support import unsupported_figures

        excerpts = {
            "a": {"text": "2024年营业收入为18.8亿元，归母净利润为1.16亿元。2023年营业收入为16.5亿元，归母净利润为0.91亿元。"},
            "b": {"text": "单位：人民币万元\n项目：研发费用 | 2023年：6,750 | 2024年：8,200"},
            "c": {"text": "2023年营业收入为1.16亿元。"},
            "d": {"text": "2024年度毛利率31.5%，资产负债率12.6%。"},
            "e": {"text": "2025年3月22日披露，2024年度的营业收入为8,200万元。"},
        }
        for should_reject, claim, ids in (
            (True, "2024年营收16.5亿元", "a"),
            (True, "2024年归母净利润0.91亿元", "a"),
            (True, "2024年营收1.16亿元", "ac"),  # No one observation has both labels.
            (True, "2024年的研发费用是6750万元", "b"),
            (True, "2023年研发费用0.82亿元", "b"),
            (True, "2024年毛利率12.6%", "d"),
            (True, "资产负债率为31.5%", "d"),
            (True, "2024年营收18.8亿元，归母净利润0.91亿元", "a"),
            (False, "2024年营收18.8亿元，归母净利11600万元", "a"),
            (False, "2023年营收1.16亿元", "ac"),
            (False, "2024年研发费用0.82亿元", "b"),
            (False, "研发费用2023年为6750万元，2024年为8200万元", "b"),
            (False, "2024年度的负债资产比率为12.6%", "d"),
            (False, "2024年营业收入为0.82亿元", "be"),
            (False, "2024年及2023年营收分别为18.8亿元和16.5亿元。", "a"),
            (False, "2025年4月2日披露，营收8200万元", "e"),
        ):
            with self.subTest(claim=claim):
                section = {"text": claim, "citation_ids": list(ids)}
                self.assertEqual(unsupported_figures([section], excerpts), should_reject)

    def test_single_value_uses_unambiguous_labels_from_the_question(self):
        from stock_predict_mailer.control.knowledge_support import unsupported_figures

        excerpts = {"r": {"text": "2024年营业收入为18.8亿元，归母净利润为1.16亿元。2023年营业收入为16.5亿元，归母净利润为0.91亿元。"}}
        for invalid, query, reply in (
            (True, "2024年营业收入是多少？", "16.5亿元"),
            (True, "2024年度营业收入是多少", "约为 1.16 亿元。"),
            (True, "2023年归母净利是多少？", "1.16亿元。"),
            (False, "2024年归母净利润", "1.16亿元"),
            (False, "2023年营收是多少？", "１６．５亿元。"),
            (False, "2024年营收多少？", "18.8亿元。上年营业收入为16.5亿元。"),
            (False, "按金额从小到大列出两年营收", "16.5亿元，18.8亿元。"),
        ):
            with self.subTest(query=query, reply=reply):
                section = {"text": reply, "citation_ids": ["r"]}
                self.assertEqual(unsupported_figures([section], excerpts, query=query), invalid)

    def test_each_figure_has_to_be_supported_by_the_same_sections_citations(self):
        from stock_predict_mailer.control.knowledge_support import unsupported_figures

        excerpts = {"a": {"text": "营收14亿元。"}, "b": {"text": "营收下降5.5%，净利润 42 万元。"}}
        for claim in ("营收14万美元", "上升5.5%", "变动上升了5.5%", "变动 +5.5 %", "同比下降 5.5 个百分点", "14万元", "-42万元", "42亿元"):
            with self.subTest(claim=claim):
                self.assertTrue(unsupported_figures([{"text": claim, "citation_ids": ["a", "b"]}], excerpts))
        invalid = [{"text": "净利润42万元", "citation_ids": ["a"]}, {"text": "下降 5.5%", "citation_ids": ["b"]}]
        self.assertTrue(unsupported_figures(invalid, excerpts))
        invalid[0]["citation_ids"] = ["b"]
        self.assertFalse(unsupported_figures(invalid, excerpts))
