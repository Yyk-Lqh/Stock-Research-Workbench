"""Ownership of console conversations, runs and derived memory."""
import json

from ..agent_service.contracts import ServiceError

STANDARD = "standard"
PROFESSIONAL = "professional"
LEGACY = "legacy"
MODES = (STANDARD, PROFESSIONAL)
# t is the task row, m its optional memory binding. The second receipt survives
# loss of a binding and prevents a private task from becoming local by accident.
_TASK_SHAPE = """CASE WHEN json_valid(t.body) THEN
    json_type(t.body,'$.id')='text' AND json_extract(t.body,'$.id')=t.id AND t.id<>''
    AND {status}
    AND coalesce(json_type(t.body,'$.metadata'),'object')='object'
    AND (json_type(t.body,'$.metadata.mode') IS NULL OR json_extract(t.body,'$.metadata.mode') IN ('standard','professional','legacy'))
    AND coalesce(json_type(t.body,'$.metadata.request'),'object')='object'
    AND coalesce(json_type(t.body,'$.metadata.workflow'),'object')='object'
    AND coalesce(json_type(t.body,'$.contextId'),'text')='text' ELSE 0 END"""
_STATUS = "json_type(t.body,'$.status.state')='text'"
TASK_SHAPE_SQL = _TASK_SHAPE.format(status=_STATUS)
TASK_OWNER_SQL = """NOT EXISTS (
    SELECT 1 FROM state p WHERE p.id='task-owner:v1:'||t.id AND p.body IS NOT m.owner)"""
TASK_READABLE_SQL = f"({TASK_SHAPE_SQL} AND {TASK_OWNER_SQL})"
# Keep covering history indexes usable. Only damaged rows are present in this
# partial index. rowid is non-null, even for a corrupt NULL primary key.
INDEXED_TASK_SQL = f"""({TASK_OWNER_SQL} AND t.rowid NOT IN (
    SELECT t.rowid FROM tasks t INDEXED BY invalid_task_shape WHERE ({TASK_SHAPE_SQL}) IS NOT 1))"""
TASK_MODE_SQL = """CASE
    WHEN json_extract(t.body,'$.metadata.mode') IN ('standard','professional','legacy')
        THEN json_extract(t.body,'$.metadata.mode')
    WHEN json_type(t.body,'$.metadata.workflow')='object' THEN 'professional'
    WHEN json_type(t.body,'$.metadata.request')='object' THEN 'standard'
    ELSE 'legacy' END"""
# Before full task snapshots, a tool event could carry the only status. Require
# a matching task ID and valid mode even then. A malformed status is not absent.
_EVENT_TASK = _TASK_SHAPE.format(status=f"(json_type(t.body,'$.status') IS NULL OR {_STATUS})")
TOOL_TASK_SQL = f"({TASK_OWNER_SQL} AND CASE WHEN {_EVENT_TASK} THEN {TASK_MODE_SQL}=? END)"


def require_mode(actual, expected):
    if expected is not None and actual != expected:
        raise ServiceError("FORBIDDEN", "资源属于其他模式")


def task_mode(task):
    meta = task.get("metadata", {})
    if not isinstance(meta, dict):
        raise ServiceError("NOT_FOUND", "任务记录无法读取")
    mode = meta.get("mode")
    if mode in (*MODES, LEGACY):
        return mode
    if "mode" in meta:
        raise ServiceError("NOT_FOUND", "任务模式无法读取")
    if isinstance(meta.get("workflow"), dict):
        return PROFESSIONAL
    return STANDARD if isinstance(meta.get("request"), dict) else LEGACY


def with_task_mode(task):
    return {**task, "metadata": {**(task.get("metadata") or {}), "mode": task_mode(task)}}


