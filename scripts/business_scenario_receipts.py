"""Positive projections for synthetic exercises. Never serialize a transport or store object."""
import hashlib
import math
import re
import secrets
from collections import Counter
from datetime import datetime
from threading import Lock

import httpx

MODES = ("standard", "professional")
TASK_STATES = ("submitted", "working", "running", "completed", "failed", "canceled", "needs_input", "input-required")
FORECAST_STATES = ("pending", "due", "evaluated", "not_due", "awaiting_observation", "ready")
EVENTS = ("tool", "model", "step", "mail", "role", "node_result", "workflow_reply", "workflow_wait",
          "workflow_input", "workflow_subgraph_round", "workflow_branch", "workflow_tool", "workflow_recovery",
          "workflow_iteration", "workflow_loop", "workflow_node", "progress", "status", "agent", "approval")
ERRORS = ("FORBIDDEN", "NOT_FOUND", "PERMISSION_DENIED", "CONFIG_CONFLICT", "INVALID_TOOL_DATA", "INVALID_INPUT",
          "INVALID_REQUEST", "TASK_CONFLICT", "WORKFLOW_CONFLICT", "INDEX_CHANGED", "BUSY", "SERVICE_STOPPING",
          "FORECAST_CONFLICT", "FORECAST_BUSY", "FORECAST_LIMIT", "MODE_CONFLICT", "INVALID_WORKFLOW",
          "DOCUMENT_CHANGED", "DOCUMENT_BUSY", "DOCUMENT_NOT_READY", "SOURCE_CHANGED", "MODEL_ERROR", "TIMEOUT",
          "DELETE_PENDING", "MEMORY_CONFLICT", "TOOL_UNAVAILABLE", "TOOL_NOT_INSTALLED", "MARKET_CONFIG",
          "MARKET_UNVERIFIED", "MARKET_KIND_MISMATCH", "MARKET_SYMBOL_MISMATCH", "STALE_CONTEXT")
NUMBERS = ("change_from_reference", "signed_error", "absolute_error", "mae", "rmse", "baseline_mae", "baseline_rmse")
COUNTS = ("count", "direction_count", "numeric_count", "correct_count", "evaluation_count", "total", "synced", "total_records")
FLAGS = ("direction_correct", "persisted", "fallback", "synthetic", "needs_sync")
IDS = ("task_id", "forecast_id", "forecast_record_id", "evaluation_id", "observation_id")
ROUTES = frozenset("""
    api tasks records research reports stock compare report events cancel continue approvals retry
    forecasts forecast preview evaluate market-observation workflows definitions revisions runs restore
    templates debug schedules schedule webhooks webhook triggers trigger mcp presets openapi-mock test
    tool-review call tools history watchlist memory conversations access settings install installations
    knowledge citations status graph nodes versions publish upload document documents
""".split())


def _object(value):
    return value if type(value) is dict else {}


def _list(value):
    return value if type(value) is list else []


def _choice(value, choices, other="other"):
    return value if type(value) is str and value in choices else other


def _counts(row, fields):
    return {k: row[k] for k in fields if type(row.get(k)) is int and 0 <= row[k] <= 10**9}


def _metrics(row):
    """Only numeric forecast statistics. No observed, predicted or reference level."""
    data = _counts(row, COUNTS)
    for k in NUMBERS:
        value = row.get(k)
        if k in row and (value is None or type(value) is int and abs(value) <= 10**15
                         or type(value) is float and math.isfinite(value)):
            data[k] = value
    for k in FLAGS:
        if type(row.get(k)) is bool:
            data[k] = row[k]
    if "direction_correct" in row and row["direction_correct"] is None:
        data["direction_correct"] = None
    for k, choices in (("realized_direction", ("up", "flat", "down")), ("unit", ("元", "CNY", "USD", "%", "点"))):
        if k in row:
            data[k] = _choice(row[k], choices)
    return data


def _instants(row):
    data = {}
    for key in ("as_of", "evaluated_at", "collected_at", "generated_at", "target_at"):
        value = row.get(key)
        if type(value) is str and len(value) <= 40:
            try:
                moment = datetime.fromisoformat(value)
                if moment.tzinfo is not None:
                    data[key] = moment.isoformat()
            except ValueError:
                pass
    return data


