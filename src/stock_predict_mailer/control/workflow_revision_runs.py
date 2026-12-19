"""Read-only, exact-revision execution evidence. Never return task or event bodies."""
import json
import re
from datetime import datetime

from ..agent_service.analysis import identity
from ..agent_service.contracts import ServiceError
from . import tool_history, workflow_call_timeline, workflow_run_trace
from .modes import INDEXED_TASK_SQL, TASK_MODE_SQL
from .workflow_chat import saved_revision
from .workflow_values import REFERENCES, error_branches, human_routes, matches_exit

TERMINAL = ("completed", "failed", "canceled")
TASK_STATES = (*TERMINAL, "submitted", "working", "input-required")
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


def _selected(graph, nodes, key, event):
    node = nodes[key]
    if event["kind"] == "model_exit":
        if node["type"] not in ("llm", "analysis") or not error_branches(node):
            return []
        port = event.get("selected")
    else:
        ports = event.get("selected")
        if ("candidates" in event or not isinstance(ports, list) or len(ports) != 1
                or not (node["type"] in ("branch", "classifier") or human_routes(node) or error_branches(node))):
            return []
        port = ports[0]
    if not isinstance(port, str):
        return []
    # A successful named output, an error port and a human action have distinct routing rules.
    return [i for i, edge in enumerate(graph["edges"])
            if edge["source"] == key and matches_exit(edge, nodes, {key: port})]


def summarize(graph, events, task_state):
    nodes = {node["id"]: node["data"] for node in graph["nodes"]}
    result = {}
    for event in events:
        key, kind = event.get("step"), event.get("kind")
        if not isinstance(key, str) or key not in nodes:
            continue
        if kind in ("branch", "model_exit"):
            selected = _selected(graph, nodes, key, event)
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
        if kind == "node_result" and nodes[key]["type"] == "tool":
            inputs = _inputs(event.get("tool_trace"), nodes)
            if inputs:
                row["inputs"] = inputs
    # An interrupted task can have a start event but no corresponding final event.
    if task_state in TERMINAL:
        for row in result.values():
            if row.get("state") in ("running", "needs_input"):
                row.pop("state")
    return {key: row for key, row in result.items() if row}


def _location(saved, nodes, key):
    graph = saved["graph"]
    labels = {node["id"]: node["data"].get("label") or node["id"] for node in graph["nodes"]}
    if key not in labels or len(labels) != len(graph["nodes"]):
        raise ServiceError("NOT_FOUND", "无法在保存版本中定位调用节点")

    def entry(node_id):
        return {"id": node_id, "label": labels[node_id], "state": nodes.get(node_id, {}).get("state")}

    def neighbors(upstream):
        start, end = ("target", "source") if upstream else ("source", "target")
        adjacent = {edge[end] for edge in graph["edges"] if edge[start] == key}
        result = []
        for candidate in labels:
            source, consumer = (candidate, key) if upstream else (key, candidate)
            evidence = [item["state"] for item in nodes.get(consumer, {}).get("inputs", [])
                        if item["source"] == source]
            if candidate in adjacent or evidence:
                result.append({**entry(candidate), "linked": candidate in adjacent, "inputs": evidence})
        return result

    return {"name": saved["name"], "node": entry(key), "upstream": neighbors(True), "downstream": neighbors(False)}


def _matches_snapshot(tid, state, timestamp, frozen, version):
    if not isinstance(tid, str) or not re.fullmatch("[a-f0-9]{32}", tid) or state not in TASK_STATES:
        return False
    try:
        datetime.fromisoformat(timestamp)
        return identity(json.loads(frozen)) == version
    except (TypeError, ValueError, RecursionError):
        return False


def read(chat, owner, flow, revision, query, task=None):
    if not re.fullmatch("[a-f0-9]{64}", revision) or task is not None and not re.fullmatch("[a-f0-9]{32}", task):
        raise ServiceError("INVALID_INPUT", "运行记录标识无效")
    parameter = "call" if task else "before"
    values = query.get(parameter, [str(2**63 - 1)])
    if (set(query) - {parameter} or len(values) != 1 or
            not re.fullmatch("[1-9][0-9]{0,18}", values[0]) or int(values[0]) >= 2**63):
        raise ServiceError("INVALID_INPUT", "调用编号或版本运行游标无效")
    before = 2**63 - 1 if task else int(values[0])
    with chat.store.history_reader() as con:
        # Keep visibility, task and events consistent even while a task is being updated.
        con.execute("BEGIN")
        definition = saved_revision(con, owner, flow, revision)
        version = definition["graph_version"]
        # Pin detail reads to the task primary key instead of scanning all newer runs.
        task_filter = "AND t.id=?" if task else ""
        scope = (owner, before, task) if task else (owner, before)
        candidates = con.execute(f"""
            SELECT t.rowid,t.id,json_extract(t.body,'$.status.state'),json_extract(t.body,'$.status.timestamp'),
                   json_extract(t.body,'$.metadata.workflow.graph')
            FROM tasks t JOIN memory_tasks m ON m.task=t.id
            WHERE m.owner=? AND t.rowid<? {task_filter} AND {INDEXED_TASK_SQL}
                AND CASE WHEN json_valid(t.body) THEN {TASK_MODE_SQL}='professional'
                AND json_extract(t.body,'$.contextId')=t.id AND json_extract(t.body,'$.id')=t.id
                AND json_extract(t.body,'$.metadata.workflow.debug') IS NULL
                AND json_extract(t.body,'$.metadata.workflow.flow.id')=?
                AND json_extract(t.body,'$.metadata.workflow.flow.revision')=?
                AND json_type(t.body,'$.metadata.workflow.graph')='object'
                AND json_extract(t.body,'$.metadata.workflow.version')=? END
            ORDER BY t.rowid DESC
            """, (*scope, flow, revision, version))
        rows = []
        for rowid, tid, state, timestamp, frozen in candidates:
            if _matches_snapshot(tid, state, timestamp, frozen, version):
                rows.append((rowid, tid, state, timestamp))
                if len(rows) == 21:
                    break
        items = [{"id": tid, "state": state, "timestamp": timestamp} for _, tid, state, timestamp in rows[:20]]
        if task is None:
            return {"revision": revision, "items": items, "next_before": rows[19][0] if len(rows) > 20 else None}
        if not items:
            raise ServiceError("NOT_FOUND", "此版本没有对应运行")
        call = tool_history.call_in_run(con, task, int(values[0])) if "call" in query else None
        events = con.execute("""
            SELECT body FROM task_events WHERE task_id=?
            AND CASE WHEN json_valid(body) THEN json_extract(body,'$.kind') IN
                ('step','node_result','branch','model','model_attempt','model_exit','model_failure','agent_failure',
                 'workflow_code_attempt','workflow_code_exit','workflow_http_exit','workflow_tool_recovery',
                 'workflow_subgraph_round','workflow_subgraph_stop') END ORDER BY seq
            """, (task,))
        graph = definition["graph"]
        trace = workflow_run_trace.Trace(graph)
        nodes = summarize(graph, trace.observe(json.loads(row[0]) for row in events), items[0]["state"])
        result = {"revision": revision, "run": items[0], "trace": trace.finish(con, task, nodes)}
        if call:
            location = _location(definition, nodes, call["step"])
            node = next(n for n in definition["graph"]["nodes"] if n["id"] == call["step"])
            timeline = workflow_call_timeline.read(con, call, node["data"].get("type"))
            return {**result, "call": call, "location": location, "timeline": timeline}
        return {**result, "nodes": nodes}
