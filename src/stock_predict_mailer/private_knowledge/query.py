"""Query-side lexical evidence and financial intent checks for the existing FTS index."""
from __future__ import annotations

import json
import re
import unicodedata

from .aliases import GROUPS, expand, phrase_pattern
from .companies import company_key, company_pattern, label_text
from .retrieval import company_names, contains_company, mask_dates

_ENGLISH_FILLERS = frozenset("a an and are as at be by for from how in is it of on or that the this to was what when where which who will with".split())
_LOW_INFORMATION = frozenset("公司 有限 股份 企业 集团 原因 最近 目前 最新 关于 如何 哪些 什么 何时 多少 情况 影响 "
                             "是否 怎么 相关 同比 环比 增加 上升 下降 亿元 万元 人民 民币 披露 发布 公告 数据 发生 的 是 和 与 在 年 月 日".split())
_COMPARISON = re.compile(r"对比|比较|相比|相较|分别|差异|\b(?:compare|versus|vs)\b", re.IGNORECASE)
_YEAR = re.compile(r"(?<![\d.,])(?:19|20)\d{2}(?!\d|[.,]\d{3,}|\s*[%％万亿千元股家个吨台件])")
_PERIODS = {
    **{f"Q{i}": re.compile(rf"(?:第?[{cn}{i}]季度|{cn}季报|(?<![a-z])Q{i}(?![a-z0-9])|(?<![a-z0-9]){i}Q)", re.I)
       for i, cn in enumerate("一二三四", 1)},
    "H1": re.compile(r"半年度|半年报|中报|上半年|(?<![a-z])H1(?![a-z0-9])", re.I),
    "FY": re.compile(r"(?<!半)年度报告|(?<!半)年报|全年|(?<![a-z])FY(?![a-z])", re.I),
}
_ORGANIZATION = re.compile(
    r"^[\u3400-\u9fff]{1,18}?(?:股份有限公司|有限责任公司|有限公司|公司|集团|银行|证券|保险|控股|股份|科技|"
    r"电子|材料|电器|机电|精密|制药|医药|制造|通信|工业|能源|食品|物流|化工|汽车|电力|矿业|航空|航运|港口)"
)
_RISK = re.compile(r"供应链|风险|短缺|延期|停产|制裁|火灾|断供|延迟|中断|影响|supply chain|risk|disrupt", re.I)
_RELATION = re.compile(r"关系|上游|下游|供应商|供货商|客户|采购自|所属行业|持股|控股|参股|supplier|customer|partner", re.I)
_EN_TIME_UNIT = r"(?:years?|months?|quarters?|weeks?|(?:business |working )?days?|hours?|minutes?|seconds?)\b"
_ZH_TIME_UNIT = r"(?:工作日|交易日|自然日|小时|分钟|秒钟?|天|周|年)"
_DURATION_QUESTION = re.compile(
    rf"(?<![哪近前后这那每隔来去])(?:几|多少)(?:个(?:月|季度)|个?{_ZH_TIME_UNIT})(?![份前后])"
    rf"|\bhow many\s+{_EN_TIME_UNIT}", re.I)
_DATE_RANGE = re.compile(r"\x00\s*(?:起)?(?:至|到|[-—–~]|through|to|until)\s*\x00", re.I)
_DURATION_VALUE = re.compile(
    r"(?<!\d)(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万半]{1,10}|\b(?:one|two|three|four|five|six|seven|eight|nine|ten))"
    rf"[\s-]*(?:个?\s*(?:月|季度|日|{_ZH_TIME_UNIT})|{_EN_TIME_UNIT})"
    r"|长期有效|永久|终身|无固定期|无期限|不定期|不限期|(?:暂|尚)未确定|另行协商"
    r"|\b(?:indefinite|perpetual|unlimited|open-ended|to be determined)\b", re.I)


def duration_question(text):
    return bool(_DURATION_QUESTION.search(text))


def has_duration(text):
    """Accept equivalent units and ranges while ignoring isolated publication dates."""
    masked = mask_dates(text)
    return bool(_DURATION_VALUE.search(masked) or _DATE_RANGE.search(masked))

# Adjacent concepts do not substitute for one another. For example a company
# mention and a date cannot establish that a passage reports its gross margin.
_MEASURES = {
    "营业收入", "净利润", "归属于母公司股东的净利润", "基本每股收益", "净资产收益率", "不良贷款率",
    "拨备覆盖率", "资产总额", "资产负债率", "经营活动产生的现金流量净额", "投资活动产生的现金流量净额",
    "筹资活动产生的现金流量净额", "研发费用", "毛利率", "现金红利",
}
_INTENTS = [group for group in GROUPS if group[0] in _MEASURES]
_INTENTS.extend([
    ("商誉减值",), ("业绩预告",), ("业绩快报",), ("董事会换届", "换届选举"), ("会计师事务所", "审计机构"),
    ("分红", "利润分配", "现金红利", "现金股利", "派息"), ("经营现金流", "经营活动现金流", "经营活动产生的现金流"),
    ("现金流", "现金流量"), ("每股净资产",), ("存货周转率",), ("应收账款",), ("市盈率",), ("资本开支", "资本支出"),
])
_INTENT_PATTERNS = [tuple(phrase_pattern(word) for word in group) for group in _INTENTS]


