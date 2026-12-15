"""Aggregate authorized run evidence without exposing parameter values or event bodies."""
import re
from collections import Counter, defaultdict

from . import tool_history as history

# Group before returning to Python. Retain only a pointer to the latest visible call.
_CALLS = f"""
    WITH events AS ({history.EVENT_COLUMNS} FROM task_events WHERE task_id=? AND {history.TERMINAL})
    SELECT step, count(*), max(seq),
           sum(CASE WHEN typeof(attempt)='integer' AND attempt>1 THEN 1 ELSE 0 END)
    FROM events
    WHERE source IN ({','.join('?' for _ in history.SOURCES)})
      AND status IN ({','.join('?' for _ in history.STATES)})
      AND typeof(binding)='text' AND length(binding) BETWEEN 1 AND 193
    GROUP BY step
"""


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _shape(summary):
    # Even keys may be user data. Count only top-level types in the recorded preview.
    kinds = {list: "array", dict: "object", str: "string", int: "number", float: "number", bool: "boolean", type(None): "null"}
    return dict(Counter(kinds[type(value)] for value in summary.values())) if isinstance(summary, dict) else None


class Trace:
    def __init__(self, graph):
        self.rows = {node["id"]: dict(id=node["id"], order=None, parents=None, calls=0, call=None,
                                     duration_ms=None, retries=0, models=0, tokens=None, shape=None)
                     for node in graph["nodes"]}
        self.sources = defaultdict(set)
        for edge in graph["edges"]:
            self.sources[edge["target"]].add(edge["source"])
        self.retry_nodes = {node["id"] for node in graph["nodes"] if node["data"]["type"] in ("tool", "http")}
        self.started = Counter()
        self.finished = Counter()
        self.order = 0

    def observe(self, events):
        for event in events:
            yield event
            key = event.get("step")
            if isinstance(key, str) and key in self.rows:
                self.record(key, event)

    def record(self, key, event):
        row = self.rows[key]
        kind = event["kind"]
        if kind == "model":
            self.started[key] += 1
        elif kind == "model_attempt":
            usage = event.get("usage")
            total = _count(usage.get("total_tokens")) if isinstance(usage, dict) else None
            prior = row["tokens"] if self.finished[key] else 0
            row["tokens"] = prior + total if prior is not None and total is not None else None
            self.finished[key] += 1
        elif kind == "branch" and "candidates" in event:
            self.parents(key, event.get("selected"))
        elif kind in ("step", "node_result"):
            state = event.get("status")
            if state == "running":
                row.update(duration_ms=None, shape=None)
                row.pop("code", None)
                if "active_parents" in event:
                    self.parents(key, event["active_parents"])
            if state in ("running", "needs_input", "completed", "degraded", "failed", "canceled") and row["order"] is None:
                self.order += 1
                row["order"] = self.order
            if kind == "step" and _count(event.get("duration_ms")) is not None:
                row["duration_ms"] = event["duration_ms"]
            if kind == "node_result":
                row["shape"] = _shape(event.get("summary"))
                row["reported_retries"] = _count(event.get("retries"))
            code = event.get("code")
            if isinstance(code, str) and re.fullmatch("[A-Z][A-Z0-9_]{0,63}", code):
                row["code"] = code

    def parents(self, key, ids):
        self.rows[key]["parents"] = None
        if isinstance(ids, list) and all(isinstance(i, str) and i in self.sources[key] for i in ids):
            self.rows[key]["parents"] = list(dict.fromkeys(ids))

    def finish(self, con, task, nodes):
        for key, count, event, retries in con.execute(_CALLS, (task, *history.SOURCES, *history.STATES)):
            if key in self.rows:
                self.rows[key].update(calls=count, call=str(event))
                if key in self.retry_nodes:
                    self.rows[key]["retries"] = retries
        for key, row in self.rows.items():
            row["state"] = nodes.get(key, {}).get("state")
            row["models"] = max(self.started[key], self.finished[key])
            if self.started[key] > self.finished[key]:
                row["tokens"] = None
        return sorted(self.rows.values(), key=lambda row: row["order"] or len(self.rows) + 1)
