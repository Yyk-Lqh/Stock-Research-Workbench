"""Read-only, owner-scoped execution history over stored task events."""
import json
import re
from datetime import date

from ..agent_service.contracts import ServiceError
from .execution import tool_counts
from .modes import MODES, TASK_MODE_SQL, TASK_OWNER_SQL
from .store import HISTORY_INDEX

SOURCES = ("mcp", "local", "market", "http", "check", "chart", "report", "mail")
STATES = ("completed", "failed", "canceled", "submitted", "simulated", "partial", "uncertain", "retry", "not_due")
# The same predicate lets SQLite seek terminal events without decoding charts or model streams.
TERMINAL = HISTORY_INDEX.split(" WHERE ", 1)[1]
FILTERS = {"binding": "e.binding", "task": "e.task_id", "workflow": "json_extract(t.body,'$.metadata.workflow.flow.id')",
           "step": "e.step", "code": "e.code"}


def invalid():
    raise ServiceError("INVALID_INPUT", "调用记录的筛选条件或分页参数无效")


def _filters(args):
    terms, params = [], []
    for name, column in FILTERS.items():
        if name not in args:
            continue
        value = args[name].strip()
        if not value or len(value) > (193 if name == "binding" else 128) or "\0" in value:
            invalid()
        if name == "code":
            if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,63}", value):
                invalid()
            value = value.upper()
        terms.append(f" AND {column}=?")
        params.append(value)
    for name, operator in (("start", ">="), ("end", "<=")):
        if name not in args:
            continue
        try:
            if date.fromisoformat(args[name]).isoformat() != args[name]:
                invalid()
        except ValueError:
            invalid()
        terms.append(f" AND date(e.stamp,'+8 hours'){operator}?")
        params.append(args[name])
    if "start" in args and "end" in args and args["start"] > args["end"]:
        invalid()
    return "".join(terms), params


# Check the JSON types before extraction. SQLite also returns text for objects
# and arrays, and represents JSON booleans as 0/1 in ordinary result columns.
EVENT_COLUMNS = """
    SELECT seq, task_id,
           CASE WHEN json_type(body,'$.timestamp')='text' THEN json_extract(body,'$.timestamp') END AS stamp,
           CASE WHEN json_type(body,'$.step')='text' THEN json_extract(body,'$.step') END AS step,
           json_extract(body,'$.status') AS status,
           CASE WHEN json_type(body,'$.duration_ms')='integer' THEN json_extract(body,'$.duration_ms') END AS duration,
           CASE WHEN json_type(body,'$.attempt')='integer' THEN json_extract(body,'$.attempt') END AS attempt,
           json_extract(body,'$.code') AS code,
           CASE WHEN json_extract(body,'$.kind')='mail' THEN 'mail'
                WHEN json_extract(body,'$.transport')='http' THEN 'http'
                WHEN json_type(body,'$.tool')='text' THEN json_extract(body,'$.tool') END AS binding,
           CASE WHEN json_extract(body,'$.kind')='mail' THEN 'mail'
                WHEN json_extract(body,'$.transport') IS NULL AND json_extract(body,'$.provider') IS NOT NULL
                    THEN 'mcp'
                ELSE json_extract(body,'$.transport') END AS source
"""

VISIBLE_COLUMNS = "e.seq,e.task_id,e.stamp,e.step,e.source,e.binding,e.status,e.duration,e.attempt,e.code"

# Join only the visible page to saved graph metadata and the immediately following
# event in the same task. Never infer an Agent turn from just a shared binding.
AGENT_RECEIPT = """
           CASE WHEN json_valid(a.body) THEN CASE
             WHEN json_extract(a.body,'$.kind')='agent_tool' AND json_extract(a.body,'$.tool')=p.binding
                  AND json_extract(a.body,'$.step')=p.step AND json_extract(a.body,'$.status')=p.status
                  AND json_type(a.body,'$.iteration')='integer'
             THEN json_array(json_extract(a.body,'$.iteration'),
                             CASE WHEN json_type(a.body,'$.input_keys')='array' THEN json_array_length(a.body,'$.input_keys') END,
                             CASE WHEN json_type(a.body,'$.output_keys')='array' THEN json_array_length(a.body,'$.output_keys') END,
                             json_extract(a.body,'$.strategy'),
                             CASE WHEN json_type(a.body,'$.order')='integer' THEN json_extract(a.body,'$.order') END) END END
"""
NEXT_EVENT = """
    LEFT JOIN task_events a ON a.seq=(SELECT min(seq) FROM task_events WHERE task_id=p.task_id AND seq>p.seq)
"""

DETAILS = f"""
    SELECT p.*,CASE WHEN json_type(t.body,'$.metadata.workflow.flow.id')='text'
                    THEN json_extract(t.body,'$.metadata.workflow.flow.id') END,
           CASE WHEN json_type(t.body,'$.metadata.workflow.flow.revision')='text'
                THEN json_extract(t.body,'$.metadata.workflow.flow.revision') END,
           (SELECT c.value FROM json_each(t.body,'$.metadata.workflow.graph.nodes') n,
                                 json_each(n.value,'$.data.config.contracts') c
            WHERE n.type='object' AND json_extract(n.value,'$.id')=p.step AND c.key=p.binding LIMIT 1),
           (SELECT json_group_array(DISTINCT json_extract(g.value,'$.target'))
            FROM json_each(t.body,'$.metadata.workflow.graph.edges') g
            WHERE g.type='object' AND json_extract(g.value,'$.source')=p.step AND json_type(g.value,'$.target')='text'),
           {AGENT_RECEIPT},
           CASE WHEN json_type(event.body,'$.tool_counts')='object'
                  THEN json_extract(event.body,'$.tool_counts') END
    FROM visible p JOIN tasks t ON p.task_id=t.id
    JOIN task_events event ON event.seq=p.seq
    {NEXT_EVENT}
    ORDER BY p.seq DESC
"""


