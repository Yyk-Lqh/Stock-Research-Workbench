"""Certified exchange calendars and corporate actions for self-collected data.

Two separate governance objects, both owner-recorded:

* a *calendar* replaces the benchmark-observed session list, so a missing
  benchmark day is skipped instead of being compressed into a false adjacency;
* *corporate actions* adjust historical prices for splits and cash events, so a
  labelled open-to-open return is not silently broken by an ex-date.

Nothing here is authentication: ``principal`` stays a trusted local operator.
Certification is a local statement of provenance ("I imported this from X"), and
the record keeps the source string so a reviewer can re-check it.
"""
from __future__ import annotations

import csv
import io
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

from .core import Config, connect, now
from .market_symbols import security_key

CALENDAR_FIELDS = ("date",)
ACTION_FIELDS = ("security_id", "ex_date", "kind", "price_factor")
ACTION_KINDS = ("split", "reverse_split", "cash_dividend", "spin_off")
BASES = ("unadjusted", "forward_adjusted", "backward_adjusted")


def schema(con) -> None:
    con.executescript("""
      CREATE TABLE IF NOT EXISTS exchange_calendars (
        market TEXT NOT NULL, session TEXT NOT NULL, source TEXT NOT NULL,
        certified_at TEXT NOT NULL, PRIMARY KEY (market, session));
      CREATE TABLE IF NOT EXISTS corporate_actions (
        security_id TEXT NOT NULL, ex_date TEXT NOT NULL, kind TEXT NOT NULL,
        price_factor REAL NOT NULL, source TEXT NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY (security_id, ex_date, kind));
    """)


