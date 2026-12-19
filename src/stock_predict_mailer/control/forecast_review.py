"""Owner-scoped standard forecasts, grouped only after verifying archive receipts."""
import math
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from ..agent_service import forecast_archive
from ..agent_service.contracts import instant
from . import forecast_views
from .forecast_scope import check_scope
from .forecast_views import Reader, bounded, fail
from .modes import INDEXED_TASK_SQL, STANDARD, TASK_MODE_SQL
from .personal_watchlist import canonical_symbol
from .task_records import MAIN_RUN

STATES = ("pending", "due", "evaluated")
ZONE = ZoneInfo("Asia/Shanghai")
# These fields are both comparison boundaries and the labels shown to the user.
# A horizon is a duration or a local day count, not a single target timestamp.
GROUP_FIELDS = ("metric", "unit", "synthetic", "flat_tolerance", "model_version", "timezone")
HOME_READS = 20
# Byte limits alone allow thousands of tiny files to block one cold request.
# A normal workspace (at most 1,000 records) needs up to three batches for
# small records. Large receipts are also subject to the stricter byte budget.
COLD_RECORDS = 384
WORKERS = 8
# Shared by all requests and workspaces. Threads start on first use only.
POOL = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="forecast-review")
KEY = "json_extract(t.body,'$.artifacts[0].parts[0].data.analysis.forecast_evidence.forecast_id')"
RECEIPT = "json_extract(t.body,'$.artifacts[0].parts[0].data.analysis.forecast_evidence.integrity_id')"
EVENT_KEY = "json_extract(e.body,'$.forecast_id')"
EVENT_RECEIPT = "json_extract(e.body,'$.forecast_record_id')"
PERSONAL = f"{TASK_MODE_SQL}='standard' AND {MAIN_RUN}"
ARTIFACT = f"CASE WHEN json_valid(t.body) THEN {PERSONAL} AND {KEY} IS NOT NULL ELSE 0 END"
EVENT = "CASE WHEN json_valid(e.body) THEN json_extract(e.body,'$.kind')='forecast' ELSE 0 END"


def _options(query):
    if any(len(values) != 1 for values in query.values()):
        fail("INVALID_INPUT", "复盘查询不能重复提供参数")
    opts = {key: values[0] for key, values in query.items()}
    kind = opts.pop("review", None)
    fields = {"1": {"subject", "start", "end", "state", "before", "limit"},
              "stats": {"subject", "start", "end", "before", "limit"}, "summary": set()}
    if kind not in fields or set(opts) - fields[kind]:
        fail("INVALID_INPUT", "复盘筛选条件不适用")
    try:
        for field, default, lower, upper in (("before", 2**63-1, 0, 2**63-1), ("limit", 20, 1, 50)):
            value = opts.get(field, str(default))
            if not value.isascii() or not value.isdecimal() or not lower <= int(value) <= upper:
                raise ValueError()
            opts[field] = int(value)
        for field in ("start", "end"):
            if field in opts and date.fromisoformat(opts[field]).isoformat() != opts[field]:
                raise ValueError()
    except ValueError:
        fail("INVALID_INPUT", "复盘页大小须为 1 至 50，游标须为非负整数，日期须为 YYYY-MM-DD")
    if "start" in opts and "end" in opts and opts["start"] > opts["end"]:
        fail("INVALID_INPUT", "预测开始日期不能晚于结束日期")
    term = opts.get("subject", "")
    if len(term) > 64 or not term.isprintable() or opts.get("state", "all") not in ("all", *STATES):
        fail("INVALID_INPUT", "证券代码或预测状态无效")
    opts["symbol"] = canonical_symbol(term)
    opts["subject"] = term.strip().casefold()
    return kind, opts