def migrate(con, open_memory):
    """Only assign old conversations when their recorded runs agree."""
    from .task_submission import index_previous

    con.execute("BEGIN IMMEDIATE")
    index_previous(con)
    for table in ("conversations", "memory_pending", "memory_vectors"):
        if "mode" not in {column[1] for column in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN mode TEXT")
    old_tasks = {}
    for tid, raw in con.execute(f"""SELECT t.id,t.body FROM tasks t WHERE CASE WHEN {TASK_SHAPE_SQL}
        THEN json_extract(t.body,'$.metadata.mode') IS NULL END"""):
        old_tasks[tid] = json.loads(raw)
    def recover_mode(tid, task):
        seen = set()
        while tid not in seen:
            seen.add(tid)
            mode = task_mode(task)
            parent = task.get("contextId")
            if mode != LEGACY or not parent:
                return mode
            tid = parent
            if tid in old_tasks:
                task = old_tasks[tid]
            else:
                row = con.execute(f"SELECT t.body FROM tasks t WHERE t.id=? AND {TASK_SHAPE_SQL}", (tid,)).fetchone()
                if row is None:
                    break
                task = json.loads(row[0])
        return LEGACY

    for tid, task in old_tasks.items():
        migrated = with_task_mode(task)
        migrated["metadata"]["mode"] = recover_mode(tid, task)
        con.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(migrated, ensure_ascii=False), tid))
    con.execute("""
        INSERT OR IGNORE INTO memory_tasks(task, owner, conversation)
        SELECT t.id, m.owner, m.conversation
        FROM tasks t JOIN memory_tasks m ON m.task=CASE WHEN json_valid(t.body) THEN json_extract(t.body,'$.contextId') END
        WHERE t.id<>m.task AND NOT EXISTS (SELECT 1 FROM state WHERE id='task-owner:v1:'||t.id)
    """)
    con.execute("""INSERT OR IGNORE INTO state(id,body) SELECT 'task-owner:v1:'||task,owner FROM memory_tasks""")
    for (cid,) in con.execute("SELECT id FROM conversations WHERE mode IS NULL").fetchall():
        modes = {row[0] for row in con.execute("""
            SELECT DISTINCT json_extract(t.body,'$.metadata.mode')
            FROM memory_tasks m JOIN tasks t ON t.id=m.task
            WHERE m.conversation=? AND json_valid(t.body) AND json_extract(t.body,'$.contextId')=t.id
            AND json_extract(t.body,'$.metadata.workflow.debug') IS NULL
        """, (cid,))}
        bound = con.execute("SELECT 1 FROM workflow_conversations WHERE conversation=?", (cid,)).fetchone()
        if bound:
            mode = PROFESSIONAL if modes <= {PROFESSIONAL} else LEGACY
        else:
            mode = modes.pop() if len(modes) == 1 else LEGACY
        con.execute("UPDATE conversations SET mode=? WHERE id=?", (mode or LEGACY, cid))
    def source_mode(cid, seq):
        if seq is not None:
            turn = con.execute("SELECT body FROM conversation_turns WHERE seq=? AND conversation=?", (seq, cid)).fetchone()
            if turn:
                row = con.execute(f"SELECT t.body FROM tasks t WHERE t.id=? AND {TASK_SHAPE_SQL}",
                                  (open_memory(turn[0]).get("task"),)).fetchone()
                if row:
                    return task_mode(json.loads(row[0]))
        row = con.execute("SELECT mode FROM conversations WHERE id=?", (cid,)).fetchone()
        return row[0] if row else LEGACY

    for mid, cid, seq in con.execute("SELECT id,conversation,turn FROM memory_pending WHERE mode IS NULL").fetchall():
        con.execute("UPDATE memory_pending SET mode=? WHERE id=?", (source_mode(cid, seq), mid))
    for mid, dedup, body in con.execute("SELECT id,dedup,body FROM memory_vectors WHERE mode IS NULL").fetchall():
        entry = open_memory(body)
        mode = source_mode(entry.get("source_conversation"), entry.get("source_message"))
        con.execute("UPDATE memory_vectors SET mode=?,dedup=? WHERE id=?", (mode, f"{mode}:{dedup}", mid))
