"""Shared retrieval controls, pre-ranking filters and an optional local reranker."""
from __future__ import annotations

import math
import re
from array import array
from datetime import date

from pydantic import StrictFloat, TypeAdapter

from ..agent_service.contracts import ServiceError
from .companies import company_key, company_pattern, label_text

RETRIEVAL_MODES = ("auto", "lexical", "vector")
DATE_RANGE_FIELDS = ("document_date", "published", "available", "uploaded")
DATE_FILTERS = {f"{prefix}_{bound}" for prefix in DATE_RANGE_FIELDS for bound in ("from", "to")}
TEXT_FILTERS = {"filename": 200, "source": 1000, "company": 100, "industry": 100,
                "report_type": 100, "report_period": 100, "version": 32}
METADATA_FILTERS = DATE_FILTERS | TEXT_FILTERS.keys()
RRF_BASE = 60
SIGNALS = 3


def validate_options(*, limit, retrieval="auto", min_similarity=None, candidate_limit=None, rerank="off",
                     metadata_filters=None, score_threshold=None):
    """Check controls before any model call. Return normalized AND predicates."""
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ServiceError("INVALID_INPUT", "返回条数须为 1–20 的整数")
    if retrieval not in RETRIEVAL_MODES:
        raise ServiceError("INVALID_INPUT", "检索方式无效")
    if rerank not in ("off", "local"):
        raise ServiceError("INVALID_INPUT", "重排方式须为 off 或 local")
    if candidate_limit is not None and (type(candidate_limit) is not int or not limit <= candidate_limit <= 200):
        raise ServiceError("INVALID_INPUT", "候选数须为不小于返回条数且不超过 200 的整数")
    for value, name in ((min_similarity, "向量相似度"), (score_threshold, "融合分")):
        if value is not None and (type(value) not in (int, float) or not 0 <= value <= 1):
            raise ServiceError("INVALID_INPUT", f"{name}阈值须为 0 到 1 的数值")
    if min_similarity is not None and retrieval == "lexical":
        raise ServiceError("INVALID_INPUT", "关键词检索不使用向量相似度，请清除该阈值")
    if metadata_filters is None:
        return {}
    if not isinstance(metadata_filters, dict) or metadata_filters.keys() - METADATA_FILTERS:
        raise ServiceError("INVALID_INPUT", "元数据筛选字段无效")
    filters = {}
    for key, value in metadata_filters.items():
        if (not isinstance(value, str) or not value.strip() or len(value) > TEXT_FILTERS.get(key, 10)
                or any(ord(char) < 32 for char in value)):
            raise ServiceError("INVALID_INPUT", f"元数据筛选 {key} 的值无效")
        if key in DATE_FILTERS:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except ValueError:
                raise ServiceError("INVALID_INPUT", f"{key} 须为 YYYY-MM-DD") from None
        if key == "version" and not re.fullmatch("[0-9a-f]{32}", value):
            raise ServiceError("INVALID_INPUT", "版本筛选须填写文档版本 ID")
        filters[key] = value.strip()
    for key in DATE_RANGE_FIELDS:
        start, end = filters.get(key + "_from"), filters.get(key + "_to")
        if start and end and start > end:
            raise ServiceError("INVALID_INPUT", f"{key} 筛选开始日期不能晚于结束日期")
    return filters


def metadata_matches(row, meta, filters):
    """A version predicate may narrow the visible version but cannot select an obsolete one."""
    if not filters:
        return True
    if "version" in filters and row["doc"] != filters["version"]:
        return False
    for key, value in (("filename", row["filename"]), ("source", meta.get("source") or "")):
        if key in filters and company_key(filters[key]) not in company_key(value):
            return False
    for key, field in (("company", "companies"), ("industry", "industries")):
        if key in filters and company_key(filters[key]) not in {company_key(name) for name in meta.get(field, ())}:
            return False
    for key in ("report_type", "report_period"):
        if key in filters and company_key(filters[key]) != company_key(meta.get(key) or ""):
            return False
    dates = {"document_date": meta.get("document_date"), "uploaded": row["uploaded"],
             "available": meta.get("available_date"), "published": meta.get("legacy", meta).get("published_at")}
    for key, raw in dates.items():
        # Preserve each recorded offset's civil date, as the ingestion form does.
        value = (raw or "")[:10]
        start, end = filters.get(key + "_from"), filters.get(key + "_to")
        if (start and value < start) or (end and (not value or value > end)):
            return False
    return True


COMPANY_SUFFIX = re.compile(r"(股份有限公司|有限责任公司|有限公司|股份公司|集团公司|集团|控股)$")


def company_names(name):
    """Prefer the exact registered label. Also accept its unambiguous legal stem."""
    name = label_text(name)
    head = COMPANY_SUFFIX.sub("", name)
    return (name, head) if len(head) >= 3 and head != name else (name,)


def contains_company(row, name):
    labels = {company_key(item) for item in row["metadata"]["companies"]}
    if labels == {company_key(name)}:
        return True
    # In a shared file a label alone cannot bind an arbitrary row to an issuer.
    return any(company_pattern(form).search(label_text(value))
               for form in company_names(name) for value in (row.get("heading") or "", row["text"]))


def _unit_vector(vector):
    try:
        # hypot cannot be close to one when it includes an infinity or NaN.
        return (isinstance(vector, list) and all(type(n) is float or type(n) is int for n in vector)
                and math.isclose(math.hypot(*vector), 1., abs_tol=1e-5))
    except OverflowError:
        return False


