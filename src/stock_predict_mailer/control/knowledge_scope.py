"""Shared retrieval boundaries for the console, analysis, workflows and A2A."""
from __future__ import annotations

import asyncio
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time
from itertools import zip_longest
from time import perf_counter

from ..agent_service.contracts import ServiceError, utcnow
from ..core import timestamp
from ..private_knowledge.parsing import FORMATS
from ..private_knowledge.retrieval import RETRIEVAL_MODES, validate_options
from ..private_knowledge.service import stock_codes
from .market_feed import SHANGHAI

MAX_LIBRARIES = 4
FILTERS = ("start_date", "stock_code", "entity", "topic", "document_format", "metadata_filters")
RANKING = ("score_threshold", "min_similarity", "candidate_limit", "rerank")
SEARCH_FIELDS = {*FILTERS, *RANKING, "limit", "preset", "retrieval", "as_of", "cutoff_at"}


def bindings(kb, owner, libraries):
    """Resolve every ID before the first cache, embedding, history or search call."""
    if (not isinstance(libraries, list) or not 1 <= len(libraries) <= MAX_LIBRARIES
            or any(not isinstance(item, str) or not re.fullmatch(r"default|[0-9a-f]{32}", item) for item in libraries)
            or len(libraries) != len(set(libraries))):
        raise ServiceError("INVALID_INPUT", f"请选择 1 至 {MAX_LIBRARIES} 个不同的知识库")
    return {library: kb.library_owner(owner, library) for library in libraries}


def selected(request):
    return request.get("knowledge_libraries") or [request.get("knowledge_library", "default")]


def prepare(kb, request, raw):
    """The round grant must stand on its own. Never inherit it from conversation state."""
    if not request.get("knowledge_query", "").strip():
        if request.get("knowledge_query") or request.get("knowledge_options") or request.get("role_knowledge") or request.get("knowledge_libraries"):
            raise ServiceError("INVALID_INPUT", "本轮知识检索需要非空查询")
        return
    libraries = selected(request)
    if "knowledge_libraries" in raw and request["knowledge_libraries"] is None:
        raise ServiceError("INVALID_INPUT", "已指定本轮知识库时须提供非空列表")
    if "knowledge_library" in raw and request["knowledge_library"] != libraries[0]:
        raise ServiceError("INVALID_INPUT", "主知识库必须位于本轮知识库列表首位")
    request["knowledge_library"] = libraries[0]
    resolved = bindings(kb, request["_knowledge_owner"], libraries)
    grants = request.get("role_knowledge", {})
    if grants and not request.get("knowledge_to_model"):
        raise ServiceError("PERMISSION_DENIED", "向本机角色提供资料前，请明确授权本轮模型使用知识证据")
    for scope in grants.values():
        if not scope or len(scope) != len(set(scope)) or not set(scope) <= set(libraries):
            raise ServiceError("PERMISSION_DENIED", "角色仅可选择本轮已选知识库的非空子集，不允许重复")
    options = request.get("knowledge_options", {})
    if options:
        validate_search(options)
        if "candidate_limit" in options or "min_similarity" in options:
            profiles = [kb.profile(namespace) for namespace in resolved.values()]
            for profile in profiles:
                validate_search({"retrieval": profile["retrieval"], **options}, limit=min(profile["top_k"], profiles[0]["top_k"]))


def check_model_targets(request, targets):
    """Compare the browser's approved model revisions to the frozen per-role bindings."""
    if not request.get("knowledge_to_model") or not request.get("knowledge_query"):
        raise ServiceError("INVALID_INPUT", "模型接收范围只用于已授权的本轮知识检索")
    main = request.get("_model_admission")
    recipients = {"main": {key: main.get(key) for key in ("id", "config_revision")} if main else None}
    for role in request.get("role_knowledge", {}):
        recipients[role] = request["_role_models"][role]
    if targets != recipients:
        raise ServiceError("MODEL_PROFILE_CHANGED", "本轮资料接收模型已变化，请刷新配置并重新确认资料授权")


def _day(raw):
    try:
        if date.fromisoformat(raw).isoformat() == raw:
            return raw
    except (TypeError, ValueError):
        pass
    raise ServiceError("INVALID_INPUT", "日期须为 YYYY-MM-DD")


def explicit_cutoff(options):
    if "as_of" in options:
        _day(options["as_of"])
    if "cutoff_at" not in options:
        return None
    try:
        instant = timestamp(options["cutoff_at"])
    except (TypeError, ValueError, OverflowError):
        raise ServiceError("INVALID_INPUT", "资料截止时刻须包含有效时区") from None
    if options.get("as_of", instant.date().isoformat()) != instant.date().isoformat():
        raise ServiceError("INVALID_INPUT", "资料日期与截止时刻不一致")
    return instant


