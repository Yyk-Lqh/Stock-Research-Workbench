"""Narrow evidence checks for direct answers. These checks never alter recall or add sources."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal

from ..core import timestamp
from ..private_knowledge.availability import DECLARATION, text_time_evidence
from ..private_knowledge.companies import label_text
from ..private_knowledge.query import duration_question, financial_measures, general_company_topic, general_terms, has_duration

_CLOCK_QUESTION = re.compile(
    r"(?<!哪)(?<!这)(?<!那)(?<!有)(?<!以下)(?<!总结)(?<!提)几点(?!建议|意见|原因|要求|说明|注意|看法|不同|区别|问题)"
    r"|\bwhat (?:exact )?time\b(?!\s*(?:zone|frame|period|interval|limit))", re.I)
_CLOCK = re.compile(
    r"(?<!\d)(?:(?:[01]?\d|2[0-3]):[0-5]\d|24:00)(?!\d)|(?:\d{1,2}|[一二两三四五六七八九十〇零]+)(?:点(?![数个])|时(?![间长段]))"
    r"|午夜|正午|全天|另行通知|尚未确定|暂未确定|无固定时间|不定时|"
    r"\b(?:\d{1,2}\s*(?:a\.?m|p\.?m)|midnight|noon|unconfirmed|tbd|to be announced)\b", re.I)
_DURATION = re.compile(r"多久|多长时间|\bhow long (?:does|do|did|can|will|may|should|must)\b", re.I)
_GENERIC = re.compile(
    r"有效期|期限|时长|时间|多久|多长|可以|通常|一般|持续|需要|大约|多少|几年|几天|几个|每隔|"
    r"(?:为|是|有|能|约|的)(?=[几多])")
_HAN = re.compile(r"[\u3400-\u9fff]")
_UNIT = r"(?:个?百分点|%|(?:万亿|亿|百万|十万|万|千|百)?(?:美元|港元|欧元|日元|元))"
_SCALE = {"": 0, "百": 2, "千": 3, "万": 4, "十万": 5, "百万": 6, "亿": 8, "万亿": 12}
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_QUANTITY = re.compile(
    rf"(?<![\d.])(?P<sign>[+−负-][ \t]*)?(?P<value>{_NUMBER})(?!\d)(?:[ \t]*(?P<unit>{_UNIT}))?")
_SHORT_ANSWER = re.compile(rf"\s*(?:(?:回答|答案|答)\s*[:为]?\s*)?(?:约为?|是|为)?\s*(?:人民币)?\s*{_QUANTITY.pattern}\s*[。.!]?\s*")
_DECLARED = re.compile(rf"单位\s*[:=]\s*(?:人民币\s*)?({_UNIT})")
_DOWN = re.compile(
    r"(?:(?:下滑|下降|回落|减少|降低|下降幅度|降幅|跌幅|下跌)了?\s*(?:约|为)?"
    r"|\b(?:fell|decreased|declined|dropped|down)(?:\s+by)?)\s*$", re.I)
_FISCAL_YEAR = re.compile(
    r"(?<!\d)((?:19|20)\d{2})\s*年(?!\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*月|披露|发布|公告)")
_SENTENCE = re.compile(r"[\n。；;！!？?]")
_RELATIVE_PERIOD = re.compile(r"上年|上期|去年|前一[期年]|同期|当年|次年|上个|前年|翌年|下一?年")
_CURRENCIES = ("美元", "港元", "欧元", "日元", "元")


def _content(source):
    # Publication timestamps and file names are not evidence of an event time.
    return "\n".join(source.get(key) or "" for key in ("heading", "text", "parent_context"))


def time_gap(query, hits, sources):
    """Check explicit time requests against the excerpts actually sent or cited."""
    query = label_text(query)
    clock = _CLOCK_QUESTION.search(query)
    duration = duration_question(query) or _DURATION.search(query)
    if not clock and not duration:
        return None
    texts = [label_text(_content(source)) for source in sources]
    if clock and not any(_CLOCK.search(text) for text in texts):
        return "资料中没有可核对的具体钟点"
    if not duration:
        return None
    candidates = [text for text in texts if has_duration(text)]
    if not candidates:
        return "资料中没有可核对的时长"
    # Same organization, different property. Do not require lexical overlap for
    # a short topic, comparison, aliases in a different language or an ambiguous subject.
    company, topic, _ = general_company_topic(query, hits)
    if not company:
        return None
    words = {word for word in general_terms(_GENERIC.sub(" ", topic)) if len(word) == 2 and _HAN.match(word)}
    if (len(words) >= 2 and all(_HAN.search(text.replace(company, "")) for text in candidates)
            and not any(word in text for text in candidates for word in words)):
        return "资料提到了同一主体，但没有找到所问事项对应的时长"
    return None


def _fact(field, value):
    if field in ("published_date", "available_date", "可用日期"):
        return "published" if field == "published_date" else "available", date.fromisoformat(value)
    if field in ("published_at", "available_at", "发布时间", "可用时间"):
        return "published" if field in ("published_at", "发布时间") else "available", timestamp(value)
    return None


def _declared(text):
    for key, value, phrase, _ in text_time_evidence(text, {}):
        if DECLARATION.fullmatch(phrase):
            yield _fact(key, value)


def unsupported_dates(sections, excerpts):
    """A document date or a search ceiling cannot establish when something became available."""
    try:
        for section in sections:
            required = set(_declared(section["text"]))
            if not required:
                continue
            proven = set()
            for ref in section["citation_ids"]:
                source = excerpts[ref]
                proven.update(_declared(_content(source)))
                for record in (source, source.get("row_timing", {})):
                    for field, value in record.items():
                        if fact := _fact(field, value):
                            proven.add(fact)
            # Day-level claims may use the recorded local day, never the reverse.
            proven.update((kind, instant.date()) for kind, instant in tuple(proven) if isinstance(instant, datetime))
            if not required <= proven:
                return True
    except (TypeError, ValueError, OverflowError):
        return True
    return False


def _labels(between, previous):
    """Use explicit labels close to a number, keeping table rows and sentences separate."""
    year, metric = previous
    parts = _SENTENCE.split(between)
    if len(parts) > 1:
        year = metric = None
    clause = parts[-1][-160:]
    years = set(_FISCAL_YEAR.findall(clause))
    if years:
        year = next(iter(years)) if len(years) == 1 else None
    elif _RELATIVE_PERIOD.search(clause):
        year = None
    metrics = financial_measures(clause)
    if metrics:
        metric = next(iter(metrics)) if len(metrics) == 1 else None
    elif "|" not in clause:
        metric = None
    return year, metric


def _figures(text, *, table=False):
    """Compare signed monetary amounts and rates, allowing exact changes of scale."""
    text = unicodedata.normalize("NFKC", text)
    units = set(_DECLARED.findall(text)) if table else set()
    start, labels = 0, (None, None)
    for part in _QUANTITY.finditer(text):
        unit = part["unit"]
        prefix = text[max(0, part.start() - 24):part.start()].rstrip()
        if not unit:
            # Only cells with a single declared unit may omit their suffix.
            if (len(units) != 1 or not prefix.endswith((":", "|", "="))
                    or text[part.end():part.end() + 12].lstrip().startswith(tuple("年月日:/.-"))):
                continue
            unit = next(iter(units))
        labels = _labels(text[start:part.start()], labels)
        start = part.end()
        value = Decimal(part["value"].replace(",", ""))
        if (part["sign"] or "").strip() in ("−", "-", "负") or (not part["sign"] and unit.endswith(("%", "百分点")) and _DOWN.search(prefix)):
            value = value.copy_negate()
        if unit.endswith(("%", "百分点")):
            yield (unit.removeprefix("个"), value), labels
        else:
            name = next(currency for currency in _CURRENCIES if unit.endswith(currency))
            power = _SCALE[unit.removesuffix(name)]
            sign, digits, exponent = value.as_tuple()
            yield (name, Decimal((sign, digits, exponent + power))), labels


def unsupported_figures(sections, excerpts, *, query=""):
    """The amount, year and metric must agree within one cited observation when explicit."""
    for section in sections:
        claimed = set(_figures(section["text"]))
        if not claimed:
            continue
        # Models often return only "1.16亿元". Never assign question labels to
        # a comparison, an explanation, or an extra figure in a longer reply.
        if query and len(sections) == len(claimed) == 1 and _SHORT_ANSWER.fullmatch(unicodedata.normalize("NFKC", section["text"])):
            question = unicodedata.normalize("NFKC", query).rstrip("。!?; \t\n")
            if not _SENTENCE.search(question):
                amount, _ = next(iter(claimed))
                claimed = {(amount, _labels(question, (None, None)))}
        found = {}
        for ref in section["citation_ids"]:
            for amount, labels in _figures(_content(excerpts[ref]), table=True):
                found.setdefault(amount, set()).add(labels)
        for amount, (year, metric) in claimed:
            if not any((not year or not fy or year == fy) and (not metric or not label or metric == label)
                       for fy, label in found.get(amount, ())):
                return True
    return False
