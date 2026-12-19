"""Append-only, point-in-time updates to the local principal's daily bars."""
from __future__ import annotations

import csv
import io
import json
import re
import tempfile
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from . import dataset_auth
from .core import Config, atomic_write, connect, digest, now, timestamp, write_json
from .data import FIELDS, csv_rows, load_snapshot, validate_rows
from .market_symbols import security_key

DEFAULT_MAX_STALENESS_DAYS = 5
SNAPSHOT_ID = re.compile("[0-9a-f]{64}")


class UpdateError(ValueError):
    """Safe explanation for the CLI, without file paths or submitted cell values."""

    def __init__(self, message, *, diagnostic=None):
        super().__init__(diagnostic or message)
        self.message = message


def schema(con) -> None:
    con.executescript("""
      CREATE TABLE IF NOT EXISTS data_updates (
        update_id TEXT PRIMARY KEY, owner TEXT NOT NULL, base_snapshot TEXT,
        result_snapshot TEXT NOT NULL, files TEXT NOT NULL, latest_session TEXT NOT NULL,
        cutoff TEXT NOT NULL, stale_days INTEGER NOT NULL, verdict TEXT NOT NULL,
        created_at TEXT NOT NULL);
    """)


def _read_bars(path: Path) -> tuple[list[dict], str]:
    # Parse and hash the same bytes even if a collector replaces the CSV.
    contents = path.read_bytes()
    try:
        rows = validate_rows(csv_rows(contents))
    except (TypeError, ValueError):
        raise UpdateError("日线格式无效，请检查表头、价格、成交量及可用时间") from None
    if any(not row["source"].strip() or not row["security_id"].strip() for row in rows):
        raise UpdateError("日线必须注明证券代码和来源")
    return rows, digest(contents)


def latest_snapshot(cfg: Config) -> str | None:
    root = cfg.workspace / "snapshots"
    if not root.is_dir() or not (cfg.workspace / "state.sqlite3").is_file():
        return None
    with connect(cfg) as con:
        dataset_auth.schema(con)
        permitted = con.execute("""SELECT snapshot_id FROM dataset_authorizations
                                   WHERE owner=? AND personal_training=1""", (cfg.principal,)).fetchall()
    candidates = []
    for (snapshot,) in permitted:
        if not isinstance(snapshot, str) or not SNAPSHOT_ID.fullmatch(snapshot):
            continue
        manifest = root / snapshot / "manifest.json"
        try:
            record = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(record, dict) and isinstance(record.get("created_at"), str):
                candidates.append((timestamp(record["created_at"]), snapshot))
        except (OSError, ValueError):
            continue
    return max(candidates)[1] if candidates else None


