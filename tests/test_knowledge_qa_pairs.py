"""Investor questions and answers must stay attributable to the right source."""
from unittest import TestCase
from unittest.mock import patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.private_knowledge.parsing import clean, parse
from test_private_knowledge import META, Fixture


class QuestionAnswerTests(TestCase):
    def setUp(self):
        self.f = Fixture()
        self.addCleanup(self.f.close)
        self.kb, self.owner = self.f.kb, self.f.owner

    def parts(self, source, name="qa.txt", **options):
        return clean(parse(name, source.encode()), 400, {"mode": "qa", **options})["chunks"]

    def test_only_adjacent_pairs_are_joined_and_every_answer_has_its_own_location(self):
        sample = ("# 投资者交流\n问1：采购账期？\n答1：四十天。\nQuestion 2: Operating margin?\nAnswer 2: 18.4%.\n"
                  "投资者提问：项目什么时候开工？\n公司回复：暂未确定。\n提问：供应商？\n\n回复：未配对。\n"
                  "Q3: Unconfirmed figures?\nA4: Different record.\n下一段。")
        items = self.parts(sample, "qa.md")
        matched = [item for item in items if item.get("qa", {}).get("answer")]
        self.assertEqual([item["qa"]["answer"] for item in matched], [{"line": n} for n in (3, 5, 7)])
        self.assertEqual(matched[0]["text"], "问1：采购账期？\n答1：四十天。")
        self.assertEqual(matched[1]["location"]["line"], 4)
        self.assertIn("18.4%", matched[1]["original"])
        self.assertEqual(len([x for x in items if x.get("question_only")]), 2)
        self.assertFalse(any("下一段" in x["text"] and "Different" in x["text"] for x in items))

    def test_no_cross_section_page_or_table_pairing_and_redaction(self):
        items = self.parts("问：财务邮箱？\n答：audit@example.invalid\n问：产能？\n## 新公司\n答：暂无。", "qa.md", remove_contacts=True)
        self.assertNotIn("@", items[0]["text"])
        self.assertIn("@", items[0]["original"])
        self.assertTrue(items[1]["question_only"])
        self.assertEqual(len(self.parts("列,内容\n问：产量,单位\n答：100,吨", "qa.csv")), 2)
        pages = [{"original": text, "location": {"page": n, "paragraph": 1}, "fields": {}}
                 for n, text in enumerate(("Q: stock?", "A: 120"), 1)]
        self.assertEqual(len(clean({"pieces": pages, "warnings": []}, 400, {"mode": "qa"})["chunks"]), 2)

    def test_preview_publication_recall_and_unknown_questions_cannot_be_used_as_evidence(self):
        data = "问：未答指标 NoAnswerMarker\n问：不同问题 MarginSignal？\n答：利润率为 18.4%。"
        options = {"mode": "qa"}
        preview = self.parts(data)
        warnings = clean(parse("qa.txt", data.encode()), 400, options)["warnings"]
        self.assertIn("第 1 行的提问没有匹配到相邻回答", " ".join(warnings))
        doc = self.kb.upload(self.owner, "qa.txt", data.encode(), META, chunk_size=400, segmentation=options)
        self.assertEqual(self.kb.process_one()["status"], "ready")
        stored = self.kb.document(self.owner, doc["id"], detail=True)["chunks"]
        self.assertEqual([c["text"] for c in preview], [c["text"] for c in stored])
        self.assertEqual(len(stored), 2)
        found = self.kb.search(self.owner, "MarginSignal", preset="general", retrieval="lexical")
        hit = found["results"][0]
        self.assertIn("18.4%", hit["text"])
        self.assertEqual(hit["metadata"]["qa"]["answer"], {"line": 3})
        self.kb.check_hit(self.owner, hit, as_of=found["as_of"])
        with patch.object(self.kb.adapter, "embed", side_effect=AssertionError):
            self.assertFalse(self.kb.search(self.owner, "NoAnswerMarker", retrieval="lexical")["results"])
        with self.assertRaises(ServiceError):
            self.kb.citation(self.owner, doc["id"] + ":0", as_of=found["as_of"])
        with self.assertRaises(ServiceError):
            self.kb.revise(self.owner, doc["id"], {"action": "split", "index": 1, "offset": 4})

    def test_long_answer_keeps_question_context_and_filing_date_across_windows(self):
        data = "Q: DeliveryMargin?\nA: 可用日期：2035-04-20\n"
        data = data.strip() + " " + "每月交付计划需经复核。" * 70 + "FutureTail"
        items = self.parts(data)
        self.assertGreater(len(items), 1)
        self.assertTrue(all(item["qa"]["answer"] == {"line": 2} for item in items))
        self.assertIn("DeliveryMargin", items[-1]["heading"])
        self.assertEqual(items[-1]["location"]["line"], 2)
        doc = self.kb.upload(self.owner, "qa.txt", data.encode(), META, chunk_size=400, segmentation={"mode": "qa"})
        self.assertEqual(self.kb.process_one()["id"], doc["id"])
        self.assertFalse(self.kb.search(self.owner, "FutureTail", as_of="2025-01-31", retrieval="lexical")["results"])
        # The document itself is already available. Its answer has a later disclosure.
        self.assertFalse(self.kb.search(self.owner, "FutureTail", as_of="2035-04-19", retrieval="lexical")["results"])
        current = self.kb.search(self.owner, "FutureTail", as_of="2035-04-20", retrieval="lexical")["results"]
        self.assertEqual(len(current), 1)
        self.assertIn("FutureTail", current[0]["text"])
        self.assertEqual(current[0]["metadata"]["row_timing"]["available_date"], "2035-04-20")
