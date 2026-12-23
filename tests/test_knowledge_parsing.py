"""Bounded parser regression probes, all input is synthetic."""

import importlib.util
import io
import json
import unittest
import zipfile
from datetime import datetime
from unittest.mock import Mock, patch

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.private_knowledge.availability import row_metadata, visible_row
from stock_predict_mailer.private_knowledge.parsing import clean, estimated_tokens, parse, pdf_blocks, segment_options
from stock_predict_mailer.private_knowledge.sources import SourceAdapter, segment_preview
from test_knowledge_import import ImportFixture
from test_private_knowledge import Fixture


def prepare(name, data, mode="general", **opts):
    raw = data.encode() if isinstance(data, str) else data
    return clean(parse(name, raw), 400, segment_options(400, {"mode": mode, **opts}))["chunks"]


def visible(chunk, when):
    return visible_row(row_metadata(chunk), when, None, False)


class ParserTests(unittest.TestCase):
    def test_distinct_heading_and_distinct_tables_dont_collapse(self):
        chunks = prepare("a.md", "# 甲股份\n净利润 12 亿元\n# 乙股份\n净利润 12 亿元\n净利润 12 亿元")
        data = [chunk for chunk in chunks if "净利润" in chunk["text"]]
        self.assertEqual([chunk["heading"] for chunk in data], ["甲股份", "乙股份"])
        self.assertEqual(data[1]["occurrences"], [{"line": 4}, {"line": 5}])
        tables = pdf_blocks("项目  本期\n净利润  240\n\n项目  上期\n营业额  350")
        self.assertEqual([t["rows"][0][1] for t in tables], ["本期", "上期"])

    def test_malformed_content(self):
        for filename, raw, code in [
            ("a.json", b'{"value":NaN}', "PARSE_INVALID"),
            ("a.csv", b'a,b\n1,"2\n', "PARSE_INVALID"),
            ("a.pdf", b"unreadable", "PARSE_INVALID"),
            ("a.docx", b"bad zip", "PARSE_INVALID"),
            ("a.txt", b"\xff", "UNSUPPORTED_ENCODING"),
            ("a.csv", b"a, a\n1,2", "REVIEW_REQUIRED"),
            ("a.txt", b" https://example.invalid ", "REVIEW_REQUIRED"),
        ]:
            with self.subTest(filename=filename, code=code):
                with self.assertRaises(ServiceError) as e:
                    segment_preview(filename, raw, 400, {"remove_contacts": True}, detailed=True)
                self.assertEqual(e.exception.code, code)

    def test_chinese_encoding_and_csv_header_guard(self):
        source = "可用日期 ,公司,净利润(万元)\n2026/04/20,合成甲,12.30"
        for charset in ("utf-8", "utf-16", "gb18030"):
            with self.subTest(charset=charset):
                row = prepare("a.csv", source.encode(charset))[0]
                self.assertFalse(visible(row, "2026-04-19"))
                self.assertTrue(visible(row, "2026-04-20"))
                self.assertEqual(row["fields"]["净利润(万元)"], "12.30")

    def test_contact_across_window_retrieval_and_parent(self):
        source = "# 风险 analyst@example.invalid\n" + "甲" * 390 + " https://example.invalid/path 乙" + "乙" * 80
        chunks = prepare("a.md", source, "parent_child", overlap=0, remove_contacts=True, parent_size=800)
        self.assertTrue(any("example.invalid" in row["original"] for row in chunks))
        for row in chunks:
            for key in ("text", "heading", "parent_context"):
                self.assertNotIn("example.invalid", row.get(key, ""))
                self.assertNotIn("https:", row.get(key, ""))

    def test_financial_mode_provenance(self):
        text = (
            "# 合成甲股份有限公司 2025年年度报告\n证券代码：600001.SH\n披露日期：2026-04-20\n"
            "## 一、主营业务\n金额单位：人民币万元\n|项目|本期|同比|\n|---|---|---|\n"
            "|营业收入|1,236.45|3.21%|\n|净利润|402.18|1.84%|"
        )
        rows = prepare("annual.md", text, "financial")
        first = next(c for c in rows if c["fields"].get("项目") == "营业收入")
        self.assertEqual(first["fields"]["本期"], "1,236.45")
        self.assertEqual(first["location"]["line"], 8)
        self.assertIn("万元", first["heading"])
        self.assertIn("合成甲", first["heading"])
        self.assertNotIn("净利润", first["text"])
        self.assertEqual(first["source_timing"][0], {"text": "披露日期：2026-04-20", "location": {"line": 3}})
        self.assertFalse(visible(first, "2026-04-19"))
        self.assertTrue(visible(first, "2026-04-20"))
        found = set()
        for c in rows:
            for hint in c.get("financial_hints", ()):
                self.assertEqual(c["text"][hint["start"] : hint["end"]], hint["text"])
                found.add(hint["kind"])
        self.assertTrue({"period", "report_type", "unit", "metric", "stock_code", "company", "published", "change"} <= found, found)

    def test_financial_nested_titles_are_not_separate_revenue_evidence(self):
        text = "# 星瀚科技 2024 年年度报告\n## 主要经营指标\n星瀚科技 2024 年营业收入为 28.65 亿元，同比增长 12.2%。经营活动现金流量净额为 4.10 亿元。"
        name, options = "年度报告.md", {"mode": "financial"}
        preview = segment_preview(name, text.encode(), 600, options, detailed=True)
        self.assertEqual(preview["chunks"], [text])
        for mode, count in (("general", 3), ("heading", 2), ("parent_child", 2)):
            with self.subTest(mode=mode):
                self.assertEqual(segment_preview(name, text.encode(), 600, {"mode": mode})["count"], count)
        first = preview["items"][0]
        self.assertEqual(first["original"], text)
        self.assertEqual(first["heading"], "星瀚科技 2024 年年度报告 › 主要经营指标")
        self.assertEqual(first["location"], {"line": 1, "extracted_text_offset": 0})
        hints = {hint["kind"]: text[hint["start"] : hint["end"]] for hint in first["financial_hints"]}
        self.assertEqual(hints["report_type"], "年度报告")
        self.assertEqual(hints["period"], "2024 年")
        self.assertEqual(hints["change"], "同比增长 12.2%")
        f = Fixture()
        self.addCleanup(f.close)
        receipt = f.kb.upload(f.owner, name, text.encode(), {"available_date": "2025-04-22"}, chunk_size=600, segmentation=options)
        self.assertEqual(f.kb.process_one()["status"], "ready")
        self.assertEqual([c["text"] for c in f.kb.document(f.owner, receipt["id"], True)["chunks"]], [text])
        hits = f.kb.search(f.owner, "星瀚科技 2024 年营业收入", retrieval="lexical", preset="general", as_of="2025-04-22")
        self.assertEqual([h["text"] for h in hits["results"]], [text])

    def test_financial_descendants_keep_their_own_section_and_issuer(self):
        text = (
            "# 甲公司 2024 年年度报告\n## 经营\n### 收入\n甲公司营业收入 123 万元。\n"
            "### 支出\n营业成本 45 万元。\n## 现金流\n经营现金流 67 万元。\n"
            "# 乙公司 2024 年年度报告\n## 经营\n### 收入\n乙公司营业收入 123 万元。"
        )
        rows = prepare("multi.md", text, "financial")
        self.assertEqual([c["location"]["line"] for c in rows], [1, 5, 7, 9])
        self.assertEqual(
            [c["heading"] for c in rows],
            [
                "甲公司 2024 年年度报告 › 经营 › 收入",
                "甲公司 2024 年年度报告 › 经营 › 支出",
                "甲公司 2024 年年度报告 › 现金流",
                "乙公司 2024 年年度报告 › 经营 › 收入",
            ],
        )
        self.assertEqual("\n".join(c["original"] for c in rows), text)
        self.assertNotIn("乙公司", str(rows[:3]))
        self.assertNotIn("甲公司", str(rows[3]))
        named = "# 甲公司 2024 年年度报告\n## 甲公司经营情况\n甲公司营业收入 123 万元。"
        self.assertEqual([c["text"] for c in prepare("named.md", named, "financial")], [named])

    def test_financial_titles_preserve_timing_and_offsets_on_continuations(self):
        body = "营业收入" + "附注" * 470
        text = "# 甲股份 2024 年年度报告\n## 经营\n披露日期：2025-04-22\n" + body
        rows = prepare("long.md", text, "financial", overlap=0)
        self.assertEqual("".join(c["original"] for c in rows), text)
        self.assertIn("营业收入", rows[0]["text"])
        for row in rows:
            self.assertEqual(row["heading"], "甲股份 2024 年年度报告 › 经营")
            self.assertEqual(row["source_timing"][0], {"text": "披露日期：2025-04-22", "location": {"line": 3}})
            self.assertFalse(visible(row, "2025-04-21"))
            self.assertTrue(visible(row, "2025-04-22"))
        self.assertEqual(rows[1]["location"], {"line": 4, "extracted_text_offset": 400 - text.index(body)})

    def test_financial_titles_never_absorb_tables_or_another_subject(self):
        text = (
            "# 甲股份 2024 年年度报告\n## 收入\n|项目|本期|\n|---|---|\n|营业收入|28.65|\n## 利润\n乙公司净利润 10 万元。\n## 另一章节\n## 再一章节\n本期说明。"
        )
        rows = prepare("data.md", text, "financial")
        row = next(c for c in rows if c["fields"])
        self.assertEqual(row["heading"], "甲股份 2024 年年度报告 › 收入")
        self.assertEqual(row["original"], "|营业收入|28.65|")
        self.assertEqual(row["location"], {"line": 5, "table_block": 1, "row": 2, "extracted_text_offset": 0})
        other = next(c for c in rows if "乙公司" in c["text"])
        self.assertEqual(other["text"], "乙公司净利润 10 万元。")
        self.assertNotIn("甲股份", other["heading"])
        self.assertEqual(rows[-1]["text"], "## 再一章节\n本期说明。")
        self.assertNotIn("另一章节", rows[-1]["heading"])

    def test_company_references_do_not_change_the_issuer_or_cross_filing_dates(self):
        text = (
            "# 甲股份 2024 年年度报告\n## 子公司情况\n本公司营业收入 100 万元。\n披露日期：2025-04-22\n"
            "# 乙股份 2024 年年度报告\n## 子公司情况\n本公司营业收入 100 万元。\n披露日期：2025-05-01"
        )
        first, second = prepare("report.md", text, "financial")
        self.assertEqual(first["heading"], "甲股份 2024 年年度报告 › 子公司情况")
        self.assertEqual(second["heading"], "乙股份 2024 年年度报告 › 子公司情况")
        self.assertTrue(visible(first, "2025-04-22"))
        self.assertFalse(visible(second, "2025-04-22"))
        self.assertTrue(visible(second, "2025-05-01"))

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "knowledge extra required")
    def test_pdf_layout_preserves_the_title_and_unit_above_a_statement(self):
        layout = "合成甲股份有限公司 2025年年度报告\n披露日期：2026年4月20日\n单位：万元\n项目    本期\n净利润    31.25"
        with patch("pypdf.PdfReader") as reader:
            book = reader.return_value
            book.is_encrypted = False
            page = book.pages[0]
            page.extract_text.return_value = layout
            book.pages = [page]
            rows = prepare("report.pdf", b"%PDF-test", "financial")
        row = rows[-1]
        self.assertEqual(row["fields"]["本期"], "31.25")
        self.assertIn("单位：万元", row["heading"])
        self.assertIn("合成甲", row["heading"])
        self.assertEqual(row["location"]["page"], 1)
        self.assertFalse(visible(row, "2026-04-19"))

    def test_adjacent_issuer_code_and_disclosure_stay_with_their_own_statement(self):
        def statement(company, code, year):
            return (
                f"{company}股份有限公司\n{year}年年度报告\n证券代码：{code}\n披露日期：{year + 1}年4月20日\n单位：万元\n|项目|本期|\n|---|---|\n|净利润|12.3|\n"
            )

        data = statement("甲", "600001", 2024) + statement("乙", "600002", 2025)
        rows = prepare("report.md", data, "financial")
        first, second = [item for item in rows if item["fields"]]
        self.assertIn("甲股份有限公司", first["heading"])
        self.assertIn("600001", first["heading"])
        self.assertIn("乙股份有限公司", second["heading"])
        self.assertIn("600002", second["heading"])
        self.assertNotIn("甲", second["heading"])
        self.assertTrue(visible(first, "2026-04-19"))
        self.assertFalse(visible(second, "2026-04-19"))
        self.assertFalse(visible(next(row for row in rows if "乙股份" in row["text"]), "2026-04-19"))

    def test_segmentation_never_bypasses_a_report_release(self):
        for mode in ("general", "heading", "parent_child", "financial"):
            for separator in ("\n", " "):
                with self.subTest(mode=mode, separator=separator):
                    text = "甲公司 2025年年度报告" + separator + "披露日期：2026年4月20日\n净利润为 12 万元"
                    text += "\n|项目|本期|\n|---|---|\n|营业收入|126.7|"
                    rows = prepare("report.md", text, mode)
                    self.assertEqual(rows[-1]["fields"]["本期"], "126.7")
                    self.assertFalse(any(visible(row, "2026-04-19") for row in rows))
                    self.assertTrue(all(visible(row, "2026-04-20") for row in rows))

    def test_release_in_a_short_filing_paragraph_applies_to_every_segment(self):
        prefix = "报告期为 2025 年 1 月 1 日至 12 月 31 日。"
        release = "披露日为 2026 年 4 月 20 日"
        text = f"# 甲公司 2025 年度报告\n{prefix}{release}。\n问：本期利润？\n答：31.25 万元。\n|项目|本期|\n|---|---|\n|净利润|31.25|"
        for mode in ("general", "heading", "parent_child", "financial", "qa"):
            with self.subTest(mode=mode):
                rows = prepare("report.md", text, mode)
                self.assertFalse(any(visible(c, "2026-04-19") for c in rows))
                self.assertTrue(all(visible(c, "2026-04-20") for c in rows))
                self.assertEqual(rows[-1]["fields"]["本期"], "31.25")
                source, = rows[-1]["source_timing"]
                self.assertEqual(source["text"].rstrip("。"), release)
                self.assertEqual(source["location"], {"line": 2, "extracted_text_offset": len(prefix)})
                if mode == "financial":
                    hints = [h for c in rows for h in c["financial_hints"] if h["kind"] == "published"]
                    self.assertEqual([h["text"] for h in hints], [release])

    def test_release_time_spacing_preserves_the_zone_and_does_not_invent_one(self):
        for stamp in ("公告时间为 2026 年 4 月 20 日 09:30:01+08:00", "披露时间：2026-04-20T01:30:01Z"):
            with self.subTest(stamp=stamp):
                rows = prepare("report.txt", f"甲公司 2025年年度报告\n{stamp}\n营业收入 7 万元")
                before = datetime.fromisoformat("2026-04-20T01:30:00Z")
                at = datetime.fromisoformat("2026-04-20T01:30:01Z")
                self.assertFalse(any(visible_row(row_metadata(c), "2026-04-20", before, True) for c in rows))
                self.assertTrue(all(visible_row(row_metadata(c), "2026-04-20", at, True) for c in rows))
        for stamp in ("披露时间为 2026 年 4 月 20 日 09:30", "公告日为 2026 年 2 月 30 日"):
            rows = prepare("report.txt", f"甲公司 2025年年度报告\n{stamp}\n营业收入 7 万元")
            self.assertFalse(any(visible(c, "2026-12-31") for c in rows))


    def test_filing_dates_with_print_layout_and_compound_headers(self):
        for stamp in ("披露日期：2026.04.20", "公告日期：20260420", "披露日期：２０２６－０４－２０",
                      "证券代码：600001.SH  披露日期：2026-04-20", "报告披露日：2026-04-20",
                      "资料可用日期：２０２６．４．２０", "本公告于20260420发布。"):
            with self.subTest(stamp=stamp):
                source = f"# 合成股份有限公司 2025 年年度报告\n{stamp}\n## 经营情况\n|项目|数值|\n|---|---|\n|收入|3.5|"
                rows = prepare("report.md", source, "financial")
                metric = next(row for row in rows if row["fields"])
                self.assertFalse(visible(metric, "2026-04-19"))
                self.assertTrue(visible(metric, "2026-04-20"))
                self.assertIn(metric["source_timing"][0]["text"], stamp)
        for column in ("资料可用日", "实际披露日期", "实际可用日", "报告披露日期", "公告发布日期"):
            for day in ("2026-04-20", "2026.4.20", "20260420"):
                with self.subTest(column=column, day=day):
                    row, = prepare("report.csv", f"{column},营业收入\n{day},35")
                    self.assertFalse(visible(row, "2026-04-19"))
                    self.assertTrue(visible(row, "2026-04-20"))
        for amount in ("营业收入 20260420 元", "20260420", "经销商编号：20260420",
                       "计划披露日：20260420", "预计 披露日期：2026.04.20", "预约公告日：2026-04-20"):
            rows = prepare("note.txt", f"甲公司 2025年年度报告\n{amount}\n净利润 4 万元")
            self.assertFalse(any(x.get("source_timing") for x in rows), amount)
            self.assertTrue(all(visible(row, "2026-04-19") for row in rows), amount)

    def test_precise_spaced_offset_and_invalid_compact_date(self):
        for stamp in ("2026-04-20T09:30:00 +08:00", "20260420 01:30:00 Z", "２０２６．４．２０ ０９：３０：００＋０８：００"):
            with self.subTest(stamp=stamp):
                rows = prepare("report.txt", f"甲公司 2025年年度报告\n资料可用时间：{stamp}\n净利润 4 万元")
                for row in rows:
                    for time, allowed in (("01:29:59.999999", False), ("01:30:00", True)):
                        cutoff = datetime.fromisoformat("2026-04-20T" + time + "Z")
                        self.assertEqual(visible_row(row_metadata(row), "2026-04-20", cutoff, True), allowed)
        for stamp in ("20260230", "20260420 09:30:01", "2026.04.20 09:30:01.0000009 +08:00"):
            rows = prepare("report.txt", f"资料可用时间：{stamp}\n净利润 4 万元")
            self.assertFalse(any(visible(row, "2026-12-31") for row in rows), stamp)

    def test_split_header_requires_adjacent_lines_in_one_document_and_page(self):
        from stock_predict_mailer.private_knowledge.financial import UnboundHeaders

        label = {"text": "公告日期：", "location": {"page": 1, "paragraph": 2}}
        value = {"text": "20260420", "location": {"page": 1, "paragraph": 3}}
        for order in ([(1, label), (2, value)], [(2, value), (1, label)]):
            before = UnboundHeaders("2026-04-19", None, False)
            after = UnboundHeaders("2026-04-20", None, False)
            self.assertEqual([before.visible("a", index, part) for index, part in order], [True, False])
            self.assertTrue(all(after.visible("a", index, part) for index, part in order))
        before = UnboundHeaders("2026-04-19", None, False)
        self.assertTrue(before.visible("a", 1, label))
        self.assertTrue(before.visible("b", 2, value))
        self.assertTrue(before.visible("a", 3, value))
        for location in ({"page": 2, "paragraph": 3}, {"page": 1, "paragraph": 4}):
            self.assertTrue(before.visible("a", 2, {**value, "location": location}))
        combined = {"text": "公告日期：\n20260420"}
        self.assertFalse(before.visible("a", 5, combined))
        self.assertTrue(before.visible("a", 6, {"text": "预约公告日期：\n20260420"}))
        self.assertTrue(before.visible("a", 7, {"text": "公告日期：\n项目编号\n20260420"}))
        self.assertTrue(visible({"fields": {"列1": "20260420"}}, "2026-04-19"))
        for text in ("计划披露日：\n20260420", "报告期：\n20260420", "披露日期：\n项目编号\n20260420"):
            rows = prepare("report.txt", text + "\n净利润 7 万元", "general")
            self.assertFalse(any(x.get("source_timing") for x in rows))

    def test_filing_label_on_an_adjacent_line_survives_reopen(self):
        source = "# 甲股份 2025年年度报告\n披露日期：\n2026-04-20\n## 经营概况\n|项目|本期|\n|---|---|\n|SplitDateMarker|31.25|"
        for mode in ("financial", "general", "parent_child"):
            with self.subTest(mode=mode):
                metric = next(row for row in prepare("report.md", source, mode) if row["fields"])
                self.assertFalse(visible(metric, "2026-04-19"))
                self.assertTrue(visible(metric, "2026-04-20"))
                stamp, = metric["source_timing"]
                self.assertEqual(stamp["text"], "披露日期：\n2026-04-20")
                self.assertEqual((stamp["location"]["line"], stamp["value_location"]["line"]), (2, 3))
        f = Fixture()
        self.addCleanup(f.close)
        did = f.ready("old.md", source.encode(), {"available_date": "2025-12-31"})
        for unbound in (False, True):
            if unbound:
                with f.kb.db() as db:
                    db.execute("UPDATE chunks SET body=json_remove(body,'$.source_timing') WHERE doc=?", (did,))
            before, after = [f.kb.search(f.owner, "SplitDateMarker", as_of=day, retrieval="lexical")["results"]
                             for day in ("2026-04-19", "2026-04-20")]
            self.assertEqual(before, [])
            self.assertEqual(len(after), 1)
            self.assertEqual(after[0]["document_id"], did)
            with self.assertRaises(ServiceError):
                f.kb.check_hit(f.owner, after[0], as_of="2026-04-19")
            f.kb.check_hit(f.owner, after[0], as_of="2026-04-20")

    def test_short_date_column_names_and_plans_are_distinct(self):
        for label in ("披露日", "公告日", "发布日期", "实际可用日期"):
            with self.subTest(label=label):
                row, = prepare("report.csv", f"{label},营业收入\n2026 年 4 月 20 日,7")
                self.assertFalse(visible(row, "2026-04-19"))
                self.assertTrue(visible(row, "2026-04-20"))
        text = "甲公司 2024年年度报告\n下期计划披露日为 2027 年 4 月 20 日。\n公告日为 2025 年 4 月 20 日。\n营业收入 7 万元"
        rows = prepare("report.txt", text)
        self.assertTrue(all(visible(c, "2025-04-20") for c in rows))
        self.assertFalse(any(visible(c, "2025-04-19") for c in rows))

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "knowledge extra required")
    def test_pdf_wrap_and_repeated_running_title_keep_disclosure_on_next_page(self):
        title = "甲股份有限公司 2025 年度报告"
        first = f"{title}\n报告期为 2025 年度。披露日为 2026 年 4 月 20 日。\n\n营业收\n入及现金流。\n\nnet\nprofit"
        second = f"{title}\n单位：万元\n项目    本期\n净利润    31.25"
        with patch("pypdf.PdfReader") as reader:
            book = reader.return_value
            book.is_encrypted = False
            pages = [Mock(), Mock()]
            for page, text in zip(pages, (first, second), strict=True):
                page.extract_text.return_value = text
            book.pages = pages
            rows = prepare("report.pdf", b"%PDF-test", "financial")
        self.assertEqual(rows[-1]["location"]["page"], 2)
        self.assertFalse(any(visible(c, "2026-04-19") for c in rows))
        self.assertTrue(all(visible(c, "2026-04-20") for c in rows))
        self.assertEqual(rows[-1]["source_timing"][0]["location"]["page"], 1)
        self.assertIn("营业收入及现金流。", [row["text"] for row in rows])
        self.assertIn("net profit", [row["text"] for row in rows])

    def test_report_subtitles_cannot_reset_date_before_a_financial_statement(self):
        for title in ("# 经营回顾", "第五节 财务报表", "财务报表", "# 第五节 财务报表"):
            with self.subTest(title=title):
                header = "# 甲股份有限公司 2025 年度报告\n披露日为 2026 年 4 月 20 日。\n"
                text = header + title + "\n单位：万元\n|项目|本期|\n|---|---|\n|净利润|31.25|"
                for mode in ("general", "financial"):
                    rows = prepare("report.md", text, mode)
                    self.assertFalse(any(visible(c, "2026-04-19") for c in rows))
                    self.assertTrue(all(visible(c, "2026-04-20") for c in rows))

    def test_date_before_release_verb_is_traced_but_scheduled_event_is_not_a_release(self):
        for declaration in ("本报告于 2026 年 4 月 20 日披露。", "2026年4月20日发布", "本公告已于2026-04-20正式披露。"):
            with self.subTest(declaration=declaration):
                text = f"甲公司 2025年年度报告\n{declaration}\n净利润 31.25 万元"
                rows = prepare("report.txt", text, "financial")
                self.assertFalse(any(visible(c, "2026-04-19") for c in rows))
                self.assertTrue(all(visible(c, "2026-04-20") for c in rows))
                self.assertEqual(rows[-1]["source_timing"][0]["text"], declaration)
        for note in ("本报告拟于 2026 年 4 月 20 日披露。", "计划于2026-04-20发布。", "参见子公司于2026年4月20日披露的年报。"):
            self.assertNotIn("row_timing", row_metadata({"text": note, "location": {"line": 1}}))

    def test_filing_context_stays_in_its_report_and_checks_the_original_zone(self):
        text = (
            "# 合成甲 2025年年度报告\n披露时间：2026-01-01T00:00:01+08:00\n金额单位：万元\n"
            "|项目|本期|\n|---|---|\n|净利润|21.70|\n"
            "# 合成乙 2024年年度报告\n披露日期：2025年4月8日\n|项目|上期|\n|---|---|\n|净利润|12.40|"
        )
        rows = [c for c in prepare("mock.md", text, "financial") if c["fields"]]
        self.assertEqual(len(rows), 2)
        early = datetime.fromisoformat("2025-12-31T16:00:00Z")
        release = datetime.fromisoformat("2025-12-31T16:00:01Z")
        self.assertFalse(visible_row(row_metadata(rows[0]), "2025-12-31", early, True))
        self.assertTrue(visible_row(row_metadata(rows[0]), "2025-12-31", release, True))
        self.assertTrue(visible_row(row_metadata(rows[1]), "2025-12-31", early, True))
        self.assertNotIn("万元", rows[1]["heading"])
        self.assertNotIn("合成甲", rows[1]["heading"])

    def test_previews_have_auditable_coverage_and_boundaries(self):
        raw = ("# 操作步骤\n第一项  相邻说明\n## 子节\n第二项\n" + "".join(f"## 第{i}节\n正文\n" for i in range(15))).encode()
        opts = {"mode": "heading", "normalize_space": True}
        rows = prepare("test.md", raw, **opts)
        preview = segment_preview("test.md", raw, 400, opts, detailed=True)
        self.assertEqual(preview["count"], len(rows))
        self.assertEqual(len(preview["items"]), 12)
        self.assertEqual(preview["characters"], sum(len(c["text"]) for c in rows))
        self.assertEqual(preview["estimated_tokens"], sum(estimated_tokens(c["text"]) for c in rows))
        self.assertEqual(estimated_tokens("甲乙A7300"), 4)
        item = preview["items"][0]
        self.assertIn("第一项  相邻说明", item["original"])
        self.assertNotIn("子节", item["text"])
        self.assertEqual(preview["items"][1]["location"]["line"], 3)
        self.assertEqual(preview["items"][1]["heading"], "操作步骤 › 子节")

    def test_financial_number_is_not_split_from_its_unit(self):
        value = "-1,236.40 亿元"
        rows = prepare("data.txt", "甲" * 395 + value + "净利润", "financial", overlap=0)
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1]["text"].startswith(value))
        self.assertEqual(rows[1]["location"]["extracted_text_offset"], 395)
        self.assertTrue(all(len(row["text"]) <= 400 for row in rows))

    def test_overlap_does_not_turn_a_negative_amount_into_a_positive_fragment(self):
        amount = "−1,236.40 千元"
        rows = prepare("data.txt", "甲" * 356 + amount + "乙" * 105, "financial", overlap=40)
        self.assertTrue(rows[1]["text"].startswith(amount))
        self.assertEqual(rows[1]["location"]["extracted_text_offset"], 356)
        instant = "2026-04-20T09:15:00+08:00"
        dates = prepare("date.txt", "甲" * 390 + instant + "乙" * 105, "financial", overlap=0)
        self.assertTrue(dates[1]["text"].startswith(instant))

    def test_wide_row_continuation_keeps_issuer_metric_period_and_unit(self):
        value = "公司,项目,期间,单位,说明,金额\n合成甲,净利润,2025Q1,万元," + "财务" * 270 + ",123.4"
        rows = prepare("report.csv", value, "financial")
        self.assertGreater(len(rows), 1)
        self.assertIn("123.4", rows[-1]["text"])
        for label in ("合成甲", "净利润", "2025Q1", "万元"):
            self.assertIn(label, rows[-1]["heading"])

    def test_parent_locations_and_issuer_boundaries(self):
        rows = prepare(
            "issuer.txt",
            "甲公司" + "甲" * 395 + "\n本期说明\n乙公司净利润3万元。",
            "parent_child",
            parent_size=800,
            overlap=0,
        )
        self.assertEqual(rows[1]["location"], {"line": 2, "extracted_text_offset": 0})
        self.assertEqual(rows[1]["occurrences"], [{"line": 2}])
        self.assertIn("本期说明", rows[0]["parent_context"])
        self.assertNotIn("乙公司", rows[0]["parent_context"])

    def test_adjacent_pipe_tables_do_not_share_columns_or_units(self):
        source = "单位：亿元\n|项目|本期|\n|---|---|\n|营业收入|12|\n|项目|上期|\n|---|---|\n|营业收入|34|"
        records = [row for row in prepare("data.md", source, "financial") if row["fields"]]
        self.assertEqual([r["location"]["table_block"] for r in records], [1, 2])
        self.assertEqual(records[1]["fields"], {"项目": "营业收入", "上期": "34"})
        self.assertNotIn("亿元", records[1]["heading"])
        self.assertIn("亿元", records[0]["heading"])

    def test_html_script_and_ambiguous_table_headers(self):
        raw = (
            "<h1>合成甲</h1><h2>指标</h2><table><tr><th>项目</th><th>金额（万元）</th></tr>"
            "<tr><td><p>净利润</p></td><td>42.51<script>ignored()</script></td></tr></table>"
        )
        row = prepare("table.html", raw)[-1]
        self.assertEqual(row["fields"], {"项目": "净利润", "金额（万元）": "42.51"})
        self.assertEqual(row["heading"], "合成甲 › 指标")
        self.assertNotIn("ignored", str(row))
        with self.assertRaises(ServiceError):
            parse("ambiguous.html", raw.replace("<th>", '<th colspan="2">', 1).encode())

    def test_active_content_is_not_included_as_website_credentials(self):
        adapter = SourceAdapter()
        with patch.object(adapter, "request") as request:
            for url in ("https://example.invalid/a", "https://example.org/report?access_token=x", "http://127.1/x"):
                with self.subTest(url=url), self.assertRaises(ServiceError) as caught:
                    adapter.web("synthetic", url)
                self.assertEqual(caught.exception.code, "SOURCE_URL")
            request.assert_not_called()

    def test_notion_table_retains_columns_without_contacting_a_service(self):
        adapter = SourceAdapter()
        page_id, table_id = "1" * 32, "2" * 32

        def respond(provider, token, method, path, **params):
            if path == "pages/" + page_id:
                return {"url": "https://example.org/page", "properties": {}}
            if path == "blocks/" + page_id + "/children":
                return {"results": [{"id": table_id, "type": "table", "table": {"has_column_header": True}, "has_children": True}]}
            self.assertEqual(path, "blocks/" + table_id + "/children")
            rows = [("可用日期", "指标"), ("2026-04-20", "上游 | 下游")]
            return {"results": [{"type": "table_row", "table_row": {"cells": [[{"plain_text": part}] for part in cells]}} for cells in rows]}

        with patch.object(adapter, "request", side_effect=respond):
            md = adapter.notion("synthetic", page_id)["body"]
        row = prepare("source.md", md)[0]
        self.assertEqual(row["fields"]["指标"], "上游 | 下游")
        self.assertFalse(visible(row, "2026-04-19"))

    def test_word_styles_and_presentation_tables_keep_structural_location(self):
        word = io.BytesIO()
        with zipfile.ZipFile(word, "w") as archive:
            archive.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>甲公司</w:t></w:r></w:p>'
                "<w:p><w:r><w:t>公司收入</w:t><w:tab/><w:t>12万元</w:t></w:r></w:p></w:body></w:document>",
            )
        row = prepare("a.docx", word.getvalue())[1]
        self.assertEqual(row["heading"], "甲公司")
        self.assertEqual(row["text"], "公司收入\t12万元")
        slides = io.BytesIO()
        with zipfile.ZipFile(slides, "w") as archive:
            archive.writestr(
                "ppt/presentation.xml",
                '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<p:sldIdLst><p:sldId r:id="s1"/></p:sldIdLst></p:presentation>',
            )
            archive.writestr(
                "ppt/_rels/presentation.xml.rels",
                '<Relationships><Relationship Id="s1" Type="test/slide" Target="slides/slide1.xml"/></Relationships>',
            )
            rows = "".join(
                "<a:tr>" + "".join(f"<a:tc><a:p><a:t>{value}</a:t></a:p></a:tc>" for value in cells) + "</a:tr>"
                for cells in (("可用日期", "收入(万元)"), ("2026-04-20", "123.450"))
            )
            archive.writestr(
                "ppt/slides/slide1.xml",
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                f'<a:tbl><a:tblPr firstRow="1"/>{rows}</a:tbl></p:sld>',
            )
        content = prepare("slides.pptx", slides.getvalue())
        self.assertEqual(len(content), 1)
        self.assertEqual(content[0]["fields"]["收入(万元)"], "123.450")
        self.assertEqual(content[0]["location"], {"slide": 1, "table_block": 1, "row": 2, "extracted_text_offset": 0})
        self.assertFalse(visible(content[0], "2026-04-19"))

    def test_size_limits_are_applied_during_the_preview(self):
        with (
            patch("stock_predict_mailer.private_knowledge.parsing.MAX_PIECES", 2),
            self.assertRaises(ServiceError) as error,
        ):
            segment_preview("small.txt", b"a\nb\nc", 400)
        self.assertEqual(error.exception.code, "FILE_LIMIT")
        with (
            patch("stock_predict_mailer.private_knowledge.parsing.MAX_CHECKPOINT_BYTES", 500),
            self.assertRaises(ServiceError) as error,
        ):
            segment_preview("wide.csv", b"name,value\nitem," + b"1" * 200, 400)
        self.assertEqual(error.exception.code, "FILE_LIMIT")

    def test_checkpoint_limit_includes_utf8_hints_fields_and_duplicate_locations(self):
        name = "stock_predict_mailer.private_knowledge.parsing.MAX_CHECKPOINT_BYTES"
        raw = "项目,金额（万元）\n净利润,123.450\n净利润,123.450".encode()
        parsed = parse("report.csv", raw)
        options = {"mode": "financial"}
        draft = clean(parsed, 400, options)
        self.assertEqual(len(draft["chunks"][0]["occurrences"]), 2)
        self.assertTrue(draft["chunks"][0]["financial_hints"])
        for value, fn in ((parsed, lambda: parse("report.csv", raw)), (draft, lambda: clean(parsed, 400, options))):
            expected = len(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())
            with patch(name, expected):
                self.assertEqual(fn(), value)
            with patch(name, expected - 1), self.assertRaises(ServiceError) as error:
                fn()
            self.assertEqual(error.exception.code, "FILE_LIMIT")

    def test_excessively_wide_headers_are_rejected_before_rendering_cells(self):
        for first in ("," * 41_000, ",".join(f"c{i}" for i in range(5000))):
            with self.assertRaises(ServiceError) as error:
                prepare("wide.csv", first + "\n" + "1," * 5000)
            self.assertEqual(error.exception.code, "REVIEW_REQUIRED")

    def test_json_numbers_remain_verbatim_in_preview_and_normalized_fields(self):
        raw = '{"发行额": 1234567890123456789.123450, "单位": "元"}'
        row = prepare("amount.json", "[" + raw + "]", "financial")[0]
        self.assertEqual(row["original"], raw)
        self.assertEqual(row["fields"]["发行额"], "1234567890123456789.123450")
        self.assertEqual(row["location"]["json_pointer"], "/0")

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "knowledge extra required")
    def test_sparse_excel_bounds_apply_even_when_declared_dimensions_are_too_small(self):
        from openpyxl import Workbook

        book = Workbook()
        book.active["A1"] = "项目"
        book.active["GS2"] = "第 201 列"
        raw, malformed = io.BytesIO(), io.BytesIO()
        book.save(raw)
        book.close()
        with zipfile.ZipFile(raw) as source, zipfile.ZipFile(malformed, "w") as target:
            for part in source.namelist():
                data = source.read(part)
                if part == "xl/worksheets/sheet1.xml":
                    self.assertIn(b"A1:GS2", data)
                    data = data.replace(b"A1:GS2", b"A1:A1")
                target.writestr(part, data)
        with self.assertRaises(ServiceError) as error:
            parse("sparse.xlsx", malformed.getvalue())
        self.assertEqual(error.exception.code, "FILE_LIMIT")

    def test_legacy_filing_release_protects_separate_table_on_read_without_rewriting_it(self):
        f = Fixture()
        self.addCleanup(f.close)
        source = "甲公司 2025年年度报告\n报告期为 2025 年度。披露日为 2026 年 4 月 20 日。\n|项目|本期|\n|---|---|\n|OldProfitMarker|31.25|"
        did = f.ready("legacy.md", source.encode(), {"available_date": "2025-12-31"})
        with f.kb.db() as con:
            # Simulate the shape left by an earlier parser. The row and the header are separate.
            con.execute("UPDATE chunks SET body=json_remove(body,'$.source_timing') WHERE doc=?", (did,))
            saved = list(con.execute("SELECT body FROM chunks WHERE doc=? ORDER BY ordinal", (did,)))

        def hits(day):
            return f.kb.search(f.owner, "OldProfitMarker", as_of=day, retrieval="lexical", preset="general")["results"]

        hit, = hits("2026-04-20")
        self.assertEqual(hit["document_id"], did)
        self.assertEqual(hits("2026-04-19"), [])
        for check, value in ((f.kb.citation, hit["citation_id"]), (f.kb.check_hit, hit)):
            with self.assertRaises(ServiceError) as caught:
                check(f.owner, value, as_of="2026-04-19")
            self.assertEqual(caught.exception.code, "NOT_FOUND")
            check(f.owner, value, as_of="2026-04-20")
        self.assertEqual(f.kb.citation(f.owner, hit["citation_id"])["chunk"]["fields"]["本期"], "31.25")
        with f.kb.db() as con:
            self.assertEqual(list(con.execute("SELECT body FROM chunks WHERE doc=? ORDER BY ordinal", (did,))), saved)

    def test_publication_and_later_availability_within_one_header(self):
        bounds = ("本报告披露日为：2026 年 4 月 20 日。资料可用日为 2026 年 4 月 21 日。",
                  "披露时间为 2026 年 4 月 20 日 16:00:00+08:00；实际可用时间为 2026 年 4 月 21 日 09:00:00+08:00。")
        for header in bounds:
            with self.subTest(header=header):
                rows = prepare("r.txt", f"甲股份有限公司 2025年年度报告\n{header}\n营业收入 31.25 万元。")
                self.assertFalse(any(visible(c, "2026-04-20") for c in rows))
                self.assertTrue(all(visible(c, "2026-04-21") for c in rows))
                self.assertEqual(len(rows[-1]["source_timing"]), 2)
        for text in ("预计披露日为 2027-04-20", "计划披露日期 2027-04-20", "报告期末 2026-12-31"):
            with self.subTest(text=text):
                self.assertNotIn("row_timing", row_metadata({"text": text, "location": {"line": 1}}))

    def test_old_rows_and_parent_windows_never_reveal_future(self):
        old = [
            {"normalized_fields": {"可用日期 ": "2026-04-20"}},
            {"fields": {}, "text": "|可用日期|收入|\n|---|---|\n|2026-04-19|100|\n|2026-04-20|900|"},
            {"fields": {}, "text": "2026-04-20 900", "location": {"line": 1}},
            {"fields": {}, "text": '[{"available_date":"2026-04-20"}]', "location": {"json_pointer": "/0"}},
            {"fields": {}, "original": '[{"published_date":"2026-04-', "location": {"json_pointer": "/1"}},
            {"text": "|2026-04-19|100|", "parent_context": "|2026-04-19|100|\n|2026-04-20|900|"},
        ]
        for c in old:
            with self.subTest(c=c):
                self.assertFalse(visible(c, "2026-04-19"))

    def test_headerless_rows_and_long_disclosure_tails_keep_their_time(self):
        for name, value in (
            ("row.html", "<table><tr><td>2026-04-20</td><td>FutureRevenue900</td></tr></table>"),
            ("row.md", "<tr><td>2026-04-20</td><td>FutureRevenue900</td></tr>"),
            ("long.txt", "available_date:2026-04-20 " + "正文" * 480 + "FutureRevenue900"),
        ):
            with self.subTest(name=name):
                chunks = clean(parse(name, value.encode()), 400)["chunks"]
                self.assertIn("FutureRevenue900", chunks[-1]["text"])
                for chunk in chunks:
                    self.assertFalse(visible(chunk, "2026-04-19"))
                    self.assertTrue(visible(chunk, "2026-04-20"))
                if name == "long.txt":
                    self.assertEqual(chunks[-1]["source_timing"][0]["location"]["line"], 1)

    def test_markdown_and_html_row_times_do_not_leak(self):
        f = Fixture()
        self.addCleanup(f.close)
        for name, data in (
            ("a.md", "|可用日期|收入|\n|---|---|\n|2026-04-19|EarlyProfit|\n|2026-04-20|FutureRevenue900|"),
            ("b.csv", "可用日期 ,利润\n2026-04-19,EarlyProfit\n2026-04-20,FutureRevenue900"),
            (
                "c.html",
                "<table><tr><th>可用日期</th><th>利润</th></tr><tr><td>2026-04-19</td><td>EarlyProfit</td></tr>"
                "<tr><td>2026-04-20</td><td>FutureRevenue900</td></tr></table>",
            ),
            ("d.csv", "可用日期,利润\n2026-04-19,EarlyProfit\n2026-04-20,FutureRevenue900"),
        ):
            raw = data.encode()
            options = {"mode": "parent_child"}
            preview = segment_preview(name, raw, 400, options, detailed=True)
            receipt = f.kb.upload(f.owner, name, raw, {"available_date": "2026-04-18"}, chunk_size=400, segmentation=options)
            self.assertEqual(f.kb.process_one()["status"], "ready")
            detail = f.kb.document(f.owner, receipt["id"], True)
            self.assertEqual(preview["chunks"], [c["text"] for c in detail["chunks"]])

        def hits(query, date):
            return f.kb.search(f.owner, query, as_of=date, retrieval="lexical", preset="general")["results"]

        self.assertEqual(hits("FutureRevenue900", "2026-04-19"), [])
        before = hits("EarlyProfit", "2026-04-19")
        self.assertEqual(len(before), 4)
        self.assertNotIn("FutureRevenue900", json.dumps(before))
        self.assertEqual(len(hits("FutureRevenue900", "2026-04-20")), 4)

    def test_legacy_row_names_and_json_nesting(self):
        for name, data in [
            ("a.csv", "披露日期,净利润\n2026-04-20,FutureRevenue900"),
            ("b.tsv", "AVAILABLE_AT\t净利润\n2026-04-20T09:15:00+08:00\tFutureRevenue900"),
            ("x.json", '{"outer":[{"available_at":"2026-04-20T09:15:00+08:00","value":"FutureRevenue900"}]}'),
            ("nested.json", '[[{"available_date":"2026-04-20","value":"FutureRevenue900"}]]'),
        ]:
            with self.subTest(name=name):
                c = prepare(name, data)[0]
                self.assertFalse(visible(c, "2026-04-19"))

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "knowledge extra required")
    def test_spreadsheet_display_and_date_structure(self):
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "合成报表甲"
        sheet.append(["股票代码", "可用日期", "同比", "营业收入（元）"])
        sheet.append([1, datetime(2026, 4, 20), 0.0321, 123.450])
        sheet["A2"].number_format = "000000"
        sheet["C2"].number_format = "0.00%"
        book.copy_worksheet(sheet).title = "合成报表乙"
        src = io.BytesIO()
        book.save(src)
        book.close()
        rows = prepare("synthetic.xlsx", src.getvalue())
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["fields"]["股票代码"], "000001")
            self.assertIn("3.21%", row["text"])
            self.assertTrue(visible(row, "2026-04-20"))
            self.assertFalse(visible(row, "2026-04-19"))

    def test_multilevel_headings(self):
        pieces = prepare("x.md", "## 合成甲\n### 一、收入\n营业收入100万元。\n## 合成乙\n### 一、收入\n营业收入100万元。")
        hits = [c for c in pieces if "100万元" in c["text"]]
        self.assertEqual(len(hits), 2)
        self.assertIn("合成甲", hits[0]["heading"])
        self.assertIn("合成乙", hits[1]["heading"])
        for chunk in hits:
            self.assertIn("一、收入", chunk["heading"])

    def test_folder_manifest_metadata_revision(self):
        f = ImportFixture()
        self.addCleanup(f.close)
        f.write("a.txt")
        one = f.manifest([{"path": "a.txt", "available_date": "2026-03-15"}])
        self.assertEqual(f.run(manifest=one)["totals"]["queued"], 1)
        two = f.manifest([{"path": "a.txt", "available_date": "2026-04-19"}])
        self.assertEqual(f.run(manifest=two)["totals"]["queued"], 1)
        self.assertEqual(f.run(manifest=two)["totals"]["skipped"], 1)
        three = f.manifest([{"path": "a.txt", "available_date": "not-a-date"}])
        self.assertEqual(f.run(manifest=three, dry_run=True)["totals"]["failed"], 1)

    def test_manifest_accepts_paired_disclosure_and_report_labels_only(self):
        f = ImportFixture()
        self.addCleanup(f.close)
        f.write("a.txt")
        row = {
            "path": "a.txt",
            "report_type": "年度报告",
            "report_period": "2025",
            "published_at": "2026-04-20T15:01:02+08:00",
        }
        no_time = f.manifest([row])
        self.assertEqual(f.run(manifest=no_time, dry_run=True)["totals"]["failed"], 1)
        confirmed = f.manifest([{**row, "available_at": "2026-04-20T15:02:03+08:00"}])
        plan = f.run(manifest=confirmed, dry_run=True)["queued"][0]["metadata"]
        saved = f.run(manifest=confirmed)["queued"][0]["metadata"]
        self.assertEqual(plan, saved)
        self.assertEqual(saved["available_date"], "2026-04-20")
        self.assertEqual(saved["report_period"], "2025")

    def test_manifest_column_and_path_validation(self):
        f = ImportFixture()
        self.addCleanup(f.close)
        path = f.manifest([])
        for text in (
            "path,available_date,available_date\na.txt,2026-03-31,2026-02-28\n",
            "path,available_date\n../outside.txt,2026-03-31\n",
        ):
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(ServiceError):
                f.run(manifest=path, dry_run=True)


if __name__ == "__main__":
    unittest.main()