def _snapshot_id(rows, synthetic, provenance):
    identity = {"synthetic": synthetic, "rows": rows}
    if provenance is not None:
        identity["provenance"] = provenance
    return digest(json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _verified_snapshot(cfg, snapshot):
    try:
        manifest, rows = load_snapshot(cfg, snapshot)
    except (KeyError, TypeError, OSError, ValueError):
        raise UpdateError("快照缺失或校验失败，请核对清单和行情文件") from None
    if (manifest.get("snapshot_id") != snapshot or type(manifest.get("synthetic")) is not bool
            or _snapshot_id(rows, manifest["synthetic"], manifest.get("provenance")) != snapshot):
        raise UpdateError("快照标识与其数据或来源不一致，请核对原始清单")
    if not manifest["synthetic"] and any(row["source"].strip().casefold() == "synthetic" for row in rows):
        raise UpdateError("快照中存在与清单标记不符的合成行情，请重新核对来源并单独导入")
    return manifest, rows


def _owned_snapshot(cfg, snapshot):
    if not isinstance(snapshot, str) or not SNAPSHOT_ID.fullmatch(snapshot):
        raise UpdateError("基础快照标识无效")
    try:
        dataset_auth.require(cfg, snapshot, "personal_training")
    except ValueError:
        raise UpdateError("基础快照不存在或当前身份未获个人训练授权",
                          diagnostic="base snapshot is missing or not authorized for personal training") from None
    return _verified_snapshot(cfg, snapshot)


def _cutoff(cfg, cutoff, max_staleness_days):
    if type(max_staleness_days) is not int or not 0 <= max_staleness_days <= 60:
        raise UpdateError("请将 --max-staleness-days 设为 0 至 60 的整数")
    try:
        return timestamp(cutoff).astimezone(ZoneInfo(cfg.timezone))
    except (ValueError, TypeError, OverflowError):
        raise UpdateError("请填写带时区的有效截止时间") from None


def _available(row, point):
    return row["date"] <= point.date().isoformat() and timestamp(row["available_at"]) <= point


def _bar_key(row: dict) -> tuple[str, str]:
    return row["date"], security_key(row["security_id"])


def _same_bar(left: dict, right: dict) -> bool:
    return all(abs(float(left[field]) - float(right[field])) < 1e-9
               for field in ("open", "high", "low", "close", "volume"))


def freshness(cfg: Config, snapshot: str, cutoff: str, max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS) -> dict:
    """Measure only the bars available at the requested historical instant."""
    point = _cutoff(cfg, cutoff, max_staleness_days)
    _, rows = _owned_snapshot(cfg, snapshot)
    dates = [row["date"] for row in rows if _available(row, point)]
    latest = max(dates, default=None)
    stale_days = (point.date() - date.fromisoformat(latest)).days if latest else None
    status = "unavailable" if stale_days is None else "fresh" if stale_days <= max_staleness_days else "stale"
    return {"snapshot_id": snapshot, "latest_session": latest, "data_start": min(dates, default=None),
            "cutoff_date": point.date().isoformat(), "stale_days": stale_days,
            "max_staleness_days": max_staleness_days, "status": status}


def _stage_snapshot(folder: Path, rows: list[dict], *, synthetic: bool, provenance: dict) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    raw_bytes = stream.getvalue().encode("utf-8")
    atomic_write(folder / "source.csv", raw_bytes)
    buffer = pa.BufferOutputStream()
    pq.write_table(pa.Table.from_pylist(rows), buffer)
    parquet = buffer.getvalue().to_pybytes()
    atomic_write(folder / "bars.parquet", parquet)
    write_json(folder / "manifest.json", {
        "snapshot_id": folder.name, "created_at": now(), "synthetic": synthetic,
        "row_count": len(rows), "security_count": len({row["security_id"] for row in rows}),
        "start": rows[0]["date"], "end": rows[-1]["date"],
        "raw_sha256": digest(raw_bytes), "parquet_sha256": digest(parquet),
        "sources": sorted({row["source"] for row in rows}), "provenance": provenance,
        "limitations": ["Incremental merge is append-only; corrections need a new snapshot",
                        "Availability stamps come from the owner's collector, not an exchange feed",
                        "No survivorship or universe certification"],
    })


def _publish_update(cfg, rows, synthetic, provenance):
    update = provenance["update"]
    base, files = update["base_snapshot"], update["files"]
    snapshot = _snapshot_id(rows, synthetic, provenance)
    update_id = digest(json.dumps({"base": base, "result": snapshot,
                                   "files": [f["sha256"] for f in files]}, sort_keys=True).encode())
    root = cfg.workspace / "snapshots"
    root.mkdir(parents=True, exist_ok=True)
    destination = root / snapshot
    # Prepare on the same volume, outside the SQLite writer lock. No temporary
    # directory has a usable snapshot ID or authorization of its own.
    with tempfile.TemporaryDirectory(dir=root, prefix=".pending-") as staging:
        pending = Path(staging) / snapshot
        if not destination.exists():
            _stage_snapshot(pending, rows, synthetic=synthetic, provenance=provenance)
        with connect(cfg) as con:
            schema(con)
            dataset_auth.schema(con)
            # This private connection holds only schema initialization. Adding
            # replay_enabled can open an implicit transaction on first use.
            # Finish it before taking the publication lock for grant and receipt.
            if con.in_transaction:
                con.commit()
            con.execute("BEGIN IMMEDIATE")
            if base is not None and not con.execute("""SELECT 1 FROM dataset_authorizations
                    WHERE snapshot_id=? AND owner=? AND personal_training=1""", (base, cfg.principal)).fetchone():
                raise UpdateError("基础快照授权已变更，请重新核对")
            reused = destination.exists()
            if reused:
                _verified_snapshot(cfg, snapshot)
            stamp = now()
            # Collector imports start personal-only, including synthetic files.
            # A retry must never restore revoked permissions or replace history.
            con.execute("""INSERT INTO dataset_authorizations
                (snapshot_id,owner,personal_training,platform_training,replay_enabled,note,recorded_at)
                VALUES (?,?,1,0,0,?,?) ON CONFLICT(snapshot_id,owner) DO NOTHING""",
                        (snapshot, cfg.principal, "个人行情增量导入", stamp))
            con.execute("""INSERT INTO data_updates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                           ON CONFLICT(update_id) DO NOTHING""",
                        (update_id, cfg.principal, base, snapshot, json.dumps(files, ensure_ascii=False),
                         update["latest_session"], update["cutoff"], update["stale_days"], update["verdict"], stamp))
            if not reused:
                pending.rename(destination)
    return snapshot, update_id, reused


def update_bars(cfg: Config, paths: list[Path], *, base: str | None = None, cutoff: str,
                max_staleness_days: int = DEFAULT_MAX_STALENESS_DAYS, allow_stale: bool = False,
                synthetic: bool = False, market: str = "unknown") -> dict:
    point = _cutoff(cfg, cutoff, max_staleness_days)
    if not paths or type(synthetic) is not bool or type(allow_stale) is not bool:
        raise UpdateError("请提供增量文件及有效的合成和时效标记")
    base_snapshot = latest_snapshot(cfg) if base is None else base
    base_rows: list[dict] = []
    if base_snapshot is not None:
        base_manifest, base_rows = _owned_snapshot(cfg, base_snapshot)
    incoming: dict[tuple[str, str], dict] = {}
    files = []
    for path in paths:
        rows, checksum = _read_bars(path)
        if incoming:
            collisions = {_bar_key(row) for row in rows} & set(incoming)
            if collisions:
                raise UpdateError("多个增量文件包含同一证券同一交易日的日线，请去重后再试",
                                  diagnostic=f"the same update repeats a bar in more than one file: {sorted(collisions)[:3]}")
        for row in rows:
            incoming[_bar_key(row)] = row
        files.append({"name": path.name, "sha256": checksum, "rows": len(rows),
                      "start": rows[0]["date"], "end": rows[-1]["date"]})
    # Older demo files carry the synthetic marker in their source column.
    kinds = {synthetic or row["source"].strip().casefold() == "synthetic" for row in incoming.values()}
    if len(kinds) != 1 or (base_snapshot is not None and base_manifest["synthetic"] not in kinds):
        raise UpdateError("合成与普通行情不能混合追加，请核对 --synthetic 标记或分别导入")
    synthetic, = kinds
    if any(not _available(row, point) for batch in (base_rows, incoming.values()) for row in batch):
        raise UpdateError("基础快照或增量含截止时点之后的交易日或尚不可用的日线，请核对可用时间")
    base_lookup = {_bar_key(row): row for row in base_rows}
    if len(base_lookup) != len(base_rows):
        raise UpdateError("基础快照中同一证券同一交易日存在多个代码写法，请先核对原始行情")
    conflicts = [key for key, row in incoming.items()
                 if key in base_lookup and not _same_bar(base_lookup[key], row)]
    if conflicts:
        raise UpdateError("增量与基础快照的日线冲突，修订数据请另行导入",
                          diagnostic=f"incoming bars conflict with the base snapshot: {sorted(conflicts)[:3]}")
    added = [row for key, row in incoming.items() if key not in base_lookup]
    if not added:
        dataset_auth.require(cfg, base_snapshot, "personal_training")
        return {"status": "no_change", "base_snapshot": base_snapshot, "snapshot_id": base_snapshot,
                "added_rows": 0, "files": files, "synthetic": synthetic,
                "message": "every incoming bar was already present with identical values"}
    # Keep the exact submitted IDs and original raw ordering in snapshot hashes.
    merged = sorted(base_rows + added, key=lambda row: (row["date"], row["security_id"]))
    latest = merged[-1]["date"]
    stale_days = (point.date() - date.fromisoformat(latest)).days
    if stale_days > max_staleness_days and not allow_stale:
        raise UpdateError(f"日线滞后 {stale_days} 天，请更新文件或用 --allow-stale 明确接受过期数据",
                          diagnostic=f"collected data stops at {latest}, which is {stale_days} days before the cutoff")
    verdict = "fresh" if stale_days <= max_staleness_days else "stale_accepted"
    provenance = {"update": {"base_snapshot": base_snapshot, "files": files, "market": market,
                             "cutoff": cutoff, "latest_session": latest, "stale_days": stale_days,
                             "verdict": verdict, "collector": cfg.principal},
                  "market": market, "price_basis": "unknown", "volume_unit": "shares"}
    snapshot, update_id, reused = _publish_update(cfg, merged, synthetic, provenance)
    return {"status": "created", "update_id": update_id, "base_snapshot": base_snapshot,
            "snapshot_id": snapshot, "reused": reused, "synthetic": synthetic,
            "added_rows": len(added), "total_rows": len(merged), "latest_session": latest,
            "stale_days": stale_days, "verdict": verdict, "files": files,
            "authorization": dataset_auth.record(cfg, snapshot),
            "note": "the new snapshot is personal-training-only until its owner grants platform use"}


def update_history(cfg: Config) -> list[dict]:
    with connect(cfg) as con:
        schema(con)
        rows = con.execute("""SELECT update_id, base_snapshot, result_snapshot, latest_session, cutoff,
            stale_days, verdict, created_at FROM data_updates WHERE owner=? ORDER BY created_at DESC""",
                           (cfg.principal,)).fetchall()
    return [dict(row) for row in rows]
