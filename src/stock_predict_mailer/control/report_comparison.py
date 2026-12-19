"""Read two saved personal predictions in one SQLite snapshot, without revalidation against today."""
import json
import re

from ..agent_service.contracts import ServiceError, instant, number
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


def compare(memory, owner, query):
    if set(query) != {"left", "right"} or any(len(values) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", values[0])
                                              for values in query.values()):
        raise ServiceError("INVALID_INPUT", "请指定两份报告")
    ids = query["left"][0], query["right"][0]
    if ids[0] == ids[1]:
        raise ServiceError("INVALID_INPUT", "请指定不同的报告")
    with memory.store.history_reader() as con:
        rows = con.execute(f"""
            SELECT t.id, {REPORT_TIME}, json_extract(t.body,'{ANALYSIS}.status'),
                   json_extract(t.body,'{ANALYSIS}.analysis_model.name'), json_extract(t.body,'{PREDICTION}')
            FROM tasks t JOIN memory_tasks m ON m.task=t.id
            WHERE t.id IN (?,?) AND m.owner=? AND {INDEXED_TASK_SQL} AND {ELIGIBLE}
        """, (*ids, owner)).fetchall()
    if len(rows) != 2:
        raise ServiceError("NOT_FOUND", "报告已删除或不可用，请刷新历史记录")
    items = {row[0]: _item(row) for row in rows}
    symbols = {symbol for symbol, _ in items.values()}
    if None in symbols or len(symbols) != 1:
        raise ServiceError("INVALID_INPUT", "只能对照同一市场、同一证券代码的两份报告")
    left, right = (items[tid][1] for tid in ids)
    return {"symbol": symbols.pop(), "items": [left, right], "issues": _issues(left, right)}