def _links(store, owner):
    # Match Reader.key: the artifact and first registration must agree when
    # both supply a value. NULL means missing evidence, '' signals a conflict.
    # Both partial indexes skip unrelated tasks, large artifacts and tool logs.
    with store.history_reader() as con:
        con.execute("BEGIN")
        rows = con.execute(f"""
            WITH links AS (
                SELECT t.rowid AS pos,t.id AS tid,{KEY} AS forecast,
                       coalesce((SELECT CASE WHEN {EVENT_KEY}!={KEY} OR {EVENT_RECEIPT}!={RECEIPT}
                                             THEN '' ELSE {EVENT_RECEIPT} END
                                 FROM task_events e INDEXED BY personal_forecast_event
                                 WHERE e.task_id=t.id AND {EVENT} ORDER BY e.seq LIMIT 1),{RECEIPT}) AS receipt
                FROM tasks t INDEXED BY personal_forecast_task CROSS JOIN memory_tasks m
                WHERE {ARTIFACT} AND m.task=t.id AND m.owner=:owner AND {INDEXED_TASK_SQL}
                UNION ALL
                SELECT t.rowid,t.id,{EVENT_KEY},{EVENT_RECEIPT}
                FROM task_events e INDEXED BY personal_forecast_event CROSS JOIN memory_tasks m CROSS JOIN tasks t
                WHERE {EVENT} AND m.task=e.task_id AND m.owner=:owner
                  AND NOT EXISTS (SELECT 1 FROM tasks t INDEXED BY personal_forecast_task
                                  WHERE t.id=e.task_id AND {ARTIFACT})
                  AND t.id=e.task_id AND {INDEXED_TASK_SQL} AND CASE WHEN json_valid(t.body) THEN {PERSONAL} ELSE 0 END
                  AND e.seq=(SELECT e.seq FROM task_events e INDEXED BY personal_forecast_event
                             WHERE e.task_id=t.id AND {EVENT} ORDER BY e.seq LIMIT 1)
            ), ranked AS (
                SELECT pos,tid,forecast,max(pos) OVER same_forecast AS latest,
                       min(receipt) OVER same_forecast AS min_id,
                       max(receipt) OVER same_forecast AS max_id
                FROM links WINDOW same_forecast AS (PARTITION BY forecast)
            )
            SELECT pos,tid,forecast,CASE WHEN min_id IS max_id THEN max_id ELSE '' END
            FROM ranked WHERE pos=latest ORDER BY pos DESC LIMIT :bound
        """, {"owner": owner, "bound": forecast_archive.MAX_RECORDS+1}).fetchall()
        if len(rows) > forecast_archive.MAX_RECORDS:
            fail("FORECAST_LIMIT", "关联预测条数超出工作区归档上限")
        if any(not isinstance(key, str) or not forecast_archive.KEY.fullmatch(key) for _, _, key, _ in rows):
            fail("FORECAST_CORRUPT", "关联任务的预测标识无效")
        check_scope(con, [key for _, _, key, _ in rows], owner, STANDARD)
        if any(receipt is not None and (not isinstance(receipt, str) or not forecast_archive.KEY.fullmatch(receipt)) for _, _, _, receipt in rows):
            fail("FORECAST_CONFLICT", "同一预测关联的快照标识无效或不一致")
    return rows


def _stamp(entry, *, directory=False):
    info = entry.stat(follow_symlinks=False)
    forecast_archive.check_entry(info, directory=directory)
    if not directory and info.st_size > forecast_archive.MAX_FILE:
        fail("FORECAST_LIMIT", "归档文件超过 1 MiB")
    return info.st_size, info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def _receipts(folder):
    _stamp(folder, directory=True)
    files = []
    with os.scandir(folder.path) as entries:
        for entry in entries:
            if not os.path.normcase(entry.name).endswith(".json"):
                continue
            if not forecast_archive.KEY.fullmatch(entry.name[:-5]):
                fail("FORECAST_PATH", "归档中存在未知 JSON 文件名")
            files.append((entry.name, _stamp(entry)))
            if len(files) > forecast_archive.MAX_EVALUATIONS:
                fail("FORECAST_LIMIT", "评估修订数量超出读取上限")
    return tuple(sorted(files))


def _signatures(reader, keys):
    """Use directory metadata only for allowed keys; recheck every receipt,
    including in-place edits that leave the parent directory unchanged.
    """
    result = {}
    if not keys:
        return result
    try:
        with os.scandir(reader.archive._directory("records")) as records:
            for entry in records:
                key = entry.name[:-5]
                if entry.name.endswith(".json") and key in keys:
                    result[key] = (_stamp(entry), ())
    except FileNotFoundError:
        fail("FORECAST_NOT_FOUND", "预测归档目录不存在")
    if len(result) != len(keys):
        fail("FORECAST_NOT_FOUND", "关联预测记录不存在")
    try:
        folders = os.scandir(reader.archive._directory("evaluations"))
    except FileNotFoundError:
        return result
    with folders:
        for folder in folders:
            if folder.name in keys:
                result[folder.name] = (result[folder.name][0], _receipts(folder))
    return result