def _route(path):
    # Route components are never copied unless they are fixed API vocabulary.
    return "/" + "/".join(_choice(part, ROUTES, "{ref}") for part in path.strip("/").split("/")[:12])


def legacy_projection(value):
    """Read public fields on old synthetic rows. New files always use keyed references."""
    if type(value) in (list, tuple):
        return [legacy_projection(item) for item in value]
    row = _object(value)
    data = _metrics(row)
    if type(row.get("path")) is str and row["path"].startswith("/api/"):
        data["path"] = _route(row["path"])
    if type(row.get("status")) is int and 100 <= row["status"] < 600:
        data["status"] = row["status"]
    if type(row.get("forecast_id")) is str and re.fullmatch("[a-f0-9]{1,64}", row["forecast_id"]):
        data["forecast_id"] = row["forecast_id"]
    if type(row.get("metrics")) is dict:
        data["metrics"] = _metrics(row["metrics"])
    if "events" in row:
        data["events"] = legacy_projection(_list(row["events"]))
    return data


def _summary(output):
    """Only fixed categorical outcomes and sizes of workflow results."""
    row = _object(output)
    data = {}
    if "decision" in row:
        data["decision"] = _choice(row["decision"], ("approved", "more_evidence", "incomplete", "timeout"))
        data["opinion_count"] = sum(k in _object(row.get("opinions")) for k in ("research", "risk"))
        checks = _object(row.get("checks"))
        for k in ("checked_sources", "checked_risk"):
            if type(checks.get(k)) is bool:
                data[k] = checks[k]
    if all(k in row for k in ("first", "second", "third")):
        quotes = [_object(row[k]) for k in ("first", "second", "third")]
        data["quotes"] = [{"closes": len(_list(q.get("closes"))), "observations": len(_list(q.get("observations"))),
                           "adjustment": _choice(q.get("adjustment"), ("none", "hfq", "qfq"), "unknown"),
                           "synthetic": q.get("synthetic") is True} for q in quotes]
    if type(row.get("synthetic")) is bool:
        data["synthetic"] = row["synthetic"]
    if type(output) is list:
        data.update(items=len(output), missing=sum(item is None for item in output))
    return data


def _outputs(task):
    artifacts = _list(task.get("artifacts"))
    result = {"artifacts": len(artifacts), "outputs": []}
    for artifact in artifacts:
        for part in _list(_object(artifact).get("parts")):
            data = _object(_object(part).get("data"))
            if data.get("workflow_debug") is True:
                result["debug_skipped"] = data.get("skipped") is True
            for item in _list(data.get("workflow_outputs")):
                result["outputs"].append(_summary(_object(item).get("value")))
    return result