def attempt_fields(stamp, source, binding, state, duration, attempt, code, agent):
    item = {"timestamp": stamp, "source": source, "binding": binding, "status": state,
            "duration_ms": duration if type(duration) is int and duration >= 0 else None,
            "attempt": attempt if type(attempt) is int and attempt > 0 else None,
            "code": code if isinstance(code, str) and re.fullmatch("[A-Z][A-Z0-9_]{0,63}", code) else None}
    if agent:
        turn, inputs, outputs, strategy, order = json.loads(agent)
        if type(turn) is int and turn > 0:
            item.update(iteration=turn, input_count=inputs, output_count=outputs)
            if strategy in ("function_calling", "fixed", "react"):
                item["strategy"] = strategy
            if type(order) is int and order > 0:
                item["order"] = order
    return item


def _item(row, mode):
    seq, task, stamp, step, kind, binding, state, duration, attempt, code, flow, revision, contract, targets, agent, counts = row
    item = attempt_fields(stamp, kind, binding, state, duration, attempt, code, agent)
    item.update(task=task, step=step, workflow=flow, revision=revision,
                contract=contract if isinstance(contract, str) and re.fullmatch("[a-f0-9]{64}", contract) else None,
                downstream=[s for s in json.loads(targets) if isinstance(s, str) and len(s) <= 128])
    if (mode == "professional" and isinstance(flow, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", flow)
            and isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{64}", revision)
            and isinstance(step, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", step)
            and re.fullmatch(r"[a-f0-9]{32}", task)):
        item["event_id"] = str(seq)
    if counts and len(counts) <= 512 and state == "completed":
        item.update(tool_counts(json.loads(counts)))
    return item


def call_in_run(con, task, seq):
    """Reuse the history projection inside the authorized revision and task snapshot."""
    row = con.execute(f"""
        WITH events AS ({EVENT_COLUMNS} FROM task_events WHERE task_id=? AND seq=? AND {TERMINAL}),
             visible AS (SELECT {VISIBLE_COLUMNS} FROM events e)
        {DETAILS}
        """, (task, seq)).fetchone()
    if row:
        item = _item(row, "professional")
        binding = item["binding"]
        if ("event_id" in item and item["source"] in SOURCES and item["status"] in STATES
                and isinstance(binding, str) and 1 <= len(binding) <= 193):
            return item
    raise ServiceError("NOT_FOUND", "此任务没有对应调用")


def page(store, owner, mode, query):
    if mode not in MODES or query.keys() - {"limit", "before", "q", "source", "status", "start", "end", "view", *FILTERS}:
        invalid()
    if any(len(values) != 1 for values in query.values()):
        invalid()
    args = {key: values[0] for key, values in query.items()}
    usage = args.get("view") == "usage"
    if "view" in args and (not usage or args.keys() - {"view"}):
        invalid()
    filters, params = _filters(args)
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
    # A long aggregation can cover many events per task. Evaluate ownership and
    # mode once per task there, but keep the indexed cursor seek for small pages.
    # Avoid visiting all of a task's model stream and chart events during aggregation.
    index = "INDEXED BY task_execution_history" if usage else ""
    if usage:
        scope = f"""WHERE e.task_id IN (
            SELECT t.id FROM memory_tasks m JOIN tasks t ON t.id=m.task
            WHERE m.owner=? AND {TASK_OWNER_SQL} AND CASE WHEN json_valid(t.body) THEN {TASK_MODE_SQL}=? END
        )"""
    else:
        scope = f"""JOIN memory_tasks m ON m.task=e.task_id JOIN tasks t ON t.id=e.task_id
            WHERE m.owner=? AND {TASK_OWNER_SQL} AND CASE WHEN json_valid(t.body) THEN {TASK_MODE_SQL}=? END"""
    # Reject unmatched bindings before extracting the rest of the event.
    search = ""
    values = [before, owner, mode]
    if term:
        search = "instr(lower(e.binding), lower(?))>0 AND"
        values.append(term)
    sql = f"""
        WITH events AS (
            {EVENT_COLUMNS}
            FROM task_events {index} WHERE seq < ? AND {TERMINAL}
        ), scoped AS (
        SELECT {VISIBLE_COLUMNS}
        FROM events e {scope}
          AND {search} e.source IN ({','.join('?' for _ in SOURCES)})
          AND e.status IN ({','.join('?' for _ in STATES)})
          AND typeof(e.binding)='text' AND length(e.binding) BETWEEN 1 AND 193
          AND (? IS NULL OR e.source=?) AND (? IS NULL OR e.status=?)
          {filters}
        )
    """
    values.extend((*SOURCES, *STATES, source, source, status, status, *params))
    # Both branches check ownership and mode in the same SELECT as their results.
    # Do not hold the workspace write lock during a potentially long aggregation.
    with store.history_reader() as con:
        if usage:
            # SQLite takes stamp from the row with the maximum event sequence per binding.
            rows = con.execute(sql + """
                SELECT binding,count(*),stamp,max(seq) FROM scoped GROUP BY binding ORDER BY max(seq) DESC LIMIT 2001
            """, values).fetchall()
            return {"items": [{"binding": b, "count": n, "recent": t} for b, n, t, _ in rows[:2000]],
                    "truncated": len(rows) > 2000}
        visible = ", visible AS (SELECT * FROM scoped ORDER BY seq DESC LIMIT ?) "
        rows = con.execute(sql + visible + DETAILS, (*values, limit + 1)).fetchall()
    items = [_item(row, mode) for row in rows[:limit]]
    return {"items": items, "next_before": str(rows[limit - 1][0]) if len(rows) > limit else None}