@dataclass(frozen=True)
class _Projection:
    item: dict
    visible_at: datetime
    expires_at: datetime | None

    def valid_at(self, now):
        return self.visible_at <= now and (self.expires_at is None or now < self.expires_at)


def _entry(reader, key):
    view = reader.view(key)
    r = view["record"]
    p, d = r["prediction"], r["definition"]
    last = view["evaluations"][-1] if view["evaluations"] else None
    day = instant(p["generated_at"]).astimezone(ZONE).date().isoformat()
    item = {"forecast_id": key, "forecast_record_id": r["integrity_id"], "subject": p["subject"], "generated_at": p["generated_at"], "generated_day": day,
            "registered_at": r["registered_at"], "horizon": p["horizon"], "value": p.get("value"), "direction": p.get("direction"),
            "model_version": p["model_version"], "timezone": d["timezone"],
            "synthetic": p["synthetic"], "metric": d["metric"], "unit": d["unit"], "flat_tolerance": d["flat_tolerance"],
            "target_at": d["target_at"], "evaluation_count": len(view["evaluations"]),
            "latest_metrics": last["metrics"] if last else None, "evaluated_at": last["evaluated_at"] if last else None}
    return _Projection(item, instant(item["evaluated_at"] or r["registered_at"]), reader.archive.next_evaluation_at)


def _hydrate(reader, missing):
    """Use one independent archive reader per worker with a single cutoff."""
    keys = list(missing)
    if len(keys) < WORKERS:
        return {key: _entry(reader, key) for key in keys}

    def read_chunk(chunk):
        local = Reader(reader.store)
        local.now = reader.now
        entries = {key: _entry(local, key) for key in chunk}
        return entries, local.bytes

    result = {}
    jobs = [POOL.submit(read_chunk, keys[i::WORKERS]) for i in range(WORKERS)]
    wait(jobs)  # Even on failure, no worker may outlive the request's workspace.
    for job in jobs:
        entries, size = job.result()
        reader.consume(size)
        result.update(entries)
    return result


def _items(reader, rows, home):
    # Validate ownership on every request, including hits. Cache only the small
    # immutable projection, never the task body, source text or permissions.
    store = reader.store
    with store.forecast_lock:
        cache = {key: store.forecast_cache.get(key) for _, _, key, _ in rows}
    pending = [key for key, value in cache.items() if value is None]
    if home and len(pending) > HOME_READS:
        return [], {"needs_sync": True}
    # While a complete response is impossible, inspect only the next batch.
    # "synced" is provisional coverage, never a score or a verified count.
    # The final request always rechecks every link, record and receipt.
    staging = len(pending) > COLD_RECORDS
    keys = dict.fromkeys(pending[:COLD_RECORDS]) if staging else cache
    signatures = _signatures(reader, keys)
    loaded, missing = {}, {}
    for key, previous in keys.items():
        signature = signatures[key]
        if previous and previous[0] == signature and previous[1].valid_at(reader.now):
            loaded[key] = previous[1]
        else:
            missing[key] = signature
            if home and len(missing) > HOME_READS:
                return [], {"needs_sync": True}

    # Budget the whole request before starting any parallel reads. If multiple
    # requests are needed, expose progress only, never partial totals or scores.
    budget = min(forecast_views.MAX_READ, forecast_archive.MAX_READ) - reader.bytes
    batch = {}
    for key, (record, receipts) in missing.items():
        if len(batch) >= COLD_RECORDS:
            break
        required = record[0] + sum(info[0] for _, info in receipts)
        if required > budget:
            if not batch:
                fail("FORECAST_LIMIT", "单条预测及回执超过复盘读取预算")
            break
        batch[key] = missing[key]
        budget -= required
    refreshed = _hydrate(reader, batch)
    partial = staging or len(batch) != len(missing)
    # A receipt for a cache hit may also change during other file reads.
    recheck = batch if partial else signatures
    if batch and recheck != _signatures(reader, recheck):
        fail("FORECAST_BUSY", "读取期间归档有更新，请刷新复盘")
    loaded.update(refreshed)
    for _, _, key, receipt in rows:
        if key in loaded and receipt is not None and loaded[key].item["forecast_record_id"] != receipt:
            fail("FORECAST_CONFLICT", "预测快照与任务中的归档标识不一致")
    with store.forecast_lock:
        for key, projection in refreshed.items():
            if key not in store.forecast_cache and len(store.forecast_cache) >= forecast_archive.MAX_RECORDS:
                store.forecast_cache.pop(next(iter(store.forecast_cache)))
            store.forecast_cache[key] = (missing[key], projection)
    if partial:
        covered = len(rows) - len(pending) + len(batch) if staging else len(loaded)
        return [], {"needs_sync": True, "synced": covered, "total_records": len(rows)}
    result = []
    for position, tid, key, _ in rows:
        item = loaded[key].item
        state = "evaluated" if item["evaluation_count"] else "due" if reader.now >= instant(item["target_at"]) else "pending"
        result.append((position, {**item, "task_id": tid, "state": state}))
    return result, None


