"""Read-only, exact-revision execution evidence. Never return task or event bodies."""
import json
import re

from ..agent_service.contracts import ServiceError
from .modes import TASK_MODE_SQL
from .workflow_values import REFERENCES

TERMINAL = ("completed", "failed", "canceled")
STEP_STATES = (*TERMINAL, "running", "needs_input", "degraded", "skipped")
INPUT_STATES = ("resolved", "omitted", "fallback_null", "missing", "wrong_type", "unavailable")


def _inputs(trace, nodes):
    result = []
    for item in trace if isinstance(trace, list) else ():
        ref = item.get("source") if isinstance(item, dict) else None
        if not isinstance(ref, str) or not REFERENCES.fullmatch(ref) or item.get("state") not in INPUT_STATES:
            continue
        source = ref.split(".")[0]
        row = {"source": source, "state": item["state"]}
        if source in nodes and row not in result:
            result.append(row)
    return result


def summarize(graph, events, task_state):
    nodes = {node["id"]: node["data"].get("type") for node in graph["nodes"]}
    result = {}
    for event in events:
        key, kind = event.get("step"), event.get("kind")
        if not isinstance(key, str) or key not in nodes:
            continue
        if kind == "branch" and nodes[key] in ("classifier", "branch"):
            ports = event.get("selected")
            if isinstance(ports, list):
                selected = [i for i, edge in enumerate(graph["edges"]) if edge["source"] == key
                            and edge.get("output", "value") in ports]
                if selected:
                    result.setdefault(key, {})["selected"] = selected
            continue
        state = event.get("status")
        if kind not in ("step", "node_result") or state not in STEP_STATES:
            continue
        if state == "running":
            result.pop(key, None)
        row = result.setdefault(key, {})
        row["state"] = state
        if kind == "node_result" and nodes[key] == "tool":
            inputs = _inputs(event.get("tool_trace"), nodes)
            if inputs:
                row["inputs"] = inputs
    # An interrupted task can have a start event but no corresponding final event.
    if task_state in TERMINAL:
        for row in result.values():
            if row.get("state") in ("running", "needs_input"):
                row.pop("state")
    return {key: row for key, row in result.items() if row}


def read(chat, owner, flow, revision, query, task=None):
    if not re.fullmatch("[a-f0-9]{64}", revision) or task is not None and not re.fullmatch("[a-f0-9]{32}", task):
        raise ServiceError("INVALID_INPUT", "运行记录标识无效")
    values = query.get("before", [str(2**63 - 1)])
    if (set(query) - {"before"} or task and query or len(values) != 1 or
            not re.fullmatch("[1-9][0-9]{0,18}", values[0]) or int(values[0]) >= 2**63):
        raise ServiceError("INVALID_INPUT", "版本运行游标无效")
    with chat.store.history_reader() as con:
        # Keep visibility, task and events consistent even while a task is being updated.
        con.execute("BEGIN")
        saved = con.execute("""
            SELECT CASE WHEN ? THEN body ELSE NULL END FROM workflow_definitions WHERE owner=? AND id=? AND revision=?
            AND NOT EXISTS (SELECT 1 FROM workflow_deleted WHERE owner=? AND id=?)
            """, (task is not None, owner, flow, revision, owner, flow)).fetchone()
        if not saved:
            raise ServiceError("NOT_FOUND", "流程或执行版本不存在")
        rows = con.execute(f"""
            SELECT t.rowid,t.id,json_extract(t.body,'$.status.state'),json_extract(t.body,'$.status.timestamp')
            FROM tasks t JOIN memory_tasks m ON m.task=t.id
            WHERE m.owner=? AND {TASK_MODE_SQL}='professional' AND t.rowid<? AND (? IS NULL OR t.id=?)
                AND json_extract(t.body,'$.contextId')=t.id AND json_extract(t.body,'$.id')=t.id
                AND json_extract(t.body,'$.metadata.workflow.debug') IS NULL
                AND json_extract(t.body,'$.metadata.workflow.flow.id')=?
                AND json_extract(t.body,'$.metadata.workflow.flow.revision')=?
            ORDER BY t.rowid DESC LIMIT 21
            """, (owner, int(values[0]), task, task, flow, revision)).fetchall()
        items = [{"id": tid, "state": state, "timestamp": timestamp} for _, tid, state, timestamp in rows[:20]]
        if task is None:
            return {"revision": revision, "items": items, "next_before": rows[19][0] if len(rows) > 20 else None}
        if not items:
            raise ServiceError("NOT_FOUND", "此版本没有对应运行")
        events = con.execute("""
            SELECT body FROM task_events WHERE task_id=?
            AND json_extract(body,'$.kind') IN ('step','node_result','branch') ORDER BY seq
            """, (task,))
        nodes = summarize(json.loads(saved[0])["graph"], (json.loads(row[0]) for row in events), items[0]["state"])
        return {"revision": revision, "run": items[0], "nodes": nodes}
