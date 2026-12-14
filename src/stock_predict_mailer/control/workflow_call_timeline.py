"""Read a bounded window of terminal calls from an already authorized task snapshot."""
import json

from . import tool_history as history

RADIUS = 20

# Do not include arbitrary labels, arguments, response data or raw HTTP targets.
_QUERY = f"""
    WITH events AS (
        {history.EVENT_COLUMNS}
        FROM task_events WHERE task_id=? AND {history.TERMINAL} AND json_extract(body,'$.step')=?
    ), scoped AS (
        SELECT {history.VISIBLE_COLUMNS} FROM events e
        WHERE e.source IN ({','.join('?' for _ in history.SOURCES)})
        AND e.status IN ({','.join('?' for _ in history.STATES)})
        AND typeof(e.binding)='text' AND length(e.binding) BETWEEN 1 AND 193
    ), earlier AS (
        SELECT * FROM scoped WHERE seq<? ORDER BY seq DESC LIMIT ?
    ), later AS (
        SELECT * FROM scoped WHERE seq>=? ORDER BY seq LIMIT ?
    ), visible AS (
        SELECT * FROM earlier UNION ALL SELECT * FROM later
    )
    SELECT p.seq,p.stamp,p.source,p.binding,p.status,p.duration,p.attempt,p.code,
           {history.AGENT_RECEIPT},
           CASE WHEN json_valid(a.body) THEN CASE WHEN json_extract(a.body,'$.step')=p.step
                AND json_extract(a.body,'$.kind') IN ('workflow_tool_recovery','adjustment')
                THEN json_array(json_extract(a.body,'$.kind'),json_extract(a.body,'$.attempt'),
                                json_extract(a.body,'$.selected'),json_extract(a.body,'$.interval_ms'),
                                json_extract(a.body,'$.tool')) END END
    FROM visible p
    {history.NEXT_EVENT}
    ORDER BY p.seq
"""


def _decision(item, receipt):
    kind, attempt, selected, interval, tool = json.loads(receipt)
    if type(attempt) is not int or attempt < 1:
        return
    if kind == "adjustment":
        if tool == item["binding"] and item["attempt"] == attempt - 1:
            item["decision"] = "retry"
    elif attempt == item["attempt"] or (item["source"] == "market" and attempt == 1):
        if selected in ("value", "retry", "error", "empty", "stop"):
            item["decision"] = selected
            if selected == "retry" and type(interval) is int and 0 <= interval <= 5000:
                item["interval_ms"] = interval


def read(con, call, node_type):
    seq = int(call["event_id"])
    rows = con.execute(_QUERY, (call["task"], call["step"], *history.SOURCES, *history.STATES,
                                seq, RADIUS + 1, seq, RADIUS + 2)).fetchall()
    index = next(i for i, row in enumerate(rows) if row[0] == seq)
    before, after = index > RADIUS, len(rows) - index - 1 > RADIUS
    items = []
    for event, *fields, receipt in rows[max(0, index-RADIUS):index+RADIUS+1]:
        item = history.attempt_fields(*fields)
        item["event_id"] = str(event)
        # Agent orders and rounds are independent calls, even if they share a binding.
        if node_type in ("tool", "http") and "iteration" not in item:
            if receipt and node_type == "tool":
                _decision(item, receipt)
            number = item["attempt"]
            if number is not None and number > 1:
                previous = items[-1] if items else None
                if (previous and "iteration" not in previous and previous["binding"] == item["binding"]
                        and previous["source"] == item["source"] and previous["attempt"] == number - 1):
                    item["retry_of"] = previous["event_id"]
                elif previous or not before:
                    item["gap"] = True
        items.append(item)
    return {"items": items, "more_before": before, "more_after": after}