def _measure_indexes(topic):
    """Prefer a specific metric over a nested generic one, while retaining comparisons."""
    spans = []
    for index, group in enumerate(_INTENT_PATTERNS):
        for pattern in group:
            spans.extend((m.start(), m.end(), index) for m in pattern.finditer(topic))
    used, selected = set(), set()
    for start, end, index in sorted(spans, key=lambda span: span[0] - span[1]):
        if used.isdisjoint(range(start, end)):
            selected.add(index)
            used.update(range(start, end))
    return sorted(selected)


def financial_measures(text):
    """Canonical financial labels using the same longest matches as stock search."""
    return {_INTENTS[i][0] for i in _measure_indexes(text) if _INTENTS[i][0] in _MEASURES}


def _periods(text):
    return {key for key, pattern in _PERIODS.items() if pattern.search(text)}


def terms(text):
    """Preserve single-character index terms for older PDFs and intentional one-character queries."""
    text = unicodedata.normalize("NFKC", text).casefold()
    result = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]", text)
    for word in re.findall(r"[\u3400-\u9fff]+", text):
        result += [word[i:i + 2] for i in range(len(word) - 1)]
    return sorted(set(result))


def general_terms(text, *, include_common=False):
    """Use adjacent pairs in Han runs. A single Han character is meaningful on its own."""
    words = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", text.casefold())
    tokens = set()
    for word in words:
        if word.isascii():
            if len(words) == 1 or word not in _ENGLISH_FILLERS:
                tokens.add(word)
        elif len(word) == 1:
            tokens.add(word)
        else:
            tokens.update(word[i:i + 2] for i in range(len(word) - 1))
    return tokens if include_common else tokens - _LOW_INFORMATION or tokens


def _nearby_characters(text, common):
    """Weak matches need three different Han characters within 16 body characters."""
    if len(common) < 3:
        return set()
    latest = {}
    for position, char in enumerate(text):
        if char in common:
            latest[char] = position
            if len(latest) >= 3:
                latest = {key: index for key, index in latest.items() if index > position - 16}
                if len(latest) >= 3:
                    return set(latest)
    return set()


def company_mentions(query, names):
    """Claim the longest name first. Two issuers may share a legal stem."""
    spans = {}
    for name in names:
        for form in company_names(name):
            for hit in company_pattern(form).finditer(query):
                spans.setdefault(hit.span(), []).append((company_key(form) == company_key(name), name, hit))
    covered, found, ambiguous = set(), {}, False
    for start, end in sorted(spans, key=lambda span: span[0] - span[1]):
        if not covered.isdisjoint(range(start, end)):
            continue
        covered.update(range(start, end))
        candidates = spans[start, end]
        exact = [row for row in candidates if row[0]]
        if len({company_key(row[1]) for row in exact or candidates}) > 1:
            ambiguous = True
        else:
            for _, name, hit in exact or candidates:
                found.setdefault(name, hit)
    return found, ambiguous


def general_company_topic(query, rows):
    """Recognize a prefix only when supported by the current visible corpus."""
    if _COMPARISON.search(query):
        return None, query, False
    text = label_text(query)
    names = {company_key(name): name for row in rows for name in row["metadata"]["companies"] if len(name.strip()) >= 3}
    mentions, ambiguous = company_mentions(text, names.values())
    if ambiguous:
        return None, query, True
    if len(mentions) == 1:
        name, hit = next(iter(mentions.items()))
        if hit.start() == 0:
            topic = text[hit.end():].lstrip(" 的,，:：")
            if general_terms(topic):
                return name, topic, False
    # Older imports may lack company labels. Require direct textual support
    # for a conventional organization name; never save this as a user label.
    if not mentions and (hit := _ORGANIZATION.match(text)):
        name = hit.group()
        topic = text[hit.end():].lstrip(" 的,，:：")
        if general_terms(topic) and any(not row["metadata"]["companies"] and contains_company(row, name) for row in rows):
            return name, topic, False
    return None, query, False


def _subjectless(query, anchors):
    topic = label_text(query)
    for item in anchors:
        if item["kind"] == "stock_code":
            ticker, exchange = item["value"].split(".")
            topic = re.sub(rf"(?<![a-z0-9]){ticker}(?:[. ]?{exchange})?(?![a-z0-9])", " ", topic, flags=re.I)
        else:
            for form in company_names(item["value"]):
                topic = company_pattern(form).sub(" ", topic)
    return topic.strip(" 的,，:：")


def context_edges(relations, query, anchors, entity):
    """Expand at most two hops. A named filter cannot be overridden by a second query subject."""
    if entity:
        bound = next(item for item in anchors if item["kind"] == "entity" and item["source"] == "param")
        linked = set(company_names(bound["value"]))
    else:
        linked = {item["value"] for item in anchors}
        linked.update(name for edge in relations for name in (edge["subject"], edge["object"])
                      if company_pattern(name).search(query))
    edges = {}
    for _ in range(2):
        frontier = set(linked)
        for edge in relations:
            if edge["subject"] in frontier or edge["object"] in frontier:
                edges[edge["id"]] = edge
                linked.update((edge["subject"], edge["object"]))
    return list(edges.values())


