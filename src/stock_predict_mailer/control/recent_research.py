"""Private report pages and a grouped recent-research view over saved results."""

from datetime import date, datetime, time, timedelta

from ..agent_service.contracts import ServiceError
from .modes import INDEXED_TASK_SQL, STANDARD, TASK_MODE_SQL
from .personal_watchlist import canonical_symbol
from .personal_watchlist import change as watchlist
from .task_records import CURSOR, MAIN_RUN, STATE, TIMESTAMP, UPDATED

PREDICTION = "$.artifacts[0].parts[0].data.analysis.prediction"


# Restrict date conversion to explicit dates. SQLite forbids relative time in indexes.
REPORT_TIME = f"""coalesce(strftime('%Y-%m-%dT%H:%M:%fZ',
    CASE WHEN {TIMESTAMP} GLOB '????-??-??*' THEN {TIMESTAMP} END), '')"""
ELIGIBLE = f"""CASE WHEN json_valid(t.body) THEN
    {TASK_MODE_SQL}='standard' AND {MAIN_RUN} AND {STATE}='completed'
    AND json_type(t.body,'{PREDICTION}.subject')='text' ELSE 0 END"""


def _subject(value):
    if isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= 200:
        return canonical_symbol(value) or value.strip()
    return None


def _pagination(query, fields):
    if set(query) - {"limit", "before", *fields} or any(len(values) != 1 for values in query.values()):
        raise ServiceError("INVALID_INPUT", "报告筛选或分页参数无效")
    try:
        limit = int(query.get("limit", ["10"])[0])
        if not 1 <= limit <= 50:
            raise ValueError()
        updated, rowid = None, None
        if "before" in query:
            match = CURSOR.fullmatch(query["before"][0])
            if not match or not 1 <= int(match[2]) < 2**63:
                raise ValueError()
            updated, rowid = match[1] or "", int(match[2])
            if updated:
                datetime.fromisoformat(updated)
    except ValueError:
        raise ServiceError("INVALID_INPUT", "报告页大小或游标无效") from None
    return limit, updated, rowid


def stock_lookup(memory, owner, query):
    if set(query) != {"symbol"} or len(query["symbol"]) != 1 or not (symbol := canonical_symbol(query["symbol"][0])):
        raise ServiceError("INVALID_INPUT", "请填写带市场的六位证券代码，例如 600519.SH 或 SZ000001")
    reports = listing(memory, owner, {"subject": [symbol], "limit": ["1"]})["items"]
    saved = watchlist(memory, owner)
    return {"symbol": symbol, "watched": symbol in saved["symbols"], "revision": saved["revision"],
            "latest": reports[0] if reports else None}


def listing(memory, owner, query):
    limit, updated, rowid = _pagination(query, {"subject"})
    subject = _subject(query["subject"][0]) if "subject" in query else None
    if "subject" in query and not subject:
        raise ServiceError("INVALID_INPUT", "请提供完整标的，最多 200 个字符")

    params = {"owner": owner, "mode": STANDARD, "subject": subject, "limit": limit+1,
              "updated": updated, "rowid": rowid}
    with memory.store.history_reader() as con:
        con.create_function("research_subject", 1, _subject, deterministic=True)
        rows = con.execute(f"""
            WITH reports AS (
                SELECT t.id, t.rowid AS pos, m.conversation, {UPDATED} AS updated,
                       research_subject(json_extract(t.body,'{PREDICTION}.subject')) AS subject,
                       json_type(t.body,'{PREDICTION}.synthetic') AS synthetic,
                       json_extract(t.body,'$.artifacts[0].parts[0].data.analysis.status') AS result_status,
                       json_extract(t.body,'{PREDICTION}.model_version') AS model_version
                FROM memory_tasks m JOIN tasks t ON t.id=m.task
                WHERE m.owner=:owner AND {INDEXED_TASK_SQL} AND {ELIGIBLE}
            ), ranked AS (
                SELECT *, count(*) OVER (PARTITION BY subject) AS total,
                       row_number() OVER (PARTITION BY subject ORDER BY updated DESC,pos DESC) AS rank
                FROM reports WHERE subject IS NOT NULL AND (:subject IS NULL OR subject=:subject)
            ), page AS (
                SELECT * FROM ranked WHERE (:subject IS NOT NULL OR rank=1)
                    AND (:updated IS NULL OR (updated,pos)<(:updated,:rowid))
                ORDER BY updated DESC,pos DESC LIMIT :limit
            )
            SELECT p.pos,p.updated,p.id,p.subject,p.total,p.synthetic,p.result_status,p.model_version,c.id,
                   (SELECT body FROM conversation_turns WHERE conversation=c.id ORDER BY seq DESC LIMIT 1)
            FROM page p LEFT JOIN conversations c
              ON c.id=p.conversation AND c.owner=:owner AND c.mode=:mode
            ORDER BY p.updated DESC,p.pos DESC
        """, params).fetchall()
    return _page(memory, rows, limit)