def _errors(values):
    if not values:
        return None, None
    # Normalize before summing and squaring so finite, very large errors
    # still have finite means and RMS errors.
    scale = max(values) or 1
    scaled = [v/scale for v in values]
    return math.fsum(scaled)/len(values)*scale, math.sqrt(math.fsum(x*x for x in scaled)/len(values))*scale


def _stats(items):
    metrics = [item["latest_metrics"] for item in items]
    directions = [m["direction_correct"] for m in metrics if m["direction_correct"] is not None]
    paired = [m for m in metrics if "absolute_error" in m]
    mae, rmse = _errors([m["absolute_error"] for m in paired])
    baseline_mae, baseline_rmse = _errors([abs(m["change_from_reference"]) for m in paired])
    return {"count": len(items), "numeric_count": len(paired), "direction_count": len(directions), "correct_count": sum(directions),
            "mae": mae, "rmse": rmse, "baseline_mae": baseline_mae, "baseline_rmse": baseline_rmse}


def _group(items):
    months = defaultdict(list)
    days = [item["generated_day"] for item in items]
    for day, item in zip(days, items, strict=True):
        months[day[:7]].append(item)
    first = items[0]
    return {"subject": canonical_symbol(first["subject"]) or first["subject"],
            "horizon": first["horizon"], **{key: first[key] for key in GROUP_FIELDS},
            "start": min(days), "end": max(days), **_stats(items),
            "trend": [{"month": month, **_stats(months[month])} for month in sorted(months)[-12:]]}


def _page(items, kind, opts):
    matches = []
    groups = {}
    symbol, term = opts["symbol"], opts["subject"]
    for pos, item in items:
        subject = canonical_symbol(item["subject"]) or item["subject"]
        if symbol:
            if subject != symbol:
                continue
        elif term and term not in subject.casefold() and term not in item["subject"].casefold():
            continue
        day = item["generated_day"]
        if ("start" in opts and day < opts["start"] or "end" in opts and day > opts["end"]
                or opts.get("state", "all") not in ("all", item["state"])):
            continue
        if kind == "stats":
            if not item["latest_metrics"]:
                continue
            h = item["horizon"]
            key = (subject, h["value"], h["unit"], *(item[field] for field in GROUP_FIELDS))
            if key not in groups:
                groups[key] = []
                matches.append((pos, groups[key]))
            groups[key].append(item)
        else:
            matches.append((pos, item))
    remaining = [row for row in matches if row[0] < opts["before"]]
    page = remaining[:opts["limit"]]
    return {"total": len(matches), "next_before": page[-1][0] if len(remaining) > len(page) else None,
            **({"groups": [_group(group) for _, group in page]} if kind == "stats" else {"items": [item for _, item in page]})}


def review(store, owner, query):
    kind, opts = _options(query)
    rows = _links(store, owner)
    reader = Reader(store)
    reader.consume(sum(8 + len(tid.encode()) + len(key) + len(receipt or "") for _, tid, key, receipt in rows))
    try:
        items, progress = _items(reader, rows, kind == "summary")
    except OSError:
        fail("FORECAST_BUSY", "无法读取预测归档，请检查文件后刷新")
    result = {"as_of": reader.now.isoformat()}
    if progress:
        result.update(progress)
    elif kind == "summary":
        counts = dict.fromkeys(STATES, 0)
        evaluated = []
        for _, item in items:
            counts[item["state"]] += 1
            if item["evaluated_at"]:
                evaluated.append(item)
        result.update(counts=counts, recent=sorted(evaluated, key=lambda row: instant(row["evaluated_at"]), reverse=True)[:3])
    else:
        result.update(_page(items, kind, opts))
    return bounded(result)