class ScenarioReceipt:
    """One disposable correlation key per test, never written to the evidence directory."""

    def __init__(self):
        self._key = secrets.token_bytes(32)
        self._lock = Lock()
        self.requests = []
        self.runs = {}
        self.operations = []

    def _ref(self, value, domain):
        if type(value) is not str or not value:
            return None
        payload = (domain + "\0" + value).encode("utf8", "replace")
        return domain + "-" + hashlib.blake2s(payload, key=self._key, digest_size=12).hexdigest()

    def _identity(self, row):
        return {k: self._ref(row[k], k.removesuffix("_id")) for k in IDS if type(row.get(k)) is str and row[k]}

    def _forecast_item(self, row):
        row = _object(row)
        data = self._identity(row) | _metrics(row) | _instants(row)
        if "state" in row:
            data["state"] = _choice(row["state"], FORECAST_STATES)
        if type(row.get("metrics")) is dict:
            data["metrics"] = _metrics(row["metrics"])
        if "trend" in row:
            data["trend"] = []
            for item in _list(row["trend"])[:12]:
                month = _object(item).get("month")
                if type(month) is str and re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", month):
                    data["trend"].append({"month": month, **_metrics(item)})
        return data

    def forecast(self, request, body):
        if request.url.path == "/api/forecasts":
            filters = {}
            for key, choices in (("review", ("summary", "stats", "1")), ("state", FORECAST_STATES)):
                if key in request.url.params:
                    filters[key] = _choice(request.url.params[key], choices)
            limit = request.url.params.get("limit", "")
            if re.fullmatch("[0-9]{1,4}", limit):
                filters["limit"] = int(limit)
            data = self._forecast_item(body)
            if "counts" in body:
                data["counts"] = _counts(_object(body["counts"]), ("pending", "due", "evaluated"))
            for key in ("items", "recent", "groups"):
                if key in body:
                    data[key] = [self._forecast_item(item) for item in _list(body[key])]
            if "next_before" in body:
                data["has_more"] = body["next_before"] is not None
            return {"filter": filters, "result": data}
        data = self._forecast_item(body)
        if "record" in body:
            data.update(self._identity(_object(body["record"])))
            data["evaluation_ids"] = [self._ref(item["evaluation_id"], "evaluation")
                                      for item in _list(body.get("evaluations")) if _object(item).get("evaluation_id")]
        if "evaluation" in body:
            data.update(self._forecast_item(body["evaluation"]))
        if "quality" in body:
            quality = _object(body["quality"])
            data["quality"] = _counts(quality, ("rows", "accepted", "rejected", "duplicates", "count",
                                               "excluded_future", "excluded_unavailable", "excluded_suspended", "duplicate_rows"))
            data["quality"]["issues"] = len(_list(quality.get("issues")))
        return data

    def _run(self, tid):
        key = self._ref(tid, "task")
        return self.runs.setdefault(key, {"state": "unknown", "events": [], "nodes": [], "result": {}})

    def task(self, task):
        row = _object(task)
        if not row.get("id") or type(row["id"]) is not str:
            return
        state = _choice(_object(row.get("status")).get("state"), TASK_STATES)
        with self._lock:
            run = self._run(row["id"])
            run.update(state=state, result=_outputs(row))
            metadata = _object(row.get("metadata"))
            if error := _object(metadata.get("error")).get("code"):
                run["error"] = _choice(error, ERRORS)
            ref = _object(_object(metadata.get("workflow")).get("flow"))
            if revision := self._ref(ref.get("revision"), "revision"):
                run["revision"] = revision

    def event(self, tid, event):
        if type(tid) is not str or not tid:
            return
        row = _object(event)
        item = {"kind": _choice(row.get("kind"), EVENTS)}
        if "status" in row:
            item["status"] = _choice(row["status"], (*TASK_STATES, "skipped", "started", "succeeded"))
        if step := self._ref(row.get("step"), "step"):
            item["step"] = step
        item.update(_counts(row, ("attempt", "index", "retries")))
        with self._lock:
            run = self._run(tid)
            run["events"].append(item)
            if item["kind"] in ("node_result", "step"):
                run["nodes"].append(item)

    def _replay(self, body):
        summary = Counter()
        for entry in _list(body.get("trace")):
            node = _object(entry)
            summary.update(_counts(node, ("retries",)))
            summary.update(_counts(_object(node.get("subgraph")), ("rounds", "completed", "failed", "canceled", "defaults")))
        states = Counter(_choice(_object(row).get("state"), (*TASK_STATES, "skipped"))
                         for row in _object(body.get("nodes")).values())
        return {"subgraph": dict(summary), "node_states": dict(states)}

    def _report(self, raw):
        row = _object(raw)
        summary = {"id": self._ref(row.get("id"), "task"), "has_conversation": bool(row.get("conversation_id")),
                   "analysis_status": _choice(row.get("analysis_status"), ("ok", "degraded"), None)}
        if "direction" in row:
            summary["direction"] = _choice(row["direction"], ("up", "flat", "down"), None)
        if model := self._ref(row.get("model_version"), "model"):
            summary["model_version"] = model
        return summary | _counts(row, ("count",))

    def _history(self, item, body, path):
        if path == "/api/memory/watchlist":
            refs = [ref for symbol in _list(body.get("symbols")) if (ref := self._ref(symbol, "symbol"))]
            item["watchlist"] = {"symbols": refs, "items": len(refs), **_counts(body, ("revision",))}
        if path.startswith("/api/memory/tools"):
            if path.endswith("/history"):
                entries = []
                for raw in _list(body.get("items")):
                    row = _object(raw)
                    entries.append({"binding": self._ref(row.get("binding"), "binding"),
                                    "task": self._ref(row.get("task"), "task"), **_counts(row, ("count",))})
                item["history"] = {"items": entries}
            if "tools" in body:
                tools = [_object(tool) for tool in _list(body["tools"])]
                item["installed"] = sum(tool.get("installed") is True for tool in tools)
                item["market_revisions"] = [ref for tool in tools if (ref := self._ref(tool.get("market_revision"), "revision"))]
        for key in ("research", "reports", "stock", "compare"):
            if path == "/api/tasks/" + key:
                data = {"items": [self._report(row) for row in _list(body.get("items"))],
                        "has_more": body.get("next_before") is not None}
                if key == "stock":
                    data["watched"] = body.get("watched") is True
                    data["latest"] = self._report(body["latest"]) if type(body.get("latest")) is dict else None
                item[key] = data

    def request(self, request, response):
        """Never read a request body. Retain only the loopback API's public result counters."""
        path = request.url.path
        if request.url.host != "127.0.0.1" or not path.startswith((
                "/api/tasks", "/api/forecasts", "/api/workflows/", "/api/mcp/", "/api/memory/tools",
                "/api/memory/watchlist", "/api/memory/conversations")):
            return
        try:
            body = _object(response.json())
        except (ValueError, RecursionError, httpx.ResponseNotRead):
            body = {}
        if (path.startswith("/api/tasks/") and path.count("/") == 3 and request.method == "GET"
                and response.is_success and body.get("id") and type(body.get("status")) is dict):
            # Exclude repeated polling, while retaining the actual final task output.
            if body["status"].get("state") in ("completed", "failed", "canceled"):
                self.task(body)
            return
        item = {"path": _route(path), "method": _choice(request.method, ("GET", "POST", "PUT", "PATCH", "DELETE")),
                "status": response.status_code, "mode": _choice(request.headers.get("X-Analysis-Mode"), MODES, None)}
        parts = path.strip("/").split("/")
        if path.startswith("/api/tasks/") and len(parts) >= 3 and parts[2] not in ROUTES:
            item["id"] = self._ref(parts[2], "task")
        if response.status_code == 202 and "id" in body:
            item["id"] = self._ref(body["id"], "task")
        if not response.is_success:
            item["error"] = _choice(_object(body.get("error")).get("code"), ERRORS)
        if path == "/api/forecasts" or (path.startswith("/api/tasks/") and path.endswith((
                "/forecast", "/forecast/preview", "/forecast/evaluate", "/forecast/market-observation"))):
            item["forecast"] = self.forecast(request, body) if response.is_success else {"error": item["error"]}
        elif response.is_success:
            if "items" in body:
                item["items"] = len(_list(body["items"]))
            if "checks" in body:
                checks = [_object(check) for check in _list(body["checks"])]
                item["checks"] = [{"accepted": check.get("reason") is None and not check.get("code"),
                                   "binding": self._ref(check.get("binding"), "binding"),
                                   "code": _choice(check.get("code"), ERRORS, None)} for check in checks]
            if type(body.get("created")) is bool:
                item["created"] = body["created"]
            if "trace" in body or "nodes" in body:
                item["replay"] = self._replay(body)
            if path.startswith("/api/workflows/") and (tid := _object(body.get("task")).get("id")):
                item["id"] = self._ref(tid, "task")
            if profile := self._ref(_object(body.get("profile")).get("id"), "profile"):
                item["profile"] = profile
            if revision := self._ref(body.get("revision"), "revision"):
                item["revision"] = revision
            self._history(item, body, path)
        with self._lock:
            self.requests.append(item)

    def operation(self, name, result=None, *, error=None):
        """Methods called directly by the tests have no corresponding HTTP response."""
        name = _choice(name, ("submit", "schedule", "search", "citation", "retire", "delete", "check_hits"))
        item = {"kind": name, "status": "ok" if error is None else "failed"}
        data = _object(result)
        if error is not None:
            item["error"] = _choice(getattr(error, "code", None), ERRORS)
        elif name == "search":
            results = _list(data.get("results"))
            item["hits"] = len(results)
            item["documents"] = [ref for row in results if (ref := self._ref(_object(row).get("document_id"), "document"))]
        elif name == "schedule":
            item["state"] = _choice(data.get("last_status"), ("submitted", "missed", "failed", "pending"), None)
            if task := self._ref(data.get("last_task"), "task"):
                item["id"] = task
        elif name == "submit" and (task := self._ref(data.get("id"), "task")):
            item["id"] = task
        with self._lock:
            self.operations.append(item)