def window(options, ceiling, *, prior_day_only=False, prediction=False):
    """Resolve unzoned research days in Beijing time, or the prediction's evaluation zone."""
    explicit = explicit_cutoff(options)
    as_of = options.get("as_of")
    if explicit is not None:
        if explicit > ceiling:
            raise ServiceError("INVALID_INPUT", "资料截止时刻不能晚于预测或当前时刻")
        # A later local date in a caller-selected offset cannot advance a prediction's date-only gate.
        if prediction:
            try:
                explicit = explicit.astimezone(ceiling.tzinfo)
            except OverflowError:
                raise ServiceError("INVALID_INPUT", "资料截止时刻超出预测时区范围") from None
        return {"as_of": explicit.date().isoformat(), "cutoff_at": explicit.isoformat(), "prior_day_only": True}
    if not prediction:
        ceiling = ceiling.astimezone(SHANGHAI)
    today = ceiling.date().isoformat()
    if as_of and as_of > today:
        raise ServiceError("INVALID_INPUT", "资料截止日期不能晚于预测或当前日期")
    if as_of and as_of < today:
        # The source's local date can still be yesterday after the research day ended.
        # Compare precise evidence to an absolute instant even for a completed day.
        ceiling = datetime.combine(date.fromisoformat(as_of), time.max, tzinfo=ceiling.tzinfo)
        prior_day_only = False
    return {"as_of": ceiling.date().isoformat(), "cutoff_at": ceiling.isoformat(), "prior_day_only": prior_day_only}


def validate_search(options, *, limit=1):
    """Validate optional round overrides before admitting a task or sending any queries."""
    if not isinstance(options, dict) or set(options) - SEARCH_FIELDS or any(value is None for value in options.values()):
        raise ServiceError("INVALID_INPUT", "知识检索包含未登记或空的设置")
    explicit = explicit_cutoff(options)
    end = options.get("as_of") or (explicit.date().isoformat() if explicit else None)
    if "start_date" in options and _day(options["start_date"]) > (end or "9999-12-31"):
        raise ServiceError("INVALID_INPUT", "起始日期不能晚于截止日期")
    preset = options.get("preset", "stock")
    if preset not in ("stock", "general") or options.get("retrieval", "auto") not in RETRIEVAL_MODES:
        raise ServiceError("INVALID_INPUT", "知识检索场景或检索方式无效")
    if "document_format" in options:
        fmt = options["document_format"]
        if not isinstance(fmt, str) or ("." + fmt) not in FORMATS:
            raise ServiceError("INVALID_INPUT", "知识资料格式无效")
    for key, cap in (("entity", 200), ("topic", 100), ("stock_code", 80)):
        if key in options and (not isinstance(options[key], str) or not 1 <= len(options[key].strip()) <= cap):
            raise ServiceError("INVALID_INPUT", f"知识检索筛选项 {key} 须为 1 至 {cap} 字")
    if "stock_code" in options and (preset != "stock" or not stock_codes(options["stock_code"], explicit=True)):
        raise ServiceError("INVALID_INPUT", "请在股票研究模式填写有效股票代码")
    limit = options.get("limit", limit)
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ServiceError("INVALID_INPUT", "检索数量须为 1 至 20 的整数")
    validate_options(limit=limit, **{k: options[k] for k in (*RANKING, "metadata_filters", "retrieval") if k in options})


def ranked_rows(batches):
    """Interleave library ranks without assuming comparable similarity scales."""
    seen = set()
    for row in zip_longest(*batches):
        for match in row:
            if match is not None:
                library, hit = match
                key = (hit["source_hash"], hit["citation_id"].rsplit(":", 1)[-1], hit["text"])
                if key not in seen:
                    yield library, hit
                    seen.add(key)


def library_receipt(library, profile, result):
    warnings = list(dict.fromkeys(result.get("warnings", ())))
    return {"id": library, "name": profile["name"], "retrieval": result.get("retrieval_mode"),
            "candidates": len(result.get("results", ())), "elapsed_ms": result.get("elapsed_ms"),
            "warnings": [value[:200] for value in warnings[:4]]}


def verify_hits(kb, owner, result, *, libraries=None):
    """Single-library callers may already hold a namespace. Multi-library callers must pass the root identity."""
    grouped = defaultdict(list)
    for hit in result["results"]:
        grouped[hit.get("library_id", "default")].append(hit)
    if libraries is not None:
        if not set(grouped) <= set(libraries):
            raise ServiceError("FORBIDDEN", "资料来源超出本轮授权知识库")
        resolved = bindings(kb, owner, libraries)
    for library, hits in grouped.items():
        namespace = owner if libraries is None else resolved[library]
        kb.check_hits(namespace, hits, as_of=result["as_of"], cutoff_at=result.get("cutoff_at"),
                      prior_day_only=result.get("prior_day_only", False))


def withhold(result):
    """Remove excerpts and all potentially derived data when an identity becomes stale."""
    safe = {key: result[key] for key in ("as_of", "cutoff_at", "prior_day_only", "limit", "preset") if key in result}
    result.clear()
    result.update(safe, status="unavailable", results=[], groups=[], logical_total=0, relations=[], anchors=[],
                  warnings=["资料版本或访问权限已变化，请重新检索。"])