def _rows(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    try:
        header = reader.fieldnames
        records = list(reader)
    except csv.Error:
        raise ValueError("CSV 格式无效，请检查分隔符和引号") from None
    if header is None:
        raise ValueError("empty CSV")
    if len(set(header)) != len(header) or "" in header:
        raise ValueError("CSV headers must be distinct and nonempty")
    if any(None in row or None in row.values() for row in records):
        raise ValueError("CSV data must match its header")
    return records


def import_calendar(cfg: Config, path: Path, market: str, source: str = "owner-import") -> dict:
    """Record one certified trading-session list for a market.

    The import is additive and idempotent: re-importing the same file adds no
    duplicate sessions. A later import may extend the list but never silently
    removes sessions, because a shrinking calendar would rewrite history.
    """
    if not isinstance(market, str) or not market.strip() or len(market) > 100:
        raise ValueError("market must be a short nonempty string")
    if not isinstance(source, str) or not source.strip() or len(source) > 200:
        raise ValueError("calendar source is required so the certification can be re-checked")
    text = path.read_bytes().decode("utf-8-sig")
    records = _rows(text)
    if not records:
        raise ValueError("empty calendar file")
    header = set(records[0])
    field = "date" if "date" in header else "session" if "session" in header else None
    if field is None or {"date", "session"} <= header:
        raise ValueError("calendar needs exactly one of date or session")
    sessions = []
    for record in records:
        value = (record.get(field) or "").strip()
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("calendar sessions must be YYYY-MM-DD")
        sessions.append(value)
    unique = sorted(set(sessions))
    stamp = now()
    with connect(cfg) as con:
        schema(con)
        con.execute("BEGIN IMMEDIATE")
        before = {row["session"] for row in con.execute(
            "SELECT session FROM exchange_calendars WHERE market=?", (market,))}
        con.executemany("INSERT OR IGNORE INTO exchange_calendars VALUES (?, ?, ?, ?)",
                        [(market, session, source, stamp) for session in unique])
        after = {row["session"] for row in con.execute(
            "SELECT session FROM exchange_calendars WHERE market=?", (market,))}
    return {"market": market, "imported": len(unique), "added": len(after - before),
            "total_sessions": len(after), "start": min(after), "end": max(after),
            "source": source, "removed_by_this_import": sorted(before - after)}


def certified_sessions(cfg: Config, market: str) -> list[str] | None:
    """Certified sessions for a market, or None when the owner never imported one."""
    with connect(cfg) as con:
        schema(con)
        rows = con.execute("SELECT session FROM exchange_calendars WHERE market=? ORDER BY session",
                           (market,)).fetchall()
    return [row["session"] for row in rows] if rows else None


def calendar_status(cfg: Config, market: str) -> dict:
    sessions = certified_sessions(cfg, market)
    if sessions is None:
        return {"market": market, "certified": False,
                "note": "no certified calendar; the benchmark-observed session list is used instead"}
    return {"market": market, "certified": True, "sessions": len(sessions),
            "start": sessions[0], "end": sessions[-1]}


def import_actions(cfg: Config, path: Path, source: str = "owner-import") -> dict:
    """Record corporate actions as price factors applied to bars before the ex-date.

    ``price_factor`` multiplies historical prices; 2-for-1 split = 0.5, reverse
    split 1-for-2 = 2.0. Volume uses the inverse, so a volume ratio across the
    ex-date stays comparable.
    """
    if not isinstance(source, str) or not source.strip() or len(source) > 200:
        raise ValueError("corporate action source is required")
    text = path.read_bytes().decode("utf-8-sig")
    records = _rows(text)
    if not records:
        raise ValueError("empty corporate action file")
    if not set(ACTION_FIELDS) <= set(records[0]):
        raise ValueError(f"corporate actions need columns {', '.join(ACTION_FIELDS)}")
    stamp = now()
    clean = []
    for record in records:
        security = (record["security_id"] or "").strip()
        ex_date = (record["ex_date"] or "").strip()
        kind = (record["kind"] or "").strip()
        if not security:
            raise ValueError("corporate action needs a security_id")
        if date.fromisoformat(ex_date).isoformat() != ex_date:
            raise ValueError("ex_date must be YYYY-MM-DD")
        if kind not in ACTION_KINDS:
            raise ValueError(f"unsupported corporate action kind: {kind}")
        try:
            factor = float(record["price_factor"])
        except (TypeError, ValueError):
            raise ValueError("price_factor must be numeric") from None
        if not 0.001 <= factor <= 1000:
            raise ValueError("price_factor must be in 0.001..1000")
        clean.append((security, ex_date, kind, factor, source, stamp))
    with connect(cfg) as con:
        schema(con)
        con.execute("BEGIN IMMEDIATE")
        for event in clean:
            existing = con.execute("""SELECT price_factor FROM corporate_actions
                WHERE security_id=? AND ex_date=? AND kind=?""", event[:3]).fetchone()
            if existing is None:
                con.execute("INSERT INTO corporate_actions VALUES (?, ?, ?, ?, ?, ?)", event)
            elif existing[0] != event[3]:
                raise ValueError("公司行动因子与已有记录冲突，整批未导入")
    return {"imported": len(clean), "securities": len({row[0] for row in clean}),
            "start": min(row[1] for row in clean), "end": max(row[1] for row in clean), "source": source}


def action_map(cfg: Config, *, symbols: set[str] | None = None) -> dict[str, list[tuple[str, float]]]:
    """Keep stored IDs by default. A contract resolves explicit aliases before compounding."""
    with connect(cfg) as con:
        schema(con)
        rows = con.execute("SELECT security_id, ex_date, kind, price_factor FROM corporate_actions").fetchall()
    aliases = {security_key(symbol): symbol for symbol in symbols} if symbols is not None else None
    if aliases is not None and len(aliases) != len(symbols):
        raise ValueError("契约包含同一证券的多个代码写法，无法确定公司行动归属")
    events = {}
    for row in rows:
        symbol = row["security_id"]
        if aliases is not None:
            symbol = aliases.get(security_key(symbol))
            if symbol is None:
                continue
        # A split and cash dividend may share a date. Only repeated declarations
        # of the same event are idempotent, and only if their factors agree.
        key = (symbol, row["ex_date"], row["kind"])
        factor = float(row["price_factor"])
        if key in events and events[key] != factor:
            raise ValueError("同一证券不同代码写法对应的公司行动因子冲突，请先核对")
        events[key] = factor
    grouped: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for (symbol, day, _), factor in sorted(events.items()):
        grouped[symbol].append((day, factor))
    return dict(grouped)


def adjust_rows(rows: list[dict], actions: dict[str, list[tuple[str, float]]], price_basis: str = "backward_adjusted") -> tuple[list[dict], dict]:
    """Apply cumulative corporate actions to a copy of the bars.

    Backward adjustment multiplies bars strictly before every ex-date, which keeps
    the most recent price untouched. Forward adjustment would instead divide the
    later bars; only ``unadjusted`` and the backward form are applied here, and an
    unsupported basis is rejected rather than silently approximated.
    """
    if price_basis not in BASES:
        raise ValueError("unsupported price basis")
    if price_basis == "forward_adjusted":
        raise ValueError("forward-adjusted prices are not produced locally; import backward-adjusted data or a factor file")
    if price_basis == "unadjusted" or not actions or not rows:
        return rows, {"adjusted": False, "basis": price_basis, "actions_applied": 0}
    anchor = max(row["date"] for row in rows)
    adjusted, applied = [], 0
    for row in rows:
        events = actions.get(row["security_id"])
        factor = 1.0
        for ex_date, value in events or ():
            if row["date"] < ex_date <= anchor:
                factor *= value
        if factor == 1.0:
            adjusted.append(row)
            continue
        if not math.isfinite(factor) or factor <= 0:
            raise ValueError("invalid cumulative price factor")
        copy = dict(row)
        for field in ("open", "high", "low", "close"):
            copy[field] = row[field] * factor
        copy["volume"] = row["volume"] / factor
        if not all(0 < copy[k] < math.inf for k in ("open", "high", "low", "close")) or not 0 <= copy["volume"] < math.inf:
            raise ValueError("adjusted price or volume is outside the supported range")
        adjusted.append(copy)
        applied += 1
    return adjusted, {"adjusted": applied > 0, "basis": price_basis, "actions_applied": applied,
                      "securities_with_actions": len(actions)}


def market_context(cfg: Config, contract: dict, manifest: dict | None = None) -> tuple[list[str] | None, dict | None]:
    """Certified sessions and corporate actions that apply to this contract.

    Only explicitly unadjusted input can use local factors. Already adjusted
    input must match its contract exactly and does not consume factors.
    """
    sessions = certified_sessions(cfg, contract["market"])
    target = contract["price_basis"]
    if manifest is not None:
        provenance = manifest.get("provenance", {})
        if not isinstance(provenance, dict):
            raise ValueError("invalid price provenance")
        declared = provenance.get("price_basis")
        if declared == target:
            # The imported bars already use the requested basis. Applying local
            # actions would silently rescale the series a second time.
            return sessions, None
        if declared not in (None, "unknown", "unadjusted"):
            raise ValueError("dataset price_basis conflicts with the task contract")
        if target != "unadjusted" and declared != "unadjusted":
            raise ValueError("复权前需要确认快照的原始价格口径")
    if target == "unadjusted":
        return sessions, None
    if target != "backward_adjusted":
        raise ValueError("该价格口径需直接导入已按相同口径处理的行情")
    symbols = {*contract["universe"], contract["benchmark_id"]}
    actions = action_map(cfg, symbols=symbols) or None
    if manifest is not None and not actions:
        raise ValueError("未导入公司行动，无法将不复权行情转换为契约要求的价格")
    return sessions, actions


def has_trading_bar(row: dict | None) -> bool:
    """A zero-volume day does not prove a halt, but it cannot prove a trade."""
    return row is not None and row.get("suspended", False) is False and row["volume"] > 0
