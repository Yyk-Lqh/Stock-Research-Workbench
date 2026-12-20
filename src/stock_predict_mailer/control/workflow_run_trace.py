"""Aggregate authorized run evidence without exposing parameter values or event bodies."""
import re
from collections import Counter, defaultdict

from . import tool_history as history
from . import workflow_agent, workflow_llm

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


def _code_retries(config, attempts):
    """Count only a consecutive sequence of attempts after a recorded failure."""
    limit = config.get("retry", {}).get("count", 0) + 1
    count = 0
    for attempt in attempts if isinstance(attempts, list) else ():
        if (count == limit or not isinstance(attempt, dict) or _count(attempt.get("attempt")) != count + 1
                or attempt.get("status") not in ("failed", "completed")):
            break
        count += 1
        if attempt["status"] == "completed":
            break
    return max(0, count - 1)


def _empty_stats():
    return dict(rounds=0, completed=0, failed=0, canceled=0, defaults=0, stop=None)


def _exit(node, event, defaulted):
    kind, config = node["type"], node.get("config", {})
    selected = event.get("selected")
    if event["kind"] == "model_exit" and kind in ("llm", "analysis"):
        if selected == "value":
            return "default" if defaulted else "value"
        outputs = workflow_llm.typed_outputs(config) if kind == "llm" else workflow_agent.outputs(config)
        if "error" in outputs and selected == outputs["error"][0]:
            return "error"
    elif event["kind"] == "branch" and kind == "tool" and event.get("strategy") == "tool":
        if selected in (["value"], ["empty"], ["error"]):
            return selected[0]
    elif (event["kind"], kind) in (("workflow_code_exit", "code"), ("workflow_http_exit", "http"),
                                   ("workflow_tool_recovery", "tool")):
        if selected in ("value", "default", "error", "empty"):
            return selected
    return None


class Trace:
    def __init__(self, graph):
        self.nodes = {node["id"]: node["data"] for node in graph["nodes"]}
        self.rows = {node["id"]: dict(id=node["id"], order=None, parents=None, calls=0, call=None,
                                     duration_ms=None, retries=0, models=0, tokens=None, shape=None)
                     for node in graph["nodes"]}
        self.sources = defaultdict(set)
        for edge in graph["edges"]:
            self.sources[edge["target"]].add(edge["source"])
        self.retry_nodes = {node["id"] for node in graph["nodes"] if node["data"]["type"] in ("tool", "http")}
        self.started = Counter()
        self.finished = Counter()
        self.model_retry = {}
        self.code_attempts = defaultdict(list)
        self.rounds = defaultdict(set)
        self.defaults = set()
        self.order = 0

    def observe(self, events):
        for event in events:
            yield event
            key = event.get("step")
            if isinstance(key, str) and key in self.rows:
                self.record(key, event)

    def record(self, key, event):
        row = self.rows[key]
        node = self.nodes[key]
        kind = event["kind"]
        if kind == "model":
            self.started[key] += 1
        elif kind == "model_attempt":
            attempt = _count(event.get("attempt"))
            expected = self.model_retry.pop(key, None)
            if expected and attempt == expected and event.get("status") in ("completed", "failed", "canceled"):
                row["retries"] += 1
            if attempt and attempt in (1, expected) and event.get("status") == "failed":
                self.model_retry[key] = attempt + 1
            usage = event.get("usage")
            total = _count(usage.get("total_tokens")) if isinstance(usage, dict) else None
            prior = row["tokens"] if self.finished[key] else 0
            row["tokens"] = prior + total if prior is not None and total is not None else None
            self.finished[key] += 1
        elif kind == "branch" and "candidates" in event:
            self.parents(key, event.get("selected"))
        elif kind == "workflow_code_attempt" and node["type"] == "code":
            if len(self.code_attempts[key]) < 11:
                self.code_attempts[key].append(event)
        elif kind in ("workflow_subgraph_round", "workflow_subgraph_stop"):
            self.subgraph(key, event)
        elif kind in ("model_failure", "agent_failure") and event.get("policy") == "default":
            self.defaults.add(key)
        elif kind in ("step", "node_result"):
            state = event.get("status")
            if state == "running":
                row.update(duration_ms=None, shape=None)
                row.pop("code", None)
                row.pop("exit", None)
                row.pop("subgraph", None)
                self.rounds.pop(key, None)
                self.code_attempts.pop(key, None)
                self.model_retry.pop(key, None)
                self.defaults.discard(key)
                if "active_parents" in event:
                    self.parents(key, event["active_parents"])
            if state in ("running", "needs_input", "completed", "degraded", "failed", "canceled") and row["order"] is None:
                self.order += 1
                row["order"] = self.order
            if kind == "step" and _count(event.get("duration_ms")) is not None:
                row["duration_ms"] = event["duration_ms"]
            if kind == "node_result":
                summary = event.get("summary")
                row["shape"] = _shape(summary)
                row["reported_retries"] = _count(event.get("retries"))
                if (node["type"] == "iteration" and "body" in node.get("config", {}) and state == "completed"
                        and isinstance(summary, dict) and _count(summary.get("processed")) == _count(summary.get("skipped")) == 0):
                    row.setdefault("subgraph", _empty_stats())
            code = event.get("code")
            if isinstance(code, str) and re.fullmatch("[A-Z][A-Z0-9_]{0,63}", code):
                row["code"] = code
        elif port := _exit(node, event, key in self.defaults):
            row["exit"] = port

    def subgraph(self, key, event):
        node, row = self.nodes[key], self.rows[key]
        kind, config = node["type"], node.get("config", {})
        if kind not in ("loop", "iteration") or "body" not in config:
            return
        seen = self.rounds[key]
        stats = row.get("subgraph") or _empty_stats()
        if event["kind"] == "workflow_subgraph_stop":
            reason = event.get("reason")
            if (kind == "loop" and reason in ("break", "condition", "limit")
                    and _count(event.get("rounds")) == len(seen) == stats["completed"]
                    and (reason != "limit" or len(seen) == config["limit"])):
                stats["stop"] = reason
                row["subgraph"] = stats
            return
        index, status = _count(event.get("index")), event.get("status")
        if (event.get("mode") != kind or status not in ("completed", "failed", "canceled")
                or index is None or index >= config["limit"] or index in seen or stats["stop"]
                or kind == "loop" and index != len(seen)):
            return
        seen.add(index)
        stats["rounds"] += 1
        stats[status] += 1
        codes = {child["id"]: child["data"]["config"] for child in config["body"]["nodes"]
                 if child["data"]["type"] == "code"}
        children = event.get("nodes")
        for child in children if isinstance(children, list) else ():
            name = child.get("node") if isinstance(child, dict) else None
            if not isinstance(name, str) or name not in codes:
                continue
            cfg = codes.pop(name)
            row["retries"] += _code_retries(cfg, child.get("attempts"))
            if child.get("exit") == "default" and cfg.get("on_error", {}).get("mode") == "default":
                stats["defaults"] += 1
        row["subgraph"] = stats

    def parents(self, key, ids):
        self.rows[key]["parents"] = None
        if isinstance(ids, list) and all(isinstance(i, str) and i in self.sources[key] for i in ids):
            self.rows[key]["parents"] = list(dict.fromkeys(ids))

    def finish(self, con, task, nodes):
        for key, attempts in self.code_attempts.items():
            self.rows[key]["retries"] = _code_retries(self.nodes[key]["config"], attempts)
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
