"""Keep a minimal admission receipt separate from the mutable task document."""
import json
import sqlite3

from ..agent_service.contracts import ServiceError

SUBMIT = "task-submit:v1:"
PRIVATE = "task-owner:v1:"
# Match the two partial indexes in store.py. Only static JSON paths are SQL.
STANDARD_SCOPE = "CASE WHEN json_valid(body) THEN json_extract(body,'$.metadata.request.submission.scope') END"
WORKFLOW_SCOPE = "CASE WHEN json_valid(body) THEN json_extract(body,'$.metadata.workflow.submission') END"


def identified(tid, task):
    """Status-only writes carry their ID separately. Never repair conflicting IDs or stored history."""
    if not isinstance(tid, str) or not tid or not isinstance(task, dict) or task.get("id", tid) != tid:
        raise ServiceError("INVALID_INPUT", "任务编号与写入记录不一致")
    return task if "id" in task else {"id": tid, **task}


def index_previous(con):
    """Remember readable pre-upgrade submissions before a later task edit or deletion."""
    marker = SUBMIT + "indexed"
    if con.execute("SELECT 1 FROM state WHERE id=?", (marker,)).fetchone():
        return
    con.execute(f"""WITH seen AS (
        SELECT id,{STANDARD_SCOPE} AS scope FROM tasks WHERE length({STANDARD_SCOPE})=64
        UNION
        SELECT id,{WORKFLOW_SCOPE} AS scope FROM tasks WHERE length({WORKFLOW_SCOPE})=64
    )
    INSERT OR IGNORE INTO state(id,body)
    SELECT ?||scope, CASE WHEN count(*)=1 THEN min(id) ELSE '' END
    FROM seen WHERE typeof(scope)='text' AND length(scope)=64 AND scope NOT GLOB '*[^0-9a-f]*'
    GROUP BY scope""", (SUBMIT,))
    con.execute("INSERT INTO state VALUES (?,?)", (marker, "1"))


def _conflict(mode):
    code = "TASK_CONFLICT" if mode == "standard" else "WORKFLOW_CONFLICT"
    return ServiceError(code, "原任务已删除、记录异常或提交标识已使用。请核对历史，确认需要重新执行后使用新标识。")


def _scope(task, mode):
    meta = task.get("metadata")
    if not isinstance(meta, dict):
        return None, None
    source = meta.get("request" if mode == "standard" else "workflow")
    if not isinstance(source, dict):
        return None, None
    if mode == "standard":
        record = source.get("submission")
        if not isinstance(record, dict):
            return None, None
        return record.get("scope"), record.get("fingerprint")
    return source.get("submission"), source.get("fingerprint")


def register(con, task, *, owner=None, tid=None):
    """Called in the insertion transaction, before the executor is launched."""
    if owner:
        con.execute("INSERT INTO state VALUES (?,?)", (PRIVATE + tid, owner))
    if not task or task.get("contextId") != task["id"] or task.get("status", {}).get("state") != "submitted":
        return
    mode = task.get("metadata", {}).get("mode")
    scope, fingerprint = _scope(task, mode)
    if not scope or not fingerprint:
        return
    try:
        con.execute("INSERT INTO state VALUES (?,?)", (SUBMIT + scope, task["id"]))
    except sqlite3.IntegrityError as exc:
        # A concurrent winner owns the key. Roll back this task and its conversation turn.
        raise _conflict(mode) from exc


def forget(con, tid):
    """After explicit deletion keep only the opaque scoped key to reject a delayed repeat."""
    con.execute("DELETE FROM state WHERE id=?", (PRIVATE + tid,))
    con.execute("UPDATE state SET body='' WHERE id GLOB 'task-submit:v1:*' AND body=?", (tid,))


def replay(store, mode, owner, conversation, scope, fingerprint):
    from .modes import TASK_READABLE_SQL, task_mode

    with store.db() as con:
        con.execute("BEGIN")
        marker = con.execute("SELECT body FROM state WHERE id=?", (SUBMIT + scope,)).fetchone()
        if marker is None:
            # Older workspaces have the scoped key only inside the task. Never pick
            # a winner from duplicate historical admissions.
            key = STANDARD_SCOPE if mode == "standard" else WORKFLOW_SCOPE
            matches = con.execute(f"SELECT id FROM tasks WHERE length({key})=64 AND {key}=? LIMIT 2",
                                  (scope,)).fetchall()
            if not matches:
                return None
            if len(matches) != 1:
                raise _conflict(mode)
            marker = matches[0]
            con.execute("INSERT INTO state VALUES (?,?)", (SUBMIT + scope, marker[0]))
        if not marker[0]:
            raise _conflict(mode)
        row = con.execute(f"""SELECT t.body, m.owner, m.conversation FROM tasks t
            LEFT JOIN memory_tasks m ON m.task=t.id WHERE t.id=? AND {TASK_READABLE_SQL}""", marker).fetchone()
        if not row or row[1] != owner or (owner and row[2] != (conversation or "")):
            raise _conflict(mode)
        saved = json.loads(row[0])
        saved_scope, saved_fingerprint = _scope(saved, mode)
        if (saved.get("contextId") != marker[0] or task_mode(saved) != mode
                or saved_scope != scope or not isinstance(saved_fingerprint, str) or not saved_fingerprint):
            raise _conflict(mode)
        if saved_fingerprint != fingerprint:
            if mode == "standard":
                raise ServiceError("TASK_CONFLICT", "此提交标识已用于其他输入，请核对历史后再提交")
            raise ServiceError("WORKFLOW_CONFLICT", "此提交标识已用于其他输入或流程版本")
        return saved
