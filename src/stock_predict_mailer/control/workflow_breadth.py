"""Reconcile a declared universe with two supplied closing snapshots."""
import re
from collections import Counter
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from ..agent_service.contracts import ServiceError
from ..bars_audit import CLOSE
from .market_feed import SHANGHAI
from .workflow_samples import MAX_ROWS, MISSING, SYMBOL, sample_rows, sample_time

KIND = "market_breadth"
INPUTS = ("universe", "previous", "session", "basis", "quotes")
PORTS = {"status": "text", "valid_count": "number", "missing_count": "number", "excluded_count": "number"}
HEADER = "代码,对照日,对照收盘,复盘日,当日收盘,复权,来源"
TIMED_HEADERS = (HEADER + ",对照快照时间,复盘快照时间",
                 "symbol,previous,before,session,close,basis,source,previous_snapshot_at,session_snapshot_at")
BASES = ("不复权", "前复权", "后复权")
PRICE = re.compile(r"[0-9]{1,9}(?:[.][0-9]{1,6})?")


def _check(row, previous, session, basis, now):
    if row["previous"] != previous or row["session"] != session:
        return "收盘日期不一致"
    if row["basis"] != basis:
        return "复权口径不同或未知"
    if row["source"].upper() in MISSING:
        return "缺少来源"
    if "previous_snapshot_at" in row:
        for name, expected, label in (("previous_snapshot_at", previous, "对照"), ("session_snapshot_at", session, "复盘")):
            observed = sample_time(row[name])
            if observed is None:
                return label + "快照时间缺失、精度无效或未含有效时区"
            if observed > now:
                return label + "快照时间在未来"
            if observed.date().isoformat() != expected:
                return label + "快照日期与收盘日期不一致"
            if observed.time() < CLOSE:
                return label + "快照时间早于收盘"
    prices = row["before"], row["close"]
    if any(value.upper() in MISSING for value in prices):
        return "缺少收盘价"
    if not all(PRICE.fullmatch(value) and Decimal(value) > 0 for value in prices):
        return "收盘价无效"
    return ""


def review(universe, previous, session, basis, quotes, *, key):
    def invalid(reason):
        raise ServiceError("WORKFLOW_VALUE", f"{key} · {reason}")

    if not all(isinstance(value, str) for value in (universe, previous, session, basis, quotes)):
        invalid("复盘参数均须为文本")
    symbols = re.split(r"[,，\s]+", universe.strip().upper())
    if not 1 <= len(symbols) <= MAX_ROWS or not all(SYMBOL.fullmatch(code) for code in symbols):
        invalid(f"清单须包含 1 至 {MAX_ROWS} 个证券代码，如 600001.SH")
    if len(set(symbols)) != len(symbols):
        invalid("证券清单有重复代码，请先去重")
    try:
        start, end = date.fromisoformat(previous), date.fromisoformat(session)
    except ValueError:
        invalid("请填写有效日期，例如 2025-11-26")
    if start.isoformat() != previous or end.isoformat() != session or start >= end:
        invalid("日期格式为 YYYY-MM-DD，对照日必须早于复盘日")
    if start.weekday() >= 5 or end.weekday() >= 5:
        invalid("请核对交易日期，不能使用周末")
    now = datetime.now(SHANGHAI)
    if end > now.date() or (end == now.date() and now.time() < CLOSE):
        invalid("复盘日尚未收盘，请使用已收盘日期")
    if basis not in BASES:
        invalid("请选择不复权、前复权或后复权")

    grouped = {code: [] for code in symbols}
    outside = []
    sheet = sample_rows(quotes, HEADER, (16, 12, 16, 12, 16, 10, 64), invalid, timed_headers=TIMED_HEADERS)
    timed = False
    for line, values in sheet:
        code, day1, before, day2, close, adjustment, source, *times = values
        code = code.upper()
        row = {"symbol": code, "line": line, "previous": day1, "before": before, "session": day2,
               "close": close, "basis": adjustment, "source": source}
        if times:
            timed = True
            row["previous_snapshot_at"], row["session_snapshot_at"] = times
        if code not in grouped:
            row["reason"] = "不在清单" if SYMBOL.fullmatch(code) else "代码无效"
            outside.append(row)
        else:
            grouped[code].append(row)

    counts = Counter()
    valid, excluded, missing = [], [], []
    for symbol, rows in grouped.items():
        if not rows:
            missing.append(symbol)
            continue
        if len(rows) > 1:
            excluded.append({"symbol": symbol, "reason": "报价重复", "rows": rows})
            continue
        row = rows[0]
        issue = _check(row, previous, session, basis, now)
        if issue:
            excluded.append({"symbol": symbol, "reason": issue, "rows": rows})
            continue
        before, close = Decimal(row["before"]), Decimal(row["close"])
        direction = "up" if close > before else "down" if close < before else "flat"
        counts[direction] += 1
        change = ((close - before) * 100 / before).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        valid.append({**row, "direction": direction, "change_pct": float(change)})
    status = "unavailable" if not valid else "partial" if excluded or missing else "complete"
    timing = "未提供快照时间，仅按所填日期统计"
    if timed:
        timing = "有效样本已按上海时区核对快照日期和收盘时间" if valid else "没有可核验的有效报价"
    return {"schema": "market_breadth.v1", "status": status, "previous": previous, "session": session,
            "scope": "declared_universe", "timing_status": "verified" if timed and valid else "unverified",
            "timing_note": timing + "，仅限给定清单，未核验交易日历",
            "basis": basis, "universe": symbols, "expected": len(symbols), "valid_count": len(valid),
            "valid": valid, "excluded": excluded, "missing": missing, "outside": outside,
            "excluded_count": len(excluded), "missing_count": len(missing), "outside_count": len(outside),
            "counts": {name: counts[name] for name in ("up", "flat", "down")} if valid else None}
