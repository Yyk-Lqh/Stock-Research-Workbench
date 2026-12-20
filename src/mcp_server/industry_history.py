"""Read one declared local classification history. No external lookups or inferred members."""
import csv
import hashlib
import io
import json
import os
import stat
from datetime import timezone

from stock_predict_mailer.control.market_quality import is_a_share
from stock_predict_mailer.control.personal_watchlist import canonical_symbol

from . import datamart_core as core
from . import quality

FIELDS = ("symbol", "classification", "industry", "action", "effective_at", "available_at", "source", "synthetic")
MAX_BYTES = 4 * 1024 * 1024
MAX_EVENTS = 20_000


def _read(dataset):
    path = core.data_dir(dataset) / "industry_membership.csv"
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise quality.DataQualityError("INVALID_DATA", "行业成分文件须为普通文件")
    if info.st_size > MAX_BYTES:
        raise quality.DataQualityError("DATA_LIMIT", "行业成分文件不能超过 4 MiB")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if not os.path.samestat(info, before):
            raise quality.DataQualityError("VIEW_CHANGED", "行业成分文件已更换，请重新查询")
        data = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
    if len(data) > MAX_BYTES:
        raise quality.DataQualityError("DATA_LIMIT", "行业成分文件不能超过 4 MiB")
    if before.st_mtime_ns != after.st_mtime_ns or len(data) != before.st_size:
        raise quality.DataQualityError("VIEW_CHANGED", "行业成分文件正在更新，请重新查询")
    return data.decode("utf-8-sig")


def _text(value, length):
    if not isinstance(value, str) or not value.strip() or len(value) > length or not value.isprintable():
        raise ValueError()
    return value.strip()


def _symbol(value):
    if not is_a_share(value):
        raise ValueError()
    return canonical_symbol(value)


def _time(value):
    return quality.timestamp(value).astimezone(timezone.utc)


def _history(dataset, classification, synthetic, cutoff):
    reader = csv.DictReader(io.StringIO(_read(dataset), newline=""), strict=True)
    if not reader.fieldnames or sorted(reader.fieldnames) != sorted(FIELDS):
        raise quality.DataQualityError("INVALID_DATA", "行业成分表头缺失、重复或包含不支持的字段")
    versions = {}
    for count, row in enumerate(reader, 1):
        if count > MAX_EVENTS:
            raise quality.DataQualityError("DATA_LIMIT", "行业成分变动记录不能超过 20000 条")
        if None in row or None in row.values() or row["synthetic"] not in ("true", "false"):
            raise ValueError()
        if _text(row["classification"], 80) != classification or (row["synthetic"] == "true") != synthetic:
            continue
        available = _time(row["available_at"])
        if available > cutoff:
            continue
        effective = _time(row["effective_at"])
        if effective > cutoff:
            continue
        symbol, source = _symbol(row["symbol"]), _text(row["source"], 160)
        if row["action"] == "assign":
            industry = _text(row["industry"], 80)
        elif row["action"] == "remove" and not row["industry"].strip():
            industry = None
        else:
            raise ValueError()
        stamp = (symbol, effective, available)
        value = (industry, source)
        if stamp in versions and versions[stamp] != value:
            raise quality.DataQualityError("DATA_CONFLICT", "同一证券的行业记录在同一生效、可用时点存在冲突")
        versions[stamp] = value
    # Prefer the most recent effective event and its last known correction.
    # A delayed correction of an earlier interval cannot revive a removed stock.
    current = {}
    for symbol, effective, available in sorted(versions):
        industry, source = versions[symbol, effective, available]
        current[symbol] = {"symbol": symbol, "industry": industry, "effective_at": effective.isoformat(),
                           "available_at": available.isoformat(), "source": source}
    return current


def members(target: str, classification: str, as_of: str, synthetic: bool, dataset: str = "big",
            limit: int = 50, offset: int = 0, view_id: str | None = None) -> str:
    """Resolve peers at a supplied instant without joining the current security master."""
    try:
        target, classification = _symbol(target), _text(classification, 80)
        cutoff = _time(as_of)
        if (cutoff > quality.utc_now() or type(synthetic) is not bool
                or not isinstance(dataset, str) or dataset not in core.DATASETS):
            raise ValueError()
        core._int(limit, "limit", 1, 100)
        core._int(offset, "offset", 0, MAX_EVENTS)
        if offset and not view_id:
            raise ValueError()
    except (TypeError, ValueError, OverflowError):
        return core._fail("INVALID_ARGUMENT", "请指定沪深 A 股、分类版本、带时区的非未来截止时间、数据标记及单一来源。翻页须带视图标识")

    try:
        current = _history(core.DATASETS[dataset], classification, synthetic, cutoff)
    except FileNotFoundError:
        return core._fail("ARTIFACT_MISSING", "指定数据面缺少行业成分记录")
    except quality.DataQualityError as exc:
        return core._fail(exc.code, str(exc))
    except (ValueError, OverflowError, csv.Error, OSError):
        return core._fail("INVALID_DATA", "行业成分表不可读，请检查 UTF-8、沪深代码、变动、来源和带时区的时间")
    row = current.get(target)
    active = bool(row and row["industry"] is not None)
    peers = [item for symbol, item in current.items()
             if active and symbol != target and item["industry"] == row["industry"]]
    result = {"ok": True, "dataset": dataset, "as_of": cutoff.isoformat(), "classification": classification,
              "synthetic": synthetic, "state": "matched" if active else "no_membership", "subject": target,
              "target": row if active else None, "last_removal": row if not active else None,
              "historical_pool_verified": False, "point_in_time_verified": False, "total": len(peers)}
    fingerprint = hashlib.sha256(json.dumps([result, peers], sort_keys=True).encode()).hexdigest()
    if view_id is not None and view_id != fingerprint:
        return core._fail("VIEW_CHANGED", "查询条件或成分已经变化，请从第一页重新读取")
    page = peers[offset:offset+limit]
    return json.dumps({**result, "view_id": fingerprint, "peers": page, "returned": len(page),
                       "next_offset": offset+limit if offset+limit < len(peers) else None}, ensure_ascii=False)
