"""Compare saved personal reports. Check private citations again without rerunning analysis."""
import json
import re

from cryptography.fernet import InvalidToken

from ..agent_service.analysis import identity
from ..agent_service.contracts import ServiceError, instant, number
from . import analysis_experts, knowledge_scope
from .memory import LOCAL_KNOWLEDGE_OWNER
from .modes import INDEXED_TASK_SQL
from .personal_watchlist import canonical_symbol
from .recent_research import ELIGIBLE, PREDICTION, REPORT_TIME

ANALYSIS = "$.artifacts[0].parts[0].data.analysis"


def _time(value):
    try:
        return instant(value).isoformat()
    except ServiceError:
        return None


def _label(value):
    if isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= 1000:
        return value.strip()
    return None


def _item(row):
    tid, updated, status, model, raw = row
    p = json.loads(raw)
    h = p.get("horizon")
    horizon = None
    if (isinstance(h, dict) and type(h.get("value")) is int and 1 <= h["value"] <= 365
            and h.get("unit") in ("hours", "calendar_days", "trading_days")):
        horizon = {"value": h["value"], "unit": h["unit"]}
    try:
        value = number(p.get("value"))
    except ServiceError:
        value = None
    return canonical_symbol(p.get("subject")), {
        "id": tid, "updated": updated or None, "analysis_model": _label(model),
        "analysis_status": status if status in ("ok", "degraded") else None,
        "generated_at": _time(p.get("generated_at")), "valid_until": _time(p.get("valid_until")),
        "horizon": horizon, "model_version": _label(p.get("model_version")),
        "synthetic": p.get("synthetic") if type(p.get("synthetic")) is bool else None,
        "direction": p.get("direction") if p.get("direction") in ("up", "flat", "down") else None,
        "value": value, "value_unit": _label(p.get("value_unit")) if value is not None else None,
    }


def _complete(item):
    required = ("generated_at", "valid_until", "model_version", "horizon", "analysis_status", "synthetic")
    if any(item[key] is None for key in required) or item["valid_until"] <= item["generated_at"]:
        return False
    return item["direction"] is not None if item["value"] is None else item["value_unit"] is not None


def _issues(a, b):
    issues = []
    if not all(_complete(item) for item in (a, b)):
        issues.append("incomplete")
    if "degraded" in (a["analysis_status"], b["analysis_status"]):
        issues.append("degraded")
    for field in ("horizon", "generated_at", "valid_until", "value_unit", "synthetic"):
        if a[field] is not None and b[field] is not None and a[field] != b[field]:
            issues.append("source" if field == "synthetic" else field)
    if any((a[k] is None) != (b[k] is None) for k in ("value", "direction")):
        issues.append("output")
    return issues


def _same_question(con, memory, owner, rows):
    """Use only the owner's original turns. Missing or unreadable turns cannot establish equality."""
    questions = []
    for row in rows:
        for (body,) in con.execute("""
                SELECT t.body FROM conversation_turns t JOIN conversations c ON c.id=t.conversation
                WHERE t.conversation=? AND c.owner=? AND c.mode='standard' ORDER BY t.seq DESC""", (row[5], owner)):
            try:
                turn = memory.open(body)
            except (InvalidToken, ValueError, TypeError):
                continue
            if not isinstance(turn, dict) or turn.get("task") != row[0]:
                continue
            text, goal, constraints = turn.get("message"), turn.get("goal"), turn.get("constraints")
            if (not isinstance(text, str) or not text.strip() or goal not in ("overview", "risk", "comparison")
                    or not isinstance(constraints, list) or not all(isinstance(s, str) for s in constraints)):
                return None
            questions.append((text.strip(), goal, constraints))
            break
    return questions[0] == questions[1] if len(questions) == 2 else None


