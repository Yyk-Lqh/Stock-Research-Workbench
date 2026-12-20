"""Bounded, read-only archive views reached only through accessible tasks."""
from ..agent_service.contracts import ServiceError, decode, instant, number, string, utcnow
from ..agent_service.forecast_archive import KEY, MAX_READ, ForecastArchive
from ..agent_service.input_evidence import canonical
from .forecast_scope import check_scope
from .modes import TASK_MODE_SQL, TASK_OWNER_SQL, TASK_SHAPE_SQL, require_mode, task_mode

MAX_BODY = 2 * 1024 * 1024
MAX_RESPONSE = 2 * 1024 * 1024


def fail(code, message):
    raise ServiceError(code, message)


class Reader:
    def __init__(self, store):
        self.store, self.bytes = store, 0
        self.archive = ForecastArchive(store.root)
        self.now = utcnow()
        self.expected = {}
        self.analysis = None
        self.scope = None

    def body(self, raw):
        if not isinstance(raw, bytes):
            fail("FORECAST_CORRUPT", "关联任务记录无法解析")
        self.consume(len(raw))
        if len(raw) > MAX_BODY:
            fail("FORECAST_LIMIT", "任务记录超过预测列表读取上限")
        try:
            value = decode(raw, max_bytes=MAX_BODY)
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except (ServiceError, ValueError):
            fail("FORECAST_CORRUPT", "关联任务记录无法解析")

    def consume(self, size):
        self.bytes += size
        if self.bytes > MAX_READ:
            fail("FORECAST_LIMIT", "预测任务查询超过读取预算，请缩小分页")

    def key(self, con, tid, *, scope=None):
        row = con.execute(f"""SELECT substr(CAST(t.body AS BLOB),1,?),m.owner,{TASK_SHAPE_SQL} FROM tasks t
                             LEFT JOIN memory_tasks m ON m.task=t.id WHERE t.id=? AND {TASK_OWNER_SQL}""",
                          (MAX_BODY + 1, tid)).fetchone()
        if row is None:
            fail("NOT_FOUND", "任务不存在")
        if scope is not None and row[1] != scope[0]:
            fail("FORBIDDEN", "关联任务的归属已变化，请重新打开预测")
        task = self.body(row[0])
        if not row[2] or task.get("id") != tid:
            fail("FORECAST_CORRUPT", "关联任务编号或任务结构异常，请核对原任务")
        mode = task_mode(task)
        if scope is not None:
            require_mode(mode, scope[1])
        self.scope = (row[1], mode)
        self.analysis = None
        try:
            analysis = task["artifacts"][0]["parts"][0]["data"]["analysis"]
            evidence = analysis["forecast_evidence"]
            key = evidence["forecast_id"]
            snapshot = evidence.get("integrity_id")
            if key is not None:
                self.analysis = analysis
        except (KeyError, IndexError, TypeError):
            key = snapshot = None
        key = self.registration(con, tid, key, snapshot)
        if key is not None:
            check_scope(con, [key], *self.scope)
        return key

    def registration(self, con, tid, key, snapshot):
        # A failed task may have only a registration event. If a report also
        # exists, neither source may silently replace the other's snapshot.
        event_row = con.execute("""
            SELECT substr(CAST(body AS BLOB),1,?) FROM task_events INDEXED BY personal_forecast_event
            WHERE task_id=? AND CASE WHEN json_valid(body) THEN json_extract(body,'$.kind')='forecast' ELSE 0 END
            ORDER BY seq LIMIT 1""", (MAX_BODY + 1, tid)).fetchone()
        if event_row:
            event = self.body(event_row[0])
            registered = event.get("forecast_id")
            if key is None:
                key, snapshot = registered, None
            elif registered is not None and registered != key:
                fail("FORECAST_CONFLICT", "报告与归档事件中的预测标识不一致")
            if key is None:
                fail("FORECAST_CORRUPT", "关联任务缺少预测标识")
        if key is not None and (not isinstance(key, str) or not KEY.fullmatch(key)):
            fail("FORECAST_CORRUPT", "关联任务的预测标识无效")
        if key is not None:
            self.bind(key, snapshot)
            if event_row:
                self.bind(key, event.get("forecast_record_id"))
        return key

    def bind(self, key, snapshot):
        if snapshot is None:  # Some historical links only stored the forecast key.
            return
        if not isinstance(snapshot, str) or not KEY.fullmatch(snapshot) or self.expected.setdefault(key, snapshot) != snapshot:
            fail("FORECAST_CONFLICT", "关联任务的预测快照不一致，请核对原始报告")

    def view(self, key, *, as_of=None):
        result = self.archive.show(key, as_of=as_of, now=self.now)
        self.consume(self.archive.read_bytes)
        self.bind(key, result["record"]["integrity_id"])
        if self.analysis and "prediction" in self.analysis and canonical(self.analysis["prediction"]) != canonical(result["record"]["prediction"]):
            fail("FORECAST_CONFLICT", "原报告预测与归档不一致，请核对任务和快照")
        return result


