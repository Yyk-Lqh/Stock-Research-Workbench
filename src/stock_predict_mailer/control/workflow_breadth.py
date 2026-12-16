"""Reconcile a declared universe with two supplied closing snapshots."""
import re
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from ..agent_service.contracts import ServiceError
from .market_feed import SHANGHAI
from .workflow_samples import MAX_ROWS, MISSING, SYMBOL, sample_rows

KIND = "market_breadth"
INPUTS = ("universe", "previous", "session", "basis", "quotes")
PORTS = {"status": "text", "valid_count": "number", "missing_count": "number", "excluded_count": "number"}
HEADER = "代码,对照日,对照收盘,复盘日,当日收盘,复权,来源"
BASES = ("不复权", "前复权", "后复权")
PRICE = re.compile(r"[0-9]{1,9}(?:[.][0-9]{1,6})?")


def _check(row, previous, session, basis):
    if row["previous"] != previous or row["session"] != session:
        return "收盘日期不一致"
    if row["basis"] != basis:
        return "复权口径不同或未知"
    if row["source"].upper() in MISSING:
        return "缺少来源"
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
    if end > now.date() - timedelta(days=int(now.hour < 15)):
        invalid("复盘日尚未收盘，请使用已收盘日期")
    if basis not in BASES:
        invalid("请选择不复权、前复权或后复权")

    grouped = {code: [] for code in symbols}
    outside = []
    for line, values in sample_rows(quotes, HEADER, (16, 12, 16, 12, 16, 10, 64), invalid):
        code, day1, before, day2, close, adjustment, source = values
        code = code.upper()
        row = {"symbol": code, "line": line, "previous": day1, "before": before, "session": day2,
               "close": close, "basis": adjustment, "source": source}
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
        issue = _check(row, previous, session, basis)
        if issue:
            excluded.append({"symbol": symbol, "reason": issue, "rows": rows})
            continue
        before, close = Decimal(row["before"]), Decimal(row["close"])
        direction = "up" if close > before else "down" if close < before else "flat"
        counts[direction] += 1
        change = ((close - before) * 100 / before).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        valid.append({**row, "direction": direction, "change_pct": float(change)})
    status = "unavailable" if not valid else "partial" if excluded or missing else "complete"
    return {"schema": "market_breadth.v1", "status": status, "previous": previous, "session": session,
            "basis": basis, "universe": symbols, "expected": len(symbols), "valid_count": len(valid),
            "valid": valid, "excluded": excluded, "missing": missing, "outside": outside,
            "excluded_count": len(excluded), "missing_count": len(missing), "outside_count": len(outside),
            "counts": {name: counts[name] for name in ("up", "flat", "down")} if valid else None}
