"""Bind console archive reuse to the first task's owner and analysis mode."""
import json
import sqlite3

from ..agent_service.contracts import ServiceError
from ..agent_service.forecast_archive import ForecastArchive
from ..agent_service.forecast_contracts import forecast_id
from ..agent_service.input_evidence import fingerprint
from .modes import TASK_MODE_SQL, TASK_READABLE_SQL

PREFIX = "forecast-scope:"
# Before scope markers, persisted forecast events survived failed/canceled tasks.
# Read only matching forecast events. Old reports without creation metadata
# remain readable. An explicit reuse alone cannot prove original ownership.
# Fetch task bodies only for ambiguous links or during explicit reuse.
HISTORICAL = f"""
    WITH events(k,task,created) AS (
        SELECT json_extract(e.body,'$.forecast_id'),e.task_id,json_type(e.body,'$.created')
          FROM task_events e INDEXED BY forecast_scope_event JOIN tasks t ON t.id=e.task_id
         WHERE CASE WHEN json_valid(e.body) THEN json_extract(e.body,'$.kind')='forecast' ELSE 0 END
           AND json_extract(e.body,'$.forecast_id') IN (SELECT value FROM json_each(?1))
    ), linked(k,task) AS (
        SELECT json_extract(body,'$.artifacts[0].parts[0].data.analysis.forecast_evidence.forecast_id'),id
          FROM tasks INDEXED BY forecast_scope_task
         WHERE CASE WHEN json_valid(body) THEN
               json_extract(body,'$.artifacts[0].parts[0].data.analysis.forecast_evidence.forecast_id') IS NOT NULL ELSE 0 END
           AND json_extract(body,'$.artifacts[0].parts[0].data.analysis.forecast_evidence.forecast_id') IN (SELECT value FROM json_each(?1))
        UNION
        SELECT k,task FROM events
    )
    SELECT 1 FROM linked l JOIN tasks t ON t.id=l.task LEFT JOIN memory_tasks m ON m.task=l.task
    WHERE (?2 OR l.k IN (SELECT k FROM linked GROUP BY k HAVING count(*)>1))
      AND (m.owner IS NOT ?3 OR
           CASE WHEN {TASK_READABLE_SQL} THEN {TASK_MODE_SQL}!=?4 ELSE 1 END)
    UNION ALL
    SELECT 1 FROM events GROUP BY k
    HAVING max(created='false')=1 AND max(created='true')=0
        OR max(created NOT IN ('true','false'))=1
    LIMIT 1"""


def _foreign(con, keys, owner, mode, *, reuse=False):
    remaining = set(keys)
    if not remaining:
        return False
    expected = fingerprint([owner, mode])
    for key, marker in con.execute("""
            SELECT j.value,s.body FROM json_each(?) j JOIN state s ON s.id=?||j.value""",
            (json.dumps(list(remaining)), PREFIX)):
        if marker != expected:
            return True
        remaining.discard(key)
    if not remaining:
        return False
    return con.execute(HISTORICAL, (json.dumps(list(remaining)), reuse, owner, mode)).fetchone() is not None


def check_scope(con, keys, owner, mode):
    if _foreign(con, keys, owner, mode):
        raise ServiceError("FORBIDDEN", "预测归档的历史归属不一致，无法在当前身份和模式查看")


def begin_write(con):
    """Serialize ownership checks before attempting the nonblocking file lock."""
    try:
        con.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ServiceError("FORECAST_BUSY", "工作区数据库正在写入，请稍后重试", True) from None
        raise


def register(store, tid, predicted, definition):
    """Serialize console claims. Never adopt an orphan or CLI-only record."""
    key = forecast_id(predicted)
    with store.db() as con:
        begin_write(con)
        row = con.execute(f"""SELECT m.owner,{TASK_MODE_SQL} FROM tasks t
                              LEFT JOIN memory_tasks m ON m.task=t.id WHERE t.id=? AND {TASK_READABLE_SQL}""", (tid,)).fetchone()
        if not row:
            raise ServiceError("NOT_FOUND", "归档任务不存在")
        owner, mode = row
        conflict = ServiceError("FORECAST_CONFLICT", "该预测标识不可复用，请为本次预测使用新的 ID")
        if _foreign(con, [key], owner, mode, reuse=True):
            raise conflict
        result = ForecastArchive(store.root).register(predicted, definition)
        if not result["created"] and not con.execute("SELECT 1 FROM state WHERE id=?", (PREFIX + key,)).fetchone():
            original = con.execute("""
                SELECT 1 FROM task_events e INDEXED BY forecast_scope_event JOIN tasks t ON t.id=e.task_id
                WHERE CASE WHEN json_valid(e.body) THEN json_extract(e.body,'$.kind')='forecast' ELSE 0 END
                AND json_extract(e.body,'$.forecast_id')=? AND json_type(e.body,'$.created')='true' LIMIT 1""", (key,)).fetchone()
            if not original:
                raise conflict
        con.execute("INSERT OR IGNORE INTO state VALUES (?,?)", (PREFIX + key, fingerprint([owner, mode])))
        return result