def _expert(knowledge, owner, raw):
    request, analysis = json.loads(raw)
    # The reports can be old. Check the saved receipt, never today's prediction freshness.
    if identity({k: v for k, v in analysis.items() if k != "analysis_id"}) != analysis["analysis_id"]:
        raise ValueError("Invalid saved analysis")
    ref = analysis["expert"]
    expert = analysis_experts.resolve(ref["id"], version=ref["version"])
    if expert.snapshot() != ref or request["expert"] != ref:
        raise ValueError("Inconsistent expert snapshot")
    scope = {"private": owner, "local": LOCAL_KNOWLEDGE_OWNER}[request["knowledge_scope"]]
    evidence, review = analysis["knowledge_evidence"], analysis["expert_review"]
    knowledge_scope.verify_hits(knowledge, scope, evidence, libraries=knowledge_scope.selected(request))
    # used_ids can also contain citations by other roles. Count only the expert's own findings.
    cited = {cid for finding in review["findings"] for cid in finding["evidence_ids"]} & set(evidence["used_ids"])
    references = {(scope, hit.get("library_id", "default"), hit["citation_id"])
                  for hit in evidence["results"] if hit["citation_id"] in cited}
    kinds = [finding["kind"] for finding in review["findings"]]
    # A saved free-text title is never a display label. Only use the matching version's built-in topics.
    topics = expert.section_snapshot()
    covered = {finding.get("section") for finding in review["findings"]}
    sections = [topic["title"] for topic in topics if topic["id"] in covered] if review.get("sections") == topics else []
    return {
        "name": expert.name, "version": expert.version, "cutoff_at": _time(evidence.get("cutoff_at")),
        "available": len(evidence["results"]), "cited": len(references), "sections": sections,
        "findings": {key: kinds.count(key) for key in ("fact", "inference", "scenario", "risk")},
        "verification": len(review["verification"]), "missing_inputs": len(review["missing_inputs"]),
    }, references


def compare(memory, owner, query, *, knowledge=None):
    if set(query) != {"left", "right"} or any(len(values) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", values[0])
                                              for values in query.values()):
        raise ServiceError("INVALID_INPUT", "请指定两份报告")
    ids = query["left"][0], query["right"][0]
    if ids[0] == ids[1]:
        raise ServiceError("INVALID_INPUT", "请指定不同的报告")
    with memory.store.history_reader() as con:
        con.execute("BEGIN")
        rows = con.execute(f"""
            SELECT t.id, {REPORT_TIME}, json_extract(t.body,'{ANALYSIS}.status'),
                   json_extract(t.body,'{ANALYSIS}.analysis_model.name'), json_extract(t.body,'{PREDICTION}'),
                   m.conversation, CASE WHEN json_type(t.body,'{ANALYSIS}.expert_review')='object'
                     AND json_type(t.body,'{ANALYSIS}.knowledge_evidence')='object'
                     THEN json_extract(t.body,'$.metadata.request','{ANALYSIS}') END
            FROM tasks t JOIN memory_tasks m ON m.task=t.id
            WHERE t.id IN (?,?) AND m.owner=? AND {INDEXED_TASK_SQL} AND {ELIGIBLE}
        """, (*ids, owner)).fetchall()
        if len(rows) != 2:
            raise ServiceError("NOT_FOUND", "报告已删除或不可用，请刷新历史记录")
        items = {row[0]: _item(row[:5]) for row in rows}
        symbols = {symbol for symbol, _ in items.values()}
        if None in symbols or len(symbols) != 1:
            raise ServiceError("INVALID_INPUT", "只能对照同一市场、同一证券代码的两份报告")
        saved = {row[0]: row[6] for row in rows if row[6]}
        if knowledge is not None and len(saved) == 2:
            same_question = _same_question(con, memory, owner, rows)
    left, right = (items[tid][1] for tid in ids)
    pair = {"symbol": symbols.pop(), "items": [left, right], "issues": _issues(left, right)}
    if knowledge is not None and len(saved) == 2:
        try:
            (a, refs_a), (b, refs_b) = (_expert(knowledge, owner, saved[tid]) for tid in ids)
        except (ServiceError, KeyError, TypeError, ValueError):
            # Neither the inaccessible side nor the reason for withdrawal should leak into the response.
            return pair
        pair["expert_comparison"] = {"same_question": same_question, "experts": [a, b],
                                     "shared_citations": len(refs_a & refs_b)}
    return pair
