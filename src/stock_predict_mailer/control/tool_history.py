"""Read-only, owner-scoped execution history over stored task events."""
import re

from ..agent_service.contracts import ServiceError
from .modes import MODES, TASK_MODE_SQL
from .store import HISTORY_INDEX

SOURCES = ("mcp", "local", "market", "http", "check", "chart", "report", "mail")
STATES = ("completed", "failed", "canceled", "submitted", "simulated", "partial", "uncertain", "retry", "not_due")
# The same predicate lets SQLite seek terminal events without decoding charts or model streams.
TERMINAL = HISTORY_INDEX.split(" WHERE ", 1)[1]


def invalid():
    raise ServiceError("INVALID_INPUT", "调用记录的筛选条件或分页参数无效")


def page(store, owner, mode, query):
    if mode not in MODES or query.keys() - {"limit", "before", "q", "source", "status"}:
        invalid()
    if any(len(values) != 1 for values in query.values()):
        invalid()
    args = {key: values[0] for key, values in query.items()}
    for key in ("limit", "before"):
        if key in args and not re.fullmatch("[1-9][0-9]{0,18}", args[key]):
            invalid()
    limit = int(args.get("limit", "20"))
    before = int(args.get("before", str(2**63 - 1)))
    term = args.get("q", "").strip()
    if limit > 50 or before >= 2**63 or len(term) > 128 or "\0" in term:
        invalid()
    source, status = args.get("source"), args.get("status")
    if (source is not None and source not in SOURCES) or (status is not None and status not in STATES):
        invalid()
    # Never select labels, raw payloads, recipient addresses, HTTP destinations or task bodies.
    sql = f"""
        WITH events AS (
            SELECT seq, task_id, json_extract(body,'$.timestamp') AS stamp,
                   json_extract(body,'$.step') AS step, json_extract(body,'$.status') AS status,
                   json_extract(body,'$.duration_ms') AS duration, json_extract(body,'$.attempt') AS attempt,
                   json_extract(body,'$.code') AS code,
                   CASE WHEN json_extract(body,'$.kind')='mail' THEN 'mail'
                        WHEN json_extract(body,'$.transport')='http' THEN 'http'
                        ELSE json_extract(body,'$.tool') END AS binding,
                   CASE WHEN json_extract(body,'$.kind')='mail' THEN 'mail'
                        WHEN json_extract(body,'$.transport') IS NULL AND json_extract(body,'$.provider') IS NOT NULL
                            THEN 'mcp'
                        ELSE json_extract(body,'$.transport') END AS source
            FROM task_events WHERE seq < ? AND {TERMINAL}
        )
        SELECT e.seq,e.task_id,e.stamp,e.step,e.source,e.binding,e.status,e.duration,e.attempt,e.code
        FROM events e JOIN memory_tasks m ON m.task=e.task_id JOIN tasks t ON t.id=e.task_id
        WHERE m.owner=? AND {TASK_MODE_SQL}=? AND e.source IN ({','.join('?' for _ in SOURCES)})
          AND e.status IN ({','.join('?' for _ in STATES)})
          AND typeof(e.binding)='text' AND length(e.binding) BETWEEN 1 AND 193
          AND (? IS NULL OR e.source=?) AND (? IS NULL OR e.status=?)
          AND instr(lower(e.binding), lower(?))>0
        ORDER BY e.seq DESC LIMIT ?
    """
    with store.db() as con:
        rows = con.execute(sql, (before, owner, mode, *SOURCES, *STATES, source, source, status, status, term, limit + 1)).fetchall()
    items = [{"task": task, "timestamp": stamp, "step": step, "source": kind, "binding": binding,
              "status": state, "duration_ms": duration if type(duration) is int else None,
              "attempt": attempt if type(attempt) is int else None,
              "code": code if isinstance(code, str) and re.fullmatch("[A-Z][A-Z0-9_]{0,63}", code) else None}
             for _, task, stamp, step, kind, binding, state, duration, attempt, code in rows[:limit]]
    return {"items": items, "next_before": str(rows[limit - 1][0]) if len(rows) > limit else None}
