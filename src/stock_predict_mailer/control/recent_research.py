"""A private report index. Group by the actual result before applying the page cursor."""

from ..agent_service.contracts import ServiceError
from .modes import STANDARD, TASK_MODE_SQL
from .personal_watchlist import canonical_symbol
from .task_records import CURSOR, MAIN_RUN, STATE, UPDATED

PREDICTION = "$.artifacts[0].parts[0].data.analysis.prediction"


def _subject(value):
    if isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= 200:
        return canonical_symbol(value) or value.strip()
    return None


def listing(memory, owner, query):
    if set(query) - {"limit", "before", "subject"} or any(len(values) != 1 for values in query.values()):
        raise ServiceError("INVALID_INPUT", "最近研究的筛选或分页参数无效")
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
    except ValueError:
        raise ServiceError("INVALID_INPUT", "最近研究的页大小或游标无效") from None
    subject = _subject(query["subject"][0]) if "subject" in query else None
    if "subject" in query and not subject:
        raise ServiceError("INVALID_INPUT", "请提供完整标的，最多 200 个字符")

    params = {"owner": owner, "mode": STANDARD, "subject": subject, "limit": limit+1,
              "updated": updated, "rowid": rowid}
    with memory.store.db() as con:
        con.create_function("research_subject", 1, _subject, deterministic=True)
        rows = con.execute(f"""
            WITH reports AS (
                SELECT t.id, t.rowid AS pos, m.conversation, {UPDATED} AS updated,
                       research_subject(json_extract(t.body,'{PREDICTION}.subject')) AS subject,
                       json_type(t.body,'{PREDICTION}.synthetic') AS synthetic,
                       json_extract(t.body,'$.artifacts[0].parts[0].data.analysis.status') AS result_status,
                       json_extract(t.body,'{PREDICTION}.model_version') AS model_version
                FROM memory_tasks m JOIN tasks t ON t.id=m.task
                WHERE m.owner=:owner AND json_valid(t.body) AND {TASK_MODE_SQL}=:mode
                  AND {MAIN_RUN} AND {STATE}='completed'
                  AND json_type(t.body,'{PREDICTION}.subject')='text'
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
    items = []
    for _, timestamp, tid, name, total, synthetic, status, model, cid, last in rows[:limit]:
        live = cid if last and memory.open(last).get("task") == tid else None
        items.append({"id": tid, "subject": name, "count": total, "updated": timestamp,
                      "analysis_status": status if status in ("ok", "degraded") else None,
                      "model_version": model[:100] if isinstance(model, str) else None,
                      "synthetic": {"true": True, "false": False}.get(synthetic), "conversation_id": live})
    before = f"{rows[limit-1][1]}|{rows[limit-1][0]}" if len(rows) > limit else None
    return {"items": items, "next_before": before}
