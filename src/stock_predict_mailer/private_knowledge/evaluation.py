"""Offline scoring of the retrieval path against a reviewed case set.

M9 exists because "the corpus is imported" and "questions get answered" are
different claims. This module turns annotated queries into one repeatable number,
with three properties that matter more than the number itself:

* **No model judges relevance.** A case names the version slots, domains and terms
  it expects; scoring is string matching over what ``search()`` actually returned.
  A second model would add variance exactly where the measurement is needed least.
* **A missing document is not a missed document.** When the expected slot is absent
  from the corpus the case is reported as ``blocked`` and excluded from the rate,
  because an empty shelf and a bad index need opposite fixes.
* **Point-in-time filtering is asserted, not sampled.** Every returned chunk must be
  available at the case's ``as_of``. A leak fails the run (``unsafe``) instead of
  quietly lowering the pass rate, since a leak means the conclusion of a backtest
  cannot be reproduced at all.

Thresholds are the operator's, not this module's: a case set is a contract about
what the corpus must answer, so the default 0.7 mirrors the seed-corpus acceptance
line rather than anything measured here.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter

from ..agent_service.contracts import ServiceError, utcnow
from ..core import timestamp
from ..knowledge_api import open_store
from .availability import visible_version
from .parsing import FORMATS
from .retrieval import RETRIEVAL_MODES, validate_options
from .service import _window, day, domain, stock_codes

CASE_KEYS = {"id", "query", "as_of", "start_date", "stock_code", "entity", "preset", "retrieval", "expect", "note", "critical"}
EXPECT_KEYS = {"logical", "domains", "keywords", "min_results", "min_recall", "relation", "inference", "conflict", "no_hits"}
FILTERS = ("as_of", "start_date", "stock_code", "entity", "retrieval")
EXTENDED = ("metadata_filters", "topic", "document_format", "cutoff_at", "prior_day_only",
            "rerank", "candidate_limit", "min_similarity", "score_threshold")
MAX_CASES = 500
TOP_SHOWN = 3


def squash(value):
    # Chinese retrieval text may carry the spaces a PDF extractor inserted, so a
    # keyword check that respects whitespace would fail on a correct hit.
    return re.sub(r"\s+", "", str(value)).casefold()


def _strings(value, label):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ServiceError("INVALID_INPUT", f"{label} 须为非空字符串列表")
    return [item.strip() for item in value]


def _load(path, *, with_version=False):
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError:
        raise ServiceError("INVALID_INPUT", f"用例文件不可读：{path}") from None
    except ValueError as exc:
        raise ServiceError("INVALID_INPUT", f"用例文件不是合法 JSON：{exc}") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), list):
        raise ServiceError("INVALID_INPUT", '用例文件顶层须为 {"cases": [...]}')
    unknown = set(raw) - {"version", "cases", "note"}
    if unknown:
        raise ServiceError("INVALID_INPUT", f"用例文件含未知字段：{'、'.join(sorted(unknown))}")
    if not raw["cases"]:
        raise ServiceError("INVALID_INPUT", "用例文件没有任何用例")
    if len(raw["cases"]) > MAX_CASES:
        raise ServiceError("INVALID_INPUT", f"用例超过 {MAX_CASES} 条")
    version = raw.get("version", 1)
    if type(version) is not int or version not in (1, 2):
        raise ServiceError("INVALID_INPUT", "评测用例 version 须为 1 或 2")
    return (version, raw["cases"]) if with_version else raw["cases"]


def _case(number, raw, default_as_of, *, version=1, limit=1, override=None):
    """Validate one case strictly; a typo in a key would otherwise score as a miss."""
    if not isinstance(raw, dict):
        raise ServiceError("INVALID_INPUT", f"第 {number} 条用例须为对象")
    keys = CASE_KEYS.union(EXTENDED) if version == 2 else CASE_KEYS
    unknown = set(raw) - keys
    if unknown:
        raise ServiceError("INVALID_INPUT", f"第 {number} 条用例含未知字段：{'、'.join(sorted(unknown))}；允许 {', '.join(sorted(keys))}")
    ident, query = raw.get("id"), raw.get("query")
    if not isinstance(ident, str) or not ident.strip():
        raise ServiceError("INVALID_INPUT", f"第 {number} 条用例缺少 id")
    if not isinstance(query, str) or not query.strip():
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 缺少 query")
    expect = raw.get("expect", {})
    if not isinstance(expect, dict):
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 expect 须为对象")
    unknown = set(expect) - EXPECT_KEYS
    if unknown:
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 expect 含未知字段：{'、'.join(sorted(unknown))}")
    no_hits = expect.get("no_hits", False)
    if type(no_hits) is not bool or (no_hits and set(expect) != {"no_hits"}):
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 no_hits 须为布尔值，设为 true 时不能混用其他期望")
    logical, domains = _strings(expect.get("logical"), f"用例 {ident} 的 logical"), _strings(expect.get("domains"), f"用例 {ident} 的 domains")
    if not (no_hits or logical or domains):
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 expect 至少要有 logical 或 domains，否则任何结果都算命中")
    minimum = expect.get("min_results", 1)
    if type(minimum) is not int or minimum < 0:
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 min_results 须为非负整数")
    recall = expect.get("min_recall", 1.0 if logical else 0.0)
    if type(recall) not in (int, float) or not 0 <= recall <= 1:
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 min_recall 须在 0 到 1 之间")
    for key in ("relation", "inference", "conflict"):
        if expect.get(key) is not None and not isinstance(expect[key], bool):
            raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 {key} 须为布尔值")
    preset = raw.get("preset", "stock")
    if preset not in ("general", "stock"):
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 preset 须为 general 或 stock")
    modes = RETRIEVAL_MODES if version == 2 else ("auto", "lexical")
    if "retrieval" in raw and raw["retrieval"] not in modes:
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 retrieval 须为 {'、'.join(modes)}")
    if type(raw.get("critical", False)) is not bool or not isinstance(raw.get("note", ""), str):
        raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 critical 须为布尔值，note 须为字符串")
    case = {"id": ident.strip(), "query": query.strip(), "note": (raw.get("note") or "").strip(), "preset": preset,
            "critical": bool(raw.get("critical")),
            "expect": {"no_hits": no_hits, "logical": logical, "domains": domains, "keywords": _strings(expect.get("keywords"), f"用例 {ident} 的 keywords"),
                       "min_results": minimum, "min_recall": float(recall), "relation": bool(expect.get("relation")),
                       "inference": bool(expect.get("inference")), "conflict": bool(expect.get("conflict"))}}
    for key in FILTERS:
        if raw.get(key) is not None:
            if not isinstance(raw[key], str) or not raw[key].strip():
                raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 {key} 须为非空字符串")
            value = raw[key].strip()
            # Validated here rather than inside search(): one malformed case should not
            # abort a run that is otherwise fine, and the message should name the case.
            if key == "stock_code" and (preset != "stock" or not stock_codes(value, explicit=True)):
                raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 stock_code 仅适用于股票研究且须为有效代码：{value}")
            if key == "entity" and len(value) > 200:
                raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 entity 超过 200 字符")
            case[key] = day(value) if key in ("as_of", "start_date") else value
    case.setdefault("as_of", default_as_of)
    if override is not None:
        case["retrieval"] = override
    if version == 2:
        case.update({key: raw[key] for key in EXTENDED if raw.get(key) is not None})
        if "topic" in case and (not isinstance(case["topic"], str) or not 1 <= len(case["topic"].strip()) <= 100):
            raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 topic 须为 1–100 字符")
        if "document_format" in case and (not isinstance(case["document_format"], str) or "." + case["document_format"] not in FORMATS):
            raise ServiceError("INVALID_INPUT", f"用例 {ident} 的 document_format 无效")
        try:
            _window(case["as_of"], case.get("cutoff_at"), case.get("prior_day_only", False))
            validate_options(limit=limit, retrieval=case.get("retrieval", "auto"),
                             metadata_filters=case.get("metadata_filters"), rerank=case.get("rerank", "off"),
                             candidate_limit=case.get("candidate_limit"), min_similarity=case.get("min_similarity"),
                             score_threshold=case.get("score_threshold"))
        except ServiceError as exc:
            raise ServiceError("INVALID_INPUT", f"用例 {ident} 的检索参数无效：{exc.message}") from None
    return case


def _match(logical, expected):
    # A slot is written as a full name in the case, but a prefix is enough: one corpus
    # holds quarterly reports, and listing all five in every case is busywork.
    stem = expected.rstrip("/")
    return squash(logical) == squash(stem) or squash(logical).startswith(squash(stem) + "/")


def _corpus(kb, owner):
    """Slot -> the version that decides whether the corpus can answer at all."""
    with kb.db() as con:
        rows = con.execute("""SELECT d.logical,d.status,d.active,d.step,
            EXISTS(SELECT 1 FROM chunks c WHERE c.owner=d.owner AND c.doc=d.id) AS populated
            FROM documents d WHERE d.owner=? AND d.step!='attachment'
            AND NOT EXISTS(SELECT 1 FROM library_options o WHERE o.owner=d.owner AND o.archived=1)
            ORDER BY d.uploaded,d.id""", (owner,)).fetchall()
    found = {}
    for row in rows:
        current = found.get(row["logical"])
        # The active version is what search() can actually reach. A newer upload that
        # is still pending must not make the slot look unavailable, and a slot with no
        # active version at all keeps its status so the report can say why.
        if current is None or not current["active"]:
            status = row["status"]
            if row["active"] and status == "ready":
                if row["step"] != "indexed":
                    status = row["step"]
                elif not row["populated"]:
                    status = "no_searchable_chunks"
            found[row["logical"]] = {"status": status, "active": bool(row["active"])}
    return found


def _resolution(case, corpus):
    """Why the expected slot cannot be retrieved, or None when the corpus has it."""
    expect = case["expect"]
    if expect["no_hits"]:
        if any(state["active"] and state["status"] == "ready" for state in corpus.values()):
            return None
        return [{"logical": None, "status": "no_searchable_documents", "detail": "零命中用例需要已发布的对照语料"}]
    if not expect["logical"]:
        # A domain-only case still has a factual precondition: that domain must hold
        # something searchable. Without this check an empty workspace would score as
        # a retrieval miss, which points the operator at the index instead of the shelf.
        inside = {slot: state for slot, state in corpus.items() if domain(slot) in expect["domains"]}
        usable = [state for state in inside.values() if state["active"] and state["status"] == "ready"]
        if not usable:
            return [{"logical": "/".join(expect["domains"]),
                     "status": next(iter(inside.values()))["status"] if inside else "absent",
                     "detail": "期望域内没有可检索的资料"}]
        return None
    missing = []
    for expected in expect["logical"]:
        hits = {slot: state for slot, state in corpus.items() if _match(slot, expected)}
        live = [state for state in hits.values() if state["active"]]
        if not hits:
            missing.append({"logical": expected, "status": "absent", "detail": "语料里没有该槽位"})
        elif not live:
            missing.append({"logical": expected, "status": next(iter(hits.values()))["status"], "detail": "该槽位没有活动版本"})
        elif not any(state["status"] == "ready" for state in live):
            missing.append({"logical": expected, "status": live[0]["status"], "detail": "当前版本已停用或没有可检索的分段"})
    return missing or None


def _leaks(items, as_of, *, cutoff_at=None, prior_day_only=False):
    """Chunks that should have been excluded by the point-in-time filter."""
    found = []
    try:
        cutoff = timestamp(cutoff_at) if cutoff_at is not None else None
        valid_window = cutoff is None or cutoff.date().isoformat() == as_of
    except (ValueError, TypeError, OverflowError):
        cutoff, valid_window = None, False
    for item in items:
        meta = item.get("metadata")
        if not valid_window or visible_version(meta, as_of, cutoff, prior_day_only) is None:
            meta = meta if isinstance(meta, dict) else {}
            found.append({"citation_id": item["citation_id"], "available_date": meta.get("available_date"),
                          "document_date": meta.get("document_date"), "as_of": as_of,
                          **({"data_date": meta["data_date"]} if meta.get("data_date") else {}),
                          **({"cutoff_at": cutoff_at} if cutoff_at else {})})
    return found


def _ranking(items, expect, limit):
    """One gain per expected slot (or domain), even when multiple passages match."""
    wanted = expect["logical"] or expect["domains"]
    if not wanted:
        return {"mrr": None, "precision_at_k": None, "ndcg_at_k": None}
    seen, gains = set(), []
    for item in items:
        if expect["logical"]:
            matched = {slot for slot in wanted if _match(item["logical"], slot)}
        else:
            matched = {domain(item["logical"])}.intersection(wanted)
        gains.append(int(bool(matched - seen)))
        seen.update(matched)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(limit, len(set(wanted)))))
    return {"mrr": 1 / (gains.index(1) + 1) if any(gains) else 0.,
            "precision_at_k": sum(gains) / limit,
            "ndcg_at_k": sum(g / math.log2(i + 2) for i, g in enumerate(gains)) / ideal}


def _invalid_citations(kb, owner, items, window):
    if not items:
        return []
    try:
        kb.check_hits(owner, items, **window)
        return []
    except ServiceError:
        # Isolate the broken entries only on failure so a healthy run needs one snapshot.
        invalid = []
        for hit in items:
            try:
                kb.check_hit(owner, hit, **window)
            except ServiceError:
                invalid.append(hit["citation_id"])
        return invalid


def _score(kb, owner, case, *, limit, answer):
    filters = {"preset": case["preset"], **{key: case[key] for key in FILTERS + EXTENDED if key in case}}
    started = perf_counter()
    found = kb.answer(owner, case["query"], limit=limit, **filters) if answer else kb.search(owner, case["query"], limit=limit, **filters)
    elapsed_ms = round((perf_counter() - started) * 1000, 3)
    items, expect = found["results"], case["expect"]
    if found["retrieval_mode"] == "unavailable" and not items:
        return {"id": case["id"], "query": case["query"], "critical": case["critical"], "status": "blocked",
                "gold_missing": [{"logical": None, "status": "vector_unavailable", "detail": "纯向量检索不可用，无法评测"}]}
    window = {"as_of": case["as_of"], "cutoff_at": case.get("cutoff_at", found.get("cutoff_at")),
              "prior_day_only": case.get("prior_day_only", False) or found.get("prior_day_only", False)}
    invalid = _invalid_citations(kb, owner, items, window)
    leaks = _leaks(items, **window)
    text = " ".join(squash(item["text"]) for item in items)
    hit_slots = [slot for slot in expect["logical"] if any(_match(item["logical"], slot) for item in items)]
    recall = len(hit_slots) / len(expect["logical"]) if expect["logical"] else None
    # Only the expectations the case actually declares are reported: a "mode: true"
    # row in a search-mode run would read as a check that passed rather than one that
    # never applied.
    checks = {"no_hits": not items} if expect["no_hits"] else {"results": len(items) >= expect["min_results"]}
    if expect["logical"]:
        checks["recall"] = recall >= expect["min_recall"]
    if expect["domains"]:
        checks["domain"] = any(domain(item["logical"]) in expect["domains"] for item in items)
    if expect["keywords"]:
        checks["keywords"] = all(squash(word) in text for word in expect["keywords"])
    if expect["relation"]:
        checks["relation"] = bool(found.get("relations"))
    if answer:
        checks["mode"] = found.get("mode") == "evidence_extract"
    if expect["inference"]:
        checks["inference"] = bool(found.get("inferences"))
    if expect["conflict"]:
        checks["conflict"] = bool(found.get("conflicts"))
    if invalid:
        checks["citations"] = False
    if leaks:
        checks["time_window"] = False
    return {"id": case["id"], "query": case["query"], "as_of": found["as_of"], "critical": case["critical"],
            "preset": found["preset"], "retrieval_mode": found["retrieval_mode"],
            "status": "pass" if all(checks.values()) else "fail", "checks": checks,
            **_ranking(items, expect, limit), "recall": recall, "elapsed_ms": elapsed_ms,
            "diagnostics": found.get("diagnostics", {}), "warnings": found["warnings"],
            "hit_slots": hit_slots, "missing_keywords": [word for word in expect["keywords"] if squash(word) not in text],
            "leaks": leaks, "citations": len(items), "invalid_citations": invalid,
            "top": [{"logical": item["logical"], "citation_id": item["citation_id"], "score": round(item["score"], 6),
                     "ranking": item["ranking"], "fused_rank": item.get("fused_rank"), "rerank_rank": item.get("rerank_rank"),
                     "rerank_score": item.get("rerank_score")} for item in items[:TOP_SHOWN]]}


def _rate(results):
    return round(sum(1 for item in results if item["status"] == "pass") / len(results), 3) if results else 0.0


def run(workspace, cases, *, principal="owner", limit=8, answer=False, threshold=0.7, as_of=None, retrieval=None, progress=True):
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ServiceError("INVALID_INPUT", "limit 须为 1–20")
    if type(threshold) not in (int, float) or not 0 <= threshold <= 1:
        raise ServiceError("INVALID_INPUT", "threshold 须在 0 到 1 之间")
    if retrieval is not None and retrieval not in RETRIEVAL_MODES:
        raise ServiceError("INVALID_INPUT", "retrieval 须为 auto、lexical 或 vector")
    default_as_of = day(as_of) if as_of else utcnow().date().isoformat()
    version, raw = _load(cases, with_version=True)
    seen, prepared = set(), []
    for number, item in enumerate(raw, start=1):
        case = _case(number, item, default_as_of, version=version, limit=limit, override=retrieval)
        if case["id"] in seen:
            raise ServiceError("INVALID_INPUT", f"用例 id 重复：{case['id']}")
        seen.add(case["id"])
        prepared.append(case)

    kb, owner = open_store(workspace, principal)
    corpus = _corpus(kb, owner)
    tell = (lambda text: print(text, file=sys.stderr)) if progress else (lambda text: None)
    results, blocked = [], []
    for case in prepared:
        missing = _resolution(case, corpus)
        if missing:
            blocked.append({"id": case["id"], "query": case["query"], "critical": case["critical"],
                            "status": "blocked", "gold_missing": missing})
            tell(f"[blocked] {case['id']} {case['query']}：{missing[0]['detail']}（{missing[0]['status']}）")
            continue
        scored = _score(kb, owner, case, limit=limit, answer=answer)
        if scored["status"] == "blocked":
            blocked.append(scored)
            tell(f"[blocked] {case['id']} {case['query']}：{scored['gold_missing'][0]['detail']}")
            continue
        results.append(scored)
        failed = [name for name, ok in scored["checks"].items() if not ok]
        tell(f"[{scored['status']}] {case['id']} {case['query']}" + (f"：未通过 {', '.join(failed)}" if failed else ""))

    leaks = [{"id": item["id"], "leak": leak} for item in results for leak in item["leaks"]]
    critical_failed = [item["id"] for item in results if item["critical"] and item["status"] != "pass"]
    rate = _rate(results)
    invalid = [{"id": item["id"], "citation_id": cid} for item in results for cid in item["invalid_citations"]]
    citations = sum(item["citations"] for item in results)
    times = sorted(item["elapsed_ms"] for item in results)
    ranking = {}
    for label, key in (("mrr", "mrr"), ("precision_at_k", "precision_at_k"), ("ndcg_at_k", "ndcg_at_k"),
                       ("mean_recall", "recall"), ("recall_at_k", "recall")):
        values = [item[key] for item in results if item[key] is not None]
        ranking[label] = round(mean(values), 4) if values else None
    no_hit_results = [item for item in results if "no_hits" in item["checks"]]
    false_positives = sum(not item["checks"]["no_hits"] for item in no_hit_results)
    summary = {"cases_file": str(cases), "version": version, "principal": principal, "owner": owner, "as_of_default": default_as_of,
               "limit": limit, "answer": bool(answer), "threshold": threshold, "retrieval_override": retrieval,
               "corpus": {"slots": len(corpus), "ready": sum(1 for state in corpus.values() if state["active"] and state["status"] == "ready"),
                          "domains": sorted({domain(slot) for slot in corpus})},
               "totals": {"cases": len(prepared), "evaluated": len(results), "passed": sum(1 for item in results if item["status"] == "pass"),
                          "failed": sum(1 for item in results if item["status"] == "fail"), "blocked": len(blocked),
                          "pass_rate": rate},
               "metrics": {**ranking, "citations": citations, "future_leaks": len(leaks),
                           "citation_integrity": round((citations - len(invalid)) / citations, 4) if citations else None,
                           "mean_ms": round(mean(times), 2) if times else None,
                           "p95_ms": round(times[math.ceil(.95 * len(times)) - 1], 2) if times else None,
                           "no_hit_cases": len(no_hit_results), "false_positives": false_positives,
                           "false_positive_rate": round(false_positives / len(no_hit_results), 3) if no_hit_results else None},
               "by_domain": {}, "gates": {"leaks": leaks, "invalid_citations": invalid, "safe": not (leaks or invalid)},
               "critical_failed": critical_failed, "results": results, "blocked": blocked}
    scored_by_id = {item["id"]: item for item in results}
    for case in prepared:
        item = scored_by_id.get(case["id"])
        if item is None:
            continue
        # One case can be filed under several expected domains; counting it in each
        # keeps the per-domain rate readable, and the total is not used as a sum.
        # A slot-only case still names a domain through its first segment.
        names = case["expect"]["domains"] or sorted({domain(slot.rstrip("/")) for slot in case["expect"]["logical"]})
        for name in names:
            bucket = summary["by_domain"].setdefault(name, {"evaluated": 0, "passed": 0})
            bucket["evaluated"] += 1
            bucket["passed"] += int(item["status"] == "pass")
    for bucket in summary["by_domain"].values():
        bucket["pass_rate"] = round(bucket["passed"] / bucket["evaluated"], 3) if bucket["evaluated"] else 0.0
    if leaks or invalid:
        summary["verdict"] = "unsafe"
    elif not results:
        summary["verdict"] = "empty"
    elif critical_failed or rate < threshold:
        summary["verdict"] = "fail"
    else:
        summary["verdict"] = "pass"
    if not corpus:
        summary["note"] = "该 owner 下没有任何资料；先用 STOCK_PREDICT_MAILER_KB_KEY 对齐控制台密钥再导入"
    elif blocked:
        summary["note"] = "blocked 表示语料或指定的检索服务不可用，不计入通过率；请先检查各项原因"
    return summary