def checked_query(vectors, dimension):
    if not isinstance(vectors, list) or len(vectors) != 1 or not _unit_vector(vectors[0]):
        raise ServiceError("EMBEDDING_INVALID", "查询向量数量或数值无效")
    if len(vectors[0]) != dimension:
        raise ServiceError("EMBEDDING_DIMENSION", "查询向量与索引维度不匹配")
    return vectors[0]


_STORED_VECTOR = TypeAdapter(list[StrictFloat])


def checked_vectors(records, ids, dimension):
    """Corrupt or incomplete generations must not contribute partial rankings."""
    vectors = {}
    try:
        for cid, raw in records:
            # Parse and validate numeric elements together. Reject strings and
            # booleans, including when they would coerce to a unit vector.
            vector = _STORED_VECTOR.validate_json(raw)
            if len(vector) != dimension or not math.isclose(math.hypot(*vector), 1., abs_tol=1e-5):
                raise ValueError
            # Retain double precision without a separate Python object per coordinate.
            vectors[cid] = array("d", vector)
        if vectors.keys() != ids:
            raise ValueError
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ServiceError("EMBEDDING_INVALID", "向量索引缺失或损坏，请重建索引") from None
    return vectors


def relative_score(score):
    """Match the workflow's historical threshold scale, independent of retrieval mode."""
    return min(1., score * (RRF_BASE + 1) / SIGNALS)


_REFERENCE = re.compile(r"详见|参见|另见|待确认|后续答复|提纲|提问汇总|会议关注|目录|table of contents|\bsee also\b", re.I)
_QUESTION = re.compile(r"[?？]|多少|如何|怎样|何时|多长|为何|哪些|什么|\b(?:how|what|when|why|where)\b", re.I)
_CALENDAR_DATE = re.compile(
    r"(?<!\d)(?:(?:(?:19|20)\d\d|[一二][〇零一二三四五六七八九]{3}(?=年))(?!\d)"
    r"(?:\s*年(?:\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*[日号])?)?"
    r"|(?:[./-]\d{1,2}){2}(?!\d)|[/-]\d{1,2}(?!\d)"
    r"|(?![.,]\d|\s*[%％万亿千百元股家个吨台件天周小时]))"
    r"|\d{1,2}\s*月\s*\d{1,2}\s*[日号])"
    r"(?:[T ]\d{1,2}:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)?)?", re.I)
_REPORT_PERIOD = re.compile(r"(?<![a-z])(?:Q[1-4]|H[12])(?![a-z\d])|(?:第\s*)?[一二三四1-4]\s*季度", re.I)
_VALUE = re.compile(r"\d|[一二三四五六七八九十百千万两]+[天周月年次个台吨元]")
_PROCESS = re.compile(r"先.+(?:再|然后)|第一步|依次|首先|步骤|\b(?:first|then|next)\b", re.I)


def mask_dates(text):
    """Keep one marker per date for range checks. Preserve amounts like 2024 万元."""
    return _REPORT_PERIOD.sub(" ", _CALENDAR_DATE.sub("\x00", text))


def _rerank(item, query_words):
    """Rescore locally using content support. All components stay on a 0–1 scale."""
    text = item["text"]
    coverage = len(item["matched_terms"]) / max(1, len(query_words))
    similarity = max(0., item["ranking"]["vector_similarity"] or 0.)
    # Use keyword coverage OR semantic evidence to keep cross-language matches.
    support = max(coverage, similarity)
    reasons = []
    if coverage:
        reasons.append(f"查询词覆盖 {coverage:.0%}")
    if similarity:
        reasons.append(f"语义相似度 {similarity:.3f}")
    score = .4 * relative_score(item["score"]) + .35 * support
    if _VALUE.search(mask_dates(text)):
        score += .12
        reasons.append("包含数值")
    if _PROCESS.search(text):
        score += .08
        reasons.append("包含操作步骤")
    if item["anchored"]:
        score += .05
        reasons.append("主体匹配")
    if _REFERENCE.search(text):
        score *= .65
        reasons.append("目录或转引降权")
    if _QUESTION.search(text) and not _PROCESS.search(text):
        score *= .8
        reasons.append("疑问句降权")
    item["rerank_score"] = round(score, 6)
    item["rerank_reasons"] = reasons


def ranked_candidates(results, *, limit, candidate_limit, rerank, query_words):
    """Keep full RRF diagnostics, with a bounded second pass when requested."""
    results.sort(key=lambda hit: (not hit["anchored"], -hit["score"], -(hit["ranking"]["vector_similarity"] or 0.), hit["chunk_id"]))
    if candidate_limit is None and rerank == "local":
        candidate_limit = min(200, max(20, limit * 4))
    if candidate_limit is not None:
        results = results[:candidate_limit]
    for position, hit in enumerate(results, start=1):
        hit.update(fused_rank=position, rerank_rank=None, rerank_score=None)
        if rerank == "local":
            _rerank(hit, query_words)
    if rerank == "local":
        results.sort(key=lambda hit: (not hit["anchored"], -hit["rerank_score"], hit["fused_rank"]))
        for position, hit in enumerate(results, start=1):
            hit["rerank_rank"] = position
    return results, candidate_limit
