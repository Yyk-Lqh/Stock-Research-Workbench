"""Facts about a collected bars file: what is missing, duplicated or unexplained.

The audit never asserts *why* a bar is absent. A gap can be a suspension, a
holiday the certified calendar does not know, or a failed collection; guessing
here would corrupt training data. It lists the fact and leaves the cause to a
human, and it separates hard errors (a bar known before its session closed, a
duplicate, a date off the calendar) from things worth a look.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, datetime, time
from itertools import islice
from pathlib import Path
from zoneinfo import ZoneInfo

from .calendar import action_map, certified_sessions
from .core import Config, digest, timestamp
from .data import csv_rows, validate_rows
from .market_symbols import equity_candidate, security_key

CLOSE = time(15, 0)
DEFAULT_THRESHOLD = 0.11
DEFAULT_LIMIT = 20


def _parse(raw, bad, index):
    try:
        # Keep duplicate detection at the report level, while sharing every
        # individual row constraint with the snapshot importer.
        row, = validate_rows([raw])
    except (KeyError, TypeError, ValueError):
        bad.append(index)
        return None
    return {"date": date.fromisoformat(row["date"]), "security_id": security_key(row["security_id"]),
            "close": row["close"], "volume": row["volume"], "source": row["source"].strip(),
            "available_at": timestamp(row["available_at"])}


def _gaps(by_symbol, calendar, positions, limit):
    """Count all absent dates inside each observed span, retaining a bounded sample."""
    missing, total = {}, 0
    for symbol, items in sorted(by_symbol.items()):
        first = bisect_left(calendar, items[0]["date"])
        end = bisect_right(calendar, items[-1]["date"])
        observed = {r["date"] for r in items if r["date"] in positions}
        count = end - first - len(observed)
        if count and total < limit:
            gaps = (calendar[i].isoformat() for i in range(first, end) if calendar[i] not in observed)
            missing[symbol] = list(islice(gaps, min(count, limit - total)))
        total += count
    return missing, total


def audit(cfg: Config, path, *, market=None, threshold=DEFAULT_THRESHOLD, limit=DEFAULT_LIMIT):
    """Return a report; hard problems flip ``ok`` instead of raising."""
    if type(threshold) not in (int, float) or not math.isfinite(threshold) or threshold < 0:
        raise ValueError("单日变动幅度必须是非负有限数值")
    if type(limit) is not int or limit < 1:
        raise ValueError("每类问题的展示条数须为正整数")
    contents = Path(path).read_bytes()
    raw_rows = csv_rows(contents)
    bad, rows = [], []
    for index, raw in enumerate(raw_rows):
        parsed = _parse(raw, bad, index)
        if parsed is not None:
            rows.append(parsed)
    if not raw_rows:
        raise ValueError("文件中没有可解析的日线")
    by_symbol = defaultdict(list)
    for row in rows:
        by_symbol[row["security_id"]].append(row)
    for symbol in by_symbol:
        by_symbol[symbol].sort(key=lambda item: item["date"])

    counts = defaultdict(int)
    for row in rows:
        counts[(row["security_id"], row["date"])] += 1
    duplicates = [{"security_id": symbol, "date": day.isoformat(), "count": count}
                  for (symbol, day), count in sorted(counts.items()) if count > 1]

    sessions = certified_sessions(cfg, market) if market else None
    calendar_set = set(sessions or [])
    panel_dates = sorted({row["date"] for row in rows})
    outside = [day.isoformat() for day in panel_dates if calendar_set and day.isoformat() not in calendar_set]

    zone = ZoneInfo(cfg.timezone)
    early = [{"security_id": row["security_id"], "date": row["date"].isoformat(),
              "available_at": row["available_at"].isoformat()}
             for row in rows
             if row["available_at"] < datetime.combine(row["date"], CLOSE, zone)]

    calendar = [date.fromisoformat(day) for day in sessions] if sessions else panel_dates
    positions = {day: i for i, day in enumerate(calendar)}
    missing, missing_count = _gaps(by_symbol, calendar, positions, limit)

    actions = action_map(cfg)
    ex_dates = defaultdict(set)
    for symbol, entries in actions.items():
        ex_dates[security_key(symbol)].update(day for day, _ in entries)
    moves, zero_volume, mixed_sources = [], [], []
    for symbol, items in sorted(by_symbol.items()):
        sources = sorted({item["source"] for item in items})
        if len(sources) > 1:
            mixed_sources.append({"security_id": symbol, "sources": sources[:limit], "count": len(sources)})
        equity = equity_candidate(symbol)
        if equity:
            zero_volume.extend({"security_id": symbol, "date": row["date"].isoformat()}
                               for row in items if row["volume"] == 0)
        for previous, current in zip(items, items[1:], strict=False):
            before, after = previous["date"], current["date"]
            # A cumulative move over a gap cannot be reported as a daily jump.
            if (before not in positions or after not in positions or positions[after] - positions[before] != 1
                    or counts[symbol, before] != 1 or counts[symbol, after] != 1
                    or (equity and (not previous["volume"] or not current["volume"]))):
                continue
            change = current["close"] / previous["close"] - 1
            if not math.isfinite(change):
                raise ValueError("相邻日线的涨跌幅超出可计算范围，请核对价格")
            if abs(change) >= threshold:
                moves.append({"security_id": symbol, "date": current["date"].isoformat(),
                              "change": round(change, 6),
                              "action_registered": current["date"].isoformat() in ex_dates.get(symbol, set())})
    moves.sort(key=lambda item: (-abs(item["change"]), item["security_id"], item["date"]))

    findings = {"bad_rows": bad, "duplicates": duplicates, "dates_outside_calendar": outside,
                "available_at_before_close": early, "zero_volume": zero_volume, "mixed_sources": mixed_sources}
    totals = {key: len(values) for key, values in findings.items()}
    totals.update(missing_sessions=missing_count, large_moves=len(moves))
    problems = {key: values[:limit] for key, values in findings.items()}
    problems["missing_sessions"] = missing
    ok = not (bad or duplicates or outside or early)
    notes = []
    if not sessions:
        notes.append("未使用认证日历：缺失按本文件出现过的日期计算，不代表交易所口径" if market else
                     "未指定 --market，缺失按本文件出现过的日期计算")
    if moves and not actions:
        notes.append("未导入公司行动：跳空无法区分除权与数据错误，请对照 actions-import")
    if missing_count or zero_volume:
        notes.append("缺口仅统计每个标的首末记录之间的日期。A 股候选代码的零成交量单列，均不能据此判定停牌")
    if mixed_sources:
        notes.append("同一标的存在多个行情来源，请核对价格口径和成交量单位")
    return {
        "ok": ok, "quality_status": "error" if not ok else "warning" if any(totals.values()) else "ok",
        "problem_counts": totals, "truncated": [key for key, n in totals.items() if n > limit],
        "file": str(path), "csv_sha256": digest(contents), "rows": len(rows), "symbols": sorted(by_symbol),
        "range": [panel_dates[0].isoformat(), panel_dates[-1].isoformat()] if panel_dates else [],
        "timezone": cfg.timezone,
        "calendar": ({"market": market, "certified": True, "sessions": len(sessions)} if sessions else
                     {"market": market, "certified": False}),
        "threshold": threshold,
        "problems": problems, "large_moves": moves[:limit], "notes": notes,
    }
