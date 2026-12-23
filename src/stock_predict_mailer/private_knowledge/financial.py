"""Deterministic filing headings and verbatim review suggestions. No inferred dates or values."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from .availability import DECLARATION, PUBLICATION, STAMP, is_stamp_part, row_metadata, split_stamp, visible_row

_REPORT = (
    r"半年度报告|第一季度报告|第三季度报告|年度报告|季度报告|半年报|年报|一季报|三季报|"
    r"业绩预告|业绩快报|公司公告|临时公告|公告(?!日|时间)|投资者关系活动记录表|投资者关系记录|"
    r"行业研究报告|证券研究报告|研究报告|供应链资料|财务报表|研究笔记"
)
_UNIT = r"(?:人民币|美元|港元|欧元|日元|CNY|RMB|USD|HKD)?\s*(?:万亿元|亿元|万元|千元|元|万股|亿股|股|个百分点|[%％])"
MEASURE = re.compile(
    STAMP +
    r"|\d{4}年(?:第?[一二三四1234]季度|半年度|上半年|下半年|度)"
    r"|(?:人民币|CNY|RMB|USD|HKD|[￥¥$])?[+−-]?\d[\d,.]*(?:\s*(?:" + _UNIT + r"|美元|港元|欧元|日元))?"
)
_ROW_KEYS = {"公司", "公司名称", "证券代码", "股票代码", "证券简称", "报告期", "财报期间",
             "期间", "项目", "指标", "科目", "单位", "金额单位", "货币单位"}


_SUBJECT_KEYS = ("公司", "公司名称", "证券简称", "公司简称", "主体", "company", "issuer")
_CODE_KEYS = ("证券代码", "股票代码", "stock_code", "ticker")
_PERIOD_KEYS = ("报告期", "财报期间", "所属期间", "期间", "report_period", "period")
_UNIT_KEYS = ("单位", "金额单位", "计量单位", "货币单位", "unit")
_CURRENCY_KEYS = ("币种", "货币", "currency")
_METRIC_KEYS = ("项目", "指标", "科目", "指标名称", "metric")
_CONTEXT = {*_SUBJECT_KEYS, *_CODE_KEYS, *_PERIOD_KEYS, *_UNIT_KEYS, *_CURRENCY_KEYS, *_METRIC_KEYS,
            "subject", "predicate", "object", "valid_from", "valid_to", "日期", "数据日期", "date", "data_date",
            "available_at", "published_at", "可用日期", "披露日期", "公告日期", "发布日期"}
_VALUE = re.compile(r"([+−-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?)\s*(" + _UNIT + r"|美元|港元|欧元|日元)?")


def _first(tags, keys):
    return next((tags[key] for key in keys if tags.get(key)), "")


def table_conflicts(citations, *, financial_only=False):
    """Compare scalar observations only inside a shared financial context, retaining verbatim values."""
    grouped = {}
    for item in citations:
        fields, meta = item["fields"], item["metadata"]
        if not fields:
            continue
        tags = {k.strip().casefold(): str(v).strip() for k, v in fields.items() if v is not None}
        companies = meta.get("companies", [])
        subject = _first(tags, _SUBJECT_KEYS) or _first(tags, _CODE_KEYS)
        if not subject and len(companies) > 1:
            continue  # A document-level list does not assign a particular row to each issuer.
        subject = subject or next(iter(companies), "")
        period = _first(tags, _PERIOD_KEYS) or meta.get("report_period") or meta.get("data_date") or ""
        metric = _first(tags, _METRIC_KEYS) if subject or period else ""
        unit, currency = _first(tags, _UNIT_KEYS), _first(tags, _CURRENCY_KEYS)
        if financial_only and not (period or meta.get("report_type") or (subject and (metric or unit))):
            continue
        for key, value in fields.items():
            if key.strip().casefold() in _CONTEXT or value is None or isinstance(value, (dict, list, bool)):
                continue
            raw = unicodedata.normalize("NFKC", str(value)).strip()
            if not raw or raw in ("-", "--", "—", "不适用", "N/A"):
                continue
            number = _VALUE.fullmatch(raw)
            if financial_only and not number:
                continue
            comparable = Decimal(number[1].replace(",", "").replace("−", "-")) if number else raw
            value_unit = (number[2] if number else "") or unit
            context = (key, subject, period, value_unit, currency, metric)
            source = {"value": value, "citation_id": item["citation_id"], "document_id": item["document_id"],
                      "companies": companies, "document_date": meta.get("document_date")}
            grouped.setdefault(context, {}).setdefault(item["document_id"], []).append((comparable, source))
    conflicts = []
    for (field, subject, period, unit, currency, metric), documents in grouped.items():
        scalar = []
        for observations in documents.values():
            # Multiple unrelated figures in an unlabelled column are not a single claim.
            if len({value for value, _ in observations}) == 1:
                scalar.append(observations[0])
        if len({value for value, _ in scalar}) > 1:
            conflicts.append({"field": field, "subject": subject, "period": period, "unit": unit,
                              "currency": currency, "metric": metric, "sources": [item for _, item in scalar],
                              "status": "different_values_need_period_and_unit_review"})
    return conflicts


def row_heading(title, fields):
    """Carry exact row labels to a continuation whose window starts after them."""
    labels = [f"{name}: {value}" for name, value in fields.items()
              if name in _ROW_KEYS and isinstance(value, str) and value.strip() and len(value) <= 80]
    return " · ".join(filter(None, (title, *labels[:5])))


_COMPANY = r"[\u3400-\u9fffA-Za-z0-9（）()·]{1,50}?(?:股份有限公司|有限责任公司|有限公司|股份公司|股份|集团|银行|公司)"
_HINTS = (
    ("report_type", re.compile(_REPORT)),
    ("period", re.compile(r"(?<!\d)(?:19|20)\d\d\s*(?:年(?!\s*\d{1,2}\s*月)(?:度|上半年|下半年|半年度|第?[一二三四1234]季度)?|[Qq][1-4]|[Hh][12])")),
    ("published", re.compile(PUBLICATION)),
    ("company", re.compile(r"(?:公司名称|公司全称|证券简称|股票简称|公司)\s*[:：]\s*([^\s，,；;|。]{2,50})|(" + _COMPANY + ")")),
    ("stock_code", re.compile(r"(?:证券代码|股票代码|stock_code|ticker)\s*[:：]?\s*(\d{6}(?:\.(?:SH|SZ|BJ))?)(?!\d)|"
                              r"(?<![A-Z0-9])(\d{6}\.(?:SH|SZ|BJ))(?![A-Z0-9])", re.I)),
    ("metric", re.compile(r"营业总收入|营业收入|营收|归属于母公司股东的净利润|归属于上市公司股东的净利润|归母净利润|"
                          r"净利润|经营活动产生的现金流量净额|经营现金流|现金流量净额|现金流|毛利率|资产负债率|净资产收益率|基本每股收益")),
    ("change", re.compile(r"(?:同比|环比)(?:增长|增加|下降|减少|变动|增减|上升)?(?:\s*[:：]?\s*[+-]?\d+(?:\.\d+)?(?:[%％]|个百分点))?")),
    ("unit", re.compile(r"(?<=[0-9(（:： ])(" + _UNIT + r")|((?:人民币|美元|港元|欧元|日元|CNY|RMB|USD|HKD)(?:万亿元|亿元|万元|千元|元)?)")),
)
_NUMBERED = re.compile(r"^(?:第[一二三四五六七八九十百零〇\d]+[章节]|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十]+[）)])")
_TITLE = re.compile(r"(?:" + _REPORT + r"|公告)(?:摘要|全文)?$")
_STATEMENT_CHAPTER = re.compile(r"^(?:第[一二三四五六七八九十百零〇\d]+[章节]|[一二三四五六七八九十]+、)?\s*财务报表$")
_UNIT_LINE = re.compile(r"^(?:金额|货币|计量|数量)?单位\s*[:：]\s*\S+")
_SUBJECT = re.compile(r"^(?:证券代码|股票代码|公司名称|证券简称)\s*[：:]|^(?P<issuer>" + _COMPANY + ")")
_RELATIVE_COMPANY = re.compile(r"(?:本|该|母|子|控股子|全资子|联营|合营|参股|其他子)(?:公司|集团|银行)")
_ISSUER_LINE = re.compile(r"(?:公司名称|公司全称|证券简称|股票简称)\s*[:：]\s*[^\s，,；;。]{1,50}|"
                          r"(?:证券代码|股票代码)\s*[:：]\s*\d{6}(?:\.(?:SH|SZ|BJ))?|"
                          r"[\u3400-\u9fffA-Za-z0-9（）()·]{1,50}(?:股份有限公司|有限责任公司|有限公司)", re.I)
_MARKDOWN = re.compile(r"^(#{1,6})(?!#)\s*(.+)")
_DISCLOSURE = re.compile(DECLARATION.pattern + r"[。.]?", re.I)
_CLAUSE = re.compile(r"(?:^|[，,；;。])\s*(?:本(?:报告|公告|资料|文件)(?:的)?)?$")
HEADER_LIMIT = 12


def financial_hints(text):
    """Offsets index Unicode code points in the same chunk.text as the displayed excerpt."""
    hits = []
    for kind, pattern in _HINTS:
        for index, match in enumerate(pattern.finditer(text)):
            if index >= 8:
                break
            start, end = match.span(match.lastindex or 0)
            if text[start:end].strip():
                hits.append({"kind": kind, "text": text[start:end], "start": start, "end": end})
    return sorted(hits, key=lambda hit: hit["start"])[:32]


def _financial_level(line):
    if len(line) > 100 or re.search(r"[。？！；]", line):
        return None
    if _TITLE.search(line):
        return 1
    if _NUMBERED.match(line):
        return 2 if line.startswith("第") else 3 if "、" in line[:6] else 4
    return None


def filing_paragraphs(lines):
    """Keep short layout headers separate from prose and the following table."""
    paragraph = []
    for line in lines:
        if len(line) <= 240 and (_financial_level(line) or _UNIT_LINE.match(line)
                                 or _ISSUER_LINE.fullmatch(line) or _DISCLOSURE.fullmatch(line)):
            if paragraph:
                yield paragraph
                paragraph = []
            yield [line]
        else:
            paragraph.append(line)
    if paragraph:
        yield paragraph


def _adjacent_issuer(pieces, index, step):
    """Accept only explicit issuer lines touching a filing title on the same page."""
    page = pieces[index]["location"]
    headers = []
    for distance in (1, 2):
        other = index + step * distance
        if not 0 <= other < len(pieces):
            break
        item = pieces[other]
        if item["fields"] or any(item["location"].get(k) != page.get(k) for k in ("page", "slide", "sheet")):
            break
        row = item["original"].strip()
        if not _ISSUER_LINE.fullmatch(row):
            break
        headers.append(row)
    return headers[::step]


def _release_marks(text):
    if len(text) > 240 or not re.search(r"\d{4}", text):
        return []
    return [mark for mark in DECLARATION.finditer(text)
            if (_CLAUSE.search(text[:mark.start()]) or _TITLE.search(text[:mark.start()].rstrip())
                or _ISSUER_LINE.fullmatch(text[:mark.start()].strip()))]


def _adjacent(left, right):
    if any(left.get(k) != right.get(k) for k in ("page", "slide", "sheet", "table_block", "row")):
        return False
    for key in ("line", "paragraph"):
        if key in left or key in right:
            return isinstance(left.get(key), int) and right.get(key) == left[key] + 1
    return False


class UnboundHeaders:
    """Check older unbound release markers without assuming a particular SQLite row order."""

    def __init__(self, as_of, cutoff, prior_day_only):
        self.window = as_of, cutoff, prior_day_only
        self.parts = {}

    def _visible(self, declaration):
        return visible_row(row_metadata({"text": declaration}), *self.window)

    def visible(self, doc, ordinal, chunk):
        location = chunk.get("location", {})
        if chunk.get("source_timing") or chunk.get("fields") or "table_block" in location:
            return True
        text = (chunk.get("original") or chunk.get("text", "")).strip()
        # A line with no release marker can only participate as a standalone value.
        isolated = is_stamp_part(text)
        if not isolated and not any(word in text for word in ("披露", "发布", "公告", "可用", "_")):
            return True
        lines = text.splitlines()
        for index, line in enumerate(lines):
            for match in _release_marks(line.strip()):
                if not self._visible(match[0]):
                    return False
            if index and split_stamp(lines[index-1], line) and not self._visible(lines[index-1] + " " + line):
                return False
        # Remember only isolated halves. Do not retain complete documents or combine separate sheets.
        if isolated and len(lines) == 1:
            self.parts[doc, ordinal] = (text, location)
            for key in (ordinal-1, ordinal):
                left, right = self.parts.get((doc, key)), self.parts.get((doc, key+1))
                if (left and right and _adjacent(left[1], right[1]) and split_stamp(left[0], right[0])
                        and not self._visible(left[0] + " " + right[0])):
                    return False
        return True


def _filing_headers(pieces):
    """An explicit date in a filing header is an additional lower bound for its tables.

    Carry the verbatim declaration, never a guessed timestamp. A new filing starts its
    own scope. Ordinary dates in the body and periods in a heading are not declarations.
    """
    start, groups, titles = 0, {0: []}, {}
    previous_report, inherits = None, {}
    for index, piece in enumerate(pieces):
        if piece["fields"]:
            continue
        text = piece["original"].strip()
        # A layout extractor can put the title, reporting period and release in a single paragraph.
        declarations = _release_marks(text)
        prefix = text[:declarations[0].start()].strip(" ，,；;。") if declarations else ""
        title = prefix if _TITLE.search(prefix) else text
        report = _financial_level(title) == 1
        if report or text.startswith("# ") or piece.get("heading_level") == 1:
            before, after = [], []
            if report:
                before, after = _adjacent_issuer(pieces, index, -1), _adjacent_issuer(pieces, index, 1)
                titles[index] = (before, after)
            page = piece["location"].get("page")
            # Identical running titles on later PDF pages must not reset a known release.
            running = (page and previous_report and page > previous_report[0] and title == previous_report[1]
                       and (not (before or after) or before + after == previous_report[2]))
            if not running:
                prior = start
                start = index - len(before)
                groups.setdefault(start, [])
                name = title.lstrip("# ")
                # A top-level chapter can have its own heading without opening a new filing.
                if (prior != start and (not report or _STATEMENT_CHAPTER.fullmatch(name))
                        and not (before or after or _SUBJECT.match(name))):
                    inherits[start] = prior
                previous_report = (page, title, before + after) if report and page else None
        if index - start >= HEADER_LIMIT:
            continue
        if not declarations:
            if index + 1 < len(pieces):
                following = pieces[index+1]
                value = following["original"].strip()
                if (not following["fields"] and _adjacent(piece["location"], following["location"])
                        and split_stamp(text, value)):
                    groups[start].append({"text": text + "\n" + value, "location": piece["location"],
                                          "value_location": following["location"]})
            continue
        if _DISCLOSURE.fullmatch(text):
            groups[start].append({"text": text, "location": piece["location"]})
            continue
        for match in declarations:
            pos = piece["original"].index(text) + match.start()
            groups[start].append({"text": match[0], "location": {**piece["location"], "extracted_text_offset": pos}})
    for child, parent in inherits.items():
        if not groups[child]:
            groups[child] = groups[parent]
    return groups, titles


def sections(pieces, mode):
    """Associate headings with their own sections before joining paragraphs or deduplicating.

    A unit declaration applies only to the immediately following block of rows.
    It remains in the heading, separate from the original evidence.
    """
    path, unit, previous_heading, table = {}, "", "", None
    previous_level = None
    financial = mode == "financial"
    # A different segmentation setting must never remove a declared publication bound.
    disclosures, titles = _filing_headers(pieces)
    dates = []
    for index, piece in enumerate(pieces):
        if index in disclosures:
            dates = disclosures[index]
            if financial:
                path, unit, table = {}, "", None
        if dates:
            piece = {**piece, "source_timing": dates}
        line = piece["original"].strip()
        structured = bool(piece["fields"])
        title, level = line, piece.get("heading_level")
        if not structured and (md := _MARKDOWN.match(line.split("\n", 1)[0])):
            level, title = len(md.group(1)), md.group(2)
        elif financial and not structured and not level and "heading" not in piece:
            level = _financial_level(line)
        if financial and index in titles:
            before, after = titles[index]
            title = " · ".join([*before, title, *after])
            level = level or 1
        subject = _SUBJECT.match(title) if not structured else None
        same_issuer = False
        if financial and subject and subject["issuer"] and previous_heading and index not in disclosures:
            # A repeated issuer at the beginning of the first sentence belongs to
            # its own heading. A different named company must not inherit that path.
            prior = _SUBJECT.match(previous_heading)
            if _RELATIVE_COMPANY.fullmatch(subject["issuer"]):
                subject = None
            elif prior and prior["issuer"]:
                same_issuer = subject["issuer"] == prior["issuer"]
                if not same_issuer:
                    path.clear()
        if "heading" in piece:
            path.clear()
            heading = piece["heading"]
        else:
            if level:
                path = {key: value for key, value in path.items() if key < level}
                path[level] = title[:240]
            heading = " › ".join(path.values())[:240]
        split = bool(level) or (bool(subject) and not (previous_level and same_issuer))
        nested = False
        if financial:
            # Only a direct run of descending headings can share the next
            # paragraph. Siblings, new filings and titles after prose stand alone.
            if (level and previous_level and level > previous_level and (not subject or same_issuer)
                    and index not in disclosures and "\n" not in line
                    and heading.startswith(previous_heading + " › ")):
                nested = True
            previous_level = level if not structured and "\n" not in line else None
            location = piece["location"]
            block = tuple(location.get(k) for k in ("page", "sheet", "slide", "table_block"))
            if heading != previous_heading or (table is not None and block != table):
                unit = ""
            previous_heading = heading
            if structured:
                table = block
                if unit:
                    heading = " · ".join(filter(None, (heading, unit)))
            else:
                table = None
                unit = line if len(line) <= 100 and _UNIT_LINE.match(line) else ""
                split |= bool(unit)
        yield {**piece, "heading": heading, "section_start": split, "nested_heading": nested}