def bounded(value):
    if len(canonical(value)) > MAX_RESPONSE:
        fail("FORECAST_LIMIT", "预测查询响应超过 2 MiB，请缩小分页")
    return value


def listing(store, owner=None, *, before=2**63 - 1, limit=20, state="all", mode=None):
    if (type(before) is not int or not 0 <= before <= 2**63 - 1 or type(limit) is not int or not 1 <= limit <= 50
            or state not in ("all", "pending", "due", "evaluated")):
        fail("INVALID_INPUT", "预测列表分页或状态无效")
    reader, items, seen = Reader(store), [], set()
    with store.db() as con:
        con.execute("BEGIN")
        rows = con.execute(f"""SELECT t.rowid,t.id FROM tasks t LEFT JOIN memory_tasks m ON m.task=t.id
                           WHERE t.rowid<? AND (m.owner IS NULL OR m.owner=?)
                           AND {TASK_OWNER_SQL}
                           AND CASE WHEN ? IS NULL THEN 1 WHEN {TASK_SHAPE_SQL} THEN {TASK_MODE_SQL}=? END
                           ORDER BY t.rowid DESC LIMIT ?""",
                           (before, owner, mode, mode, limit + 1)).fetchall()
        for _, tid in rows[:limit]:
            key = reader.key(con, tid)
            if key is None or key in seen:
                continue
            seen.add(key)
            view = reader.view(key)
            if state != "all" and view["state"] != state:
                continue
            record = view["record"]
            latest = view["evaluations"][-1] if view["evaluations"] else None
            items.append({"task_id": tid, "forecast_id": key, "state": view["state"], "subject": record["prediction"]["subject"],
                          "synthetic": record["prediction"]["synthetic"], "target_at": record["definition"]["target_at"],
                          "metric": record["definition"]["metric"], "unit": record["definition"]["unit"],
                          "registered_at": record["registered_at"], "generated_at": record["prediction"]["generated_at"],
                          "evaluation_count": len(view["evaluations"]),
                          "latest_metrics": latest["metrics"] if latest else None})
    return bounded({"items": items, "as_of": reader.now.isoformat(), "scanned_tasks": min(limit, len(rows)),
                    "next_before": rows[limit - 1][0] if len(rows) > limit else None})


def detail(store, tid, *, scope=None):
    """Caller must apply the existing task-owner guard before invoking this."""
    reader = Reader(store)
    with store.db() as con:
        con.execute("BEGIN")
        key = reader.key(con, tid, scope=scope)
    if key is None:
        fail("NOT_FOUND", "此任务没有关联的预测归档")
    view = reader.view(key)
    analysis = reader.analysis or {}
    # A historical report may include material added after the prediction.
    # Show only facts known at issue; keep the complete report a separate link.
    issued = instant(view["record"]["prediction"]["generated_at"])
    basis = {"has_report": bool(analysis.get("analysis_id")), "facts": [], "fact_count": 0}
    try:
        if any(not isinstance(analysis.get(k, []), list) for k in ("facts", "limitations", "risks")):
            raise ValueError()
        for fact in analysis.get("facts", []):
            if instant(fact["observed_at"]) <= instant(fact["available_at"]) <= issued:
                basis["fact_count"] += 1
                if len(basis["facts"]) < 8:
                    item = {k: string(fact[k]) for k in ("name", "unit", "source", "observed_at", "available_at")}
                    item["value"] = string(fact["value"]) if isinstance(fact["value"], str) else number(fact["value"])
                    basis["facts"].append(item)
        for k in ("limitations", "risks"):
            basis[k] = analysis.get(k, [])[:4]
            if any(not isinstance(line, str) for line in basis[k]):
                raise ValueError()
    except (KeyError, TypeError, ValueError, ServiceError):
        fail("FORECAST_CORRUPT", "原报告中的预测依据格式无效")
    return bounded({"task_id": tid, "mode": reader.scope[1], **view, "basis": basis})