def _page(memory, rows, limit):
    items = []
    for _, timestamp, tid, name, total, synthetic, status, model, cid, last in rows[:limit]:
        live = cid if last and memory.open(last).get("task") == tid else None
        items.append({"id": tid, "subject": name, **({"count": total} if total is not None else {}), "updated": timestamp,
                      "analysis_status": status if status in ("ok", "degraded") else None,
                      "model_version": model[:100] if isinstance(model, str) else None,
                      "synthetic": {"true": True, "false": False}.get(synthetic), "conversation_id": live})
    before = f"{rows[limit-1][1]}|{rows[limit-1][0]}" if len(rows) > limit else None
    return {"items": items, "next_before": before}


def _boundary(day, end=False):
    try:
        value = date.fromisoformat(day)
        if value.isoformat() != day:
            raise ValueError()
        midnight = datetime.combine(value, time())
        # Shanghai calendar days use a fixed UTC+08:00 boundary for market records.
        return (midnight + timedelta(hours=16 if end else -8)).isoformat(timespec="milliseconds") + "Z"
    except ValueError:
        raise ServiceError("INVALID_INPUT", "报告日期须为 YYYY-MM-DD 格式的上海日期") from None
    except OverflowError:
        raise ServiceError("INVALID_INPUT", "日期超出支持范围") from None


def archive(memory, owner, query):
    limit, updated, rowid = _pagination(query, {"q", "start", "end", "status"})
    filters = {key: values[0] for key, values in query.items()}
    status = filters.get("status", "all")
    term = filters.get("q", "")
    if status not in ("all", "ok", "degraded", "unknown") or len(term) > 200 or not term.isprintable():
        raise ServiceError("INVALID_INPUT", "报告状态或标的关键词无效")
    if "start" in filters and "end" in filters and filters["start"] > filters["end"]:
        raise ServiceError("INVALID_INPUT", "开始日期不能晚于结束日期")
    params = {"owner": owner, "mode": STANDARD, "limit": limit+1}
    conditions = []
    for key, operator in (("start", ">="), ("end", "<")):
        if key in filters:
            params[key] = _boundary(filters[key], key == "end")
            conditions.append(f"{REPORT_TIME} {operator} :{key}")
    if updated is not None:
        params.update(updated=updated, rowid=rowid)
        conditions.append(f"{REPORT_TIME} <= :updated AND ({REPORT_TIME}, t.rowid)<(:updated,:rowid)")
    analysis = "json_extract(t.body,'$.artifacts[0].parts[0].data.analysis.status')"
    if status == "unknown":
        conditions.append(f"coalesce({analysis}, '') NOT IN ('ok','degraded')")
    elif status != "all":
        params["status"] = status
        conditions.append(f"{analysis}=:status")
    params["q"] = (_subject(term) or "").casefold()
    symbol = f"research_subject(json_extract(t.body,'{PREDICTION}.subject'))"
    conditions.append(f"instr(report_fold({symbol}),:q)>0" if params["q"] else f"{symbol} IS NOT NULL")
    # Keep the chronological scan bounded by the visible page. Fetch encrypted turns only for its rows.
    with memory.store.history_reader() as con:
        con.create_function("research_subject", 1, _subject, deterministic=True)
        con.create_function("report_fold", 1, lambda s: s.casefold() if s else None, deterministic=True)
        rows = con.execute(f"""
            WITH page AS (
                SELECT t.rowid AS pos, {REPORT_TIME} AS updated,t.id,m.conversation,{symbol} AS subject,
                       json_type(t.body,'{PREDICTION}.synthetic') AS synthetic, {analysis} AS result_status,
                       json_extract(t.body,'{PREDICTION}.model_version') AS model_version
                FROM tasks t INDEXED BY personal_report_time CROSS JOIN memory_tasks m
                WHERE {ELIGIBLE} AND m.task=t.id AND m.owner=:owner AND {INDEXED_TASK_SQL} AND {" AND ".join(conditions)}
                ORDER BY updated DESC,pos DESC LIMIT :limit
            )
            SELECT p.pos,p.updated,p.id,p.subject,NULL,p.synthetic,p.result_status,p.model_version,c.id,
                   (SELECT body FROM conversation_turns WHERE conversation=c.id ORDER BY seq DESC LIMIT 1)
            FROM page p LEFT JOIN conversations c
              ON c.id=p.conversation AND c.owner=:owner AND c.mode=:mode
            ORDER BY p.updated DESC,p.pos DESC
        """, params).fetchall()
    return _page(memory, rows, limit)