class EvidenceGuard:
    """A per-execution check. Neither the callback nor the owner is persisted in a report."""

    def __init__(self, kb, request, result, *, role=None, authorize=None):
        self.kb = kb
        self.role = role
        self.owner = request["_knowledge_owner"]
        self.libraries = selected(request) if role is None else request["role_knowledge"][role]
        self.result = result
        self.authorize = authorize

    def check(self):
        if self.authorize:
            self.authorize()
        try:
            verify_hits(self.kb, self.owner, self.result, libraries=self.libraries)
        except ServiceError as exc:
            if exc.code not in ("NOT_FOUND", "FORBIDDEN"):
                raise
            raise ServiceError("KNOWLEDGE_CHANGED", "资料版本或访问授权已变化，请重新检索后再运行") from None

    async def __call__(self):
        await asyncio.to_thread(self.check)


async def check_bound(budget):
    if guard := getattr(budget, "knowledge_guard", None):
        await guard()


def _combine(items, limit):
    """Keep full passages for the UI and analysis, linking groups by immutable document ID."""
    batches = [[(library, hit) for hit in result["results"]] for library, _, result in items]
    names = {library: profile["name"] for library, profile, _ in items}
    sources = {group["document_id"]: group for _, _, result in items for group in result["groups"]}
    selected = []
    for library, hit in ranked_rows(batches):
        selected.append({**hit, "library_id": library, "library_name": names[library],
                         "source_version": hit["document_id"], "combined_rank": len(selected) + 1})
        if len(selected) == limit:
            break
    counts = Counter(hit["document_id"] for hit in selected)
    groups = {}
    for hit in selected:
        did = hit["document_id"]
        if did not in groups:
            groups[did] = {**sources[did], "library_id": hit["library_id"], "library_name": hit["library_name"],
                           "best_citation": hit["citation_id"], "shown": counts[did]}
    chosen = {hit["chunk_id"] for hit in selected}
    modes = {result["retrieval_mode"] for _, _, result in items}
    receipts = [library_receipt(*item) for item in items]
    for receipt in receipts:
        receipt["shown"] = sum(hit["library_id"] == receipt["id"] for hit in selected)
    first = items[0][2]
    by_library = [{"id": library, **result.get("diagnostics", {})} for library, _, result in items]
    totals = {key: sum(row.get(key, 0) for row in by_library)
              for key in ("candidate_count", "eligible_chunks", "threshold_excluded", "keyword_matches", "vector_matches")}
    diagnostics = {"libraries": by_library, "rerank": by_library[0].get("rerank"), **totals}
    if not selected:
        reasons = list(dict.fromkeys(row["reason"] for row in by_library if row.get("reason")))
        diagnostics["reason"] = "、".join(reasons) or "所选知识库没有可用证据"
        diagnostics["reason_code"] = by_library[0].get("reason_code") if len(reasons) == 1 else "NO_MATCHES"
    return {
        **{key: first[key] for key in ("query", "preset", "as_of", "start_date", "cutoff_at", "prior_day_only", "aliases") if key in first},
        "library_id": items[0][0], "libraries": list(names), "library_receipts": receipts, "limit": limit,
        "results": selected, "groups": list(groups.values()), "domains": None,
        "logical_total": sum(result["logical_total"] for _, _, result in items),
        "retrieval_mode": next(iter(modes)) if len(modes) == 1 else "mixed",
        "relations": [{**edge, "library_id": library} for library, _, result in items
                      for edge in result["relations"] if edge["chunk"] in chosen],
        "anchors": [{**anchor, "library_id": library} for library, _, result in items for anchor in result.get("anchors", ())],
        "warnings": [f"{profile['name']} · {value}" for _, profile, result in items for value in result["warnings"]],
        "diagnostics": diagnostics,
    }


def search_libraries(kb, owner, libraries, data, *, answer=False, record=False):
    """Search one authorized scope. One explicit top K bounds the final result across all libraries."""
    started = perf_counter()
    resolved = bindings(kb, owner, libraries)
    primary = resolved[libraries[0]]
    profiles = {library: kb.profile(namespace) for library, namespace in resolved.items()}
    limit = data.get("limit", profiles[libraries[0]]["top_k"])
    options = {**data, "limit": limit}
    if "as_of" not in options and "cutoff_at" not in options:
        options.update(window(options, utcnow()))
    requests = {}
    for library in resolved:
        profile = profiles[library]
        current = {**options, "retrieval": options.get("retrieval", profile["retrieval"])}
        if "limit" not in data:
            current["limit"] = min(profile["top_k"], limit)
        validate_options(**{key: current[key] for key in ("limit", "retrieval", "metadata_filters", *RANKING)
                            if key in current})
        requests[library] = current
    items = [(library, profiles[library], kb.search(namespace, **requests[library]))
             for library, namespace in resolved.items()]
    merged = _combine(items, limit)
    verify_hits(kb, owner, merged, libraries=libraries)
    merged["elapsed_ms"] = round((perf_counter() - started) * 1000, 3)
    if record:
        kb.record_recall(primary, {**data, "limit": limit, "libraries": libraries}, merged)
    return kb.summarize(merged) if answer else merged