class Query:
    def __init__(self, query, *, stock, retrieval, anchors, focus):
        self.stock = stock
        self.general_auto = not stock and retrieval != "lexical"
        self.broad = not stock and retrieval == "lexical"
        self.vector_only = retrieval == "vector"
        self.text = focus if self.general_auto else query
        topic = _subjectless(self.text, anchors) if stock else self.text
        self.subject_only = not general_terms(topic)
        self.search_text = topic if not self.subject_only else self.text
        expanded, self.aliases = expand(self.search_text) if stock and not self.vector_only else (self.search_text, [])
        words = terms(expanded) if self.broad else sorted(general_terms(expanded))
        self.words = set(words[:80])
        # Common question words cannot establish relevance. A second, weak
        # content term can support a match that already has a distinctive word.
        self.supporting_words = general_terms(self.search_text, include_common=True).intersection(
            {"企业", "集团", "同比", "环比", "上升", "下降", "增加", "披露", "发布", "公告"})
        self.minimum = 2 if not self.broad and len(general_terms(self.search_text)) > 4 else 1
        self.risk = bool(_RISK.search(query))
        self.relation = self.risk or self.subject_only or bool(_RELATION.search(query))
        # The stock preset checks metric and reporting period for every mode.
        # Pure vector mode still assigns no lexical or relationship rank.
        self.measures = [_INTENT_PATTERNS[i] for i in _measure_indexes(topic)] if stock else []
        self.years = set(_YEAR.findall(topic)) if stock else set()
        self.periods = _periods(topic) if stock else set()
        self.duration = not self.broad and duration_question(topic)

    def risk_evidence(self, row):
        return self.risk and _RISK.search(row["text"]) is not None

    def supports(self, row):
        """Reject contradictory periods and wrong financial topics before computing ranks."""
        if not (self.measures or self.years or self.periods or self.duration):
            return True
        content = label_text(row.get("heading", "") + " " + row["text"])
        if self.duration and not has_duration(content):
            return False
        if self.measures and not any(pattern.search(content) for group in self.measures for pattern in group):
            return False
        period = row["metadata"].get("report_period") or ""
        labels = row["logical"] + " " + row["filename"]
        if self.periods:
            explicit = _periods(period) or _periods(content) or _periods(labels)
            if explicit and self.periods.isdisjoint(explicit):
                return False
        if self.years:
            # The upload or publication year need not be the year covered by the filing.
            years = set(_YEAR.findall(period)) or set(_YEAR.findall(content)) or set(_YEAR.findall(labels))
            if (years or self.measures) and not self.years.intersection(years):
                return False
        return True

    def keywords(self, con, owner, rows, ids):
        """Use FTS as a candidate generator, never as evidence of matched metadata keys."""
        if self.vector_only or not self.words or not ids:
            return {}, {}
        candidates = set(self.words)
        # Some existing indexes contain spaces inside Chinese phrases. Verify
        # the contiguous bigram after normalizing the source text, not in SQL.
        candidates.update(char for term in self.words if not term.isascii() for char in term)
        expression = " OR ".join('"' + term + '"' for term in sorted(candidates))
        matches = {r[0] for r in con.execute("""SELECT c.id FROM chunk_fts JOIN chunks c ON c.id=chunk_fts.rowid
            WHERE chunk_fts MATCH ? AND c.owner=? AND c.id IN (SELECT value FROM json_each(?))""",
            (expression, owner, json.dumps(list(ids))))}
        local, matched = [], {}
        literal = re.sub(r"\s+", "", self.search_text).casefold()
        for row in rows:
            cid = row["id"]
            if cid not in matches:
                continue
            meta = row["metadata"]
            content = label_text(row.get("heading", "") + "\n" + row["text"])
            # Avoid JSON field names, dates and URLs being mistaken for body evidence.
            labels = [*meta["topics"], *meta["industries"], *meta["stock_codes"]]
            if len(meta["companies"]) == 1:
                labels += meta["companies"]
            tokens = set(terms(content + " " + " ".join(labels)))
            common = self.words.intersection(tokens)
            direct = (not self.broad or len(self.words) == 1
                      or any(word.isascii() or len(word) > 1 for word in common))
            if not direct:
                # A lone character in a longer query, for example 度 in
                # 温度 and 年度, cannot qualify a document on its own.
                common = _nearby_characters(row["text"], common)
            support = int(not self.supporting_words.isdisjoint(tokens - common))
            exact = not self.stock and literal in re.sub(r"\s+", "", content).casefold()
            if not common or not exact and len(common) + support < self.minimum and not self.measures:
                continue
            matched[cid] = sorted(common)
            local.append((not exact, not direct, -len(common), cid))
        local.sort()
        return {cid: index for index, (*_, cid) in enumerate(local, 1)}, matched
