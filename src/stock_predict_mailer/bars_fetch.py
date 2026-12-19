"""Fetch daily bars from a declared source into the nine-field data contract.

Fetching is dependency-free and writes a plain CSV; turning that CSV into an
immutable snapshot stays in the research path (``legacy update-bars``), which
needs the research extra. Nothing here invents a bar: a symbol with no rows, a
date outside the window, or a session that has not closed yet stops the write.

``available_at`` is the moment this machine actually received the rows. Backfill
can declare the exchange convention instead (``--assume-session-close``), and the
provenance file records which of the two was used.
"""
from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, datetime, time, timedelta, timezone
from itertools import islice
from pathlib import Path

from .core import atomic_write, digest, timestamp, write_json
from .data import FIELDS, validate_rows
from .market_symbols import security_key
from .plugins import registry

SHANGHAI = timezone(timedelta(hours=8))
SECURITY = re.compile(r"(sh|sz)\.([0-9]{6})")
SESSION_CLOSE = time(15, 5)
SETTLED_AT = time(18, 0)
MAX_SPAN_DAYS = 3660
MAX_ROWS = 200_000
LOT_SIZE = 100  # quoting sources report 手; the contract's volume unit is shares
POOL_COLUMNS = ("股票代码", "security_id", "symbol", "code")
VENUE_COLUMNS = ("交易所", "exchange", "venue", "市场", "market")
VENUES = {"sh": "sh", "sse": "sh", "上交所": "sh", "上海": "sh", "沪": "sh", "上海证券交易所": "sh",
          "sz": "sz", "szse": "sz", "深交所": "sz", "深圳": "sz", "深": "sz", "深圳证券交易所": "sz"}
MAINLAND_MARKETS = ("cn", "a股", "沪深", "沪深a股")
MARKET_BY_PREFIX = {"6": "sh", "0": "sz", "3": "sz"}


class FetchError(Exception):
    """Rows that cannot enter a snapshot; never downgraded to a warning."""

    code = "FETCH_FAILED"

    def __init__(self, message):
        super().__init__(message)
        self.message = message
        self.retryable = False

    def as_dict(self):
        return {"error": {"code": self.code, "message": self.message, "retryable": self.retryable}}


def parse_symbols(value):
    """``sh.600519,sz.000001`` → validated, ordered, de-duplicated tuple."""
    return _symbols(item for item in str(value).split(",") if item.strip())


def _symbols(items):
    seen = {}
    for value in items:
        item = value.strip().lower() if isinstance(value, str) else ""
        if not SECURITY.fullmatch(item):
            raise FetchError(f"证券代码须形如 sh.600519 或 sz.000001：{item}")
        if item in seen:
            raise FetchError(f"证券代码重复：{item}")
        seen[item] = None
    if not seen:
        raise FetchError("至少需要一个证券代码，例如 sh.600519,sz.000001")
    return tuple(seen)


def parse_window(start, end):
    try:
        first, last = date.fromisoformat(str(start)), date.fromisoformat(str(end))
        if (first.isoformat(), last.isoformat()) != (str(start), str(end)):
            raise ValueError()
    except ValueError:
        raise FetchError("起止日期须形如 YYYY-MM-DD") from None
    if first > last:
        raise FetchError("起始日期不能晚于结束日期")
    if (last - first).days > MAX_SPAN_DAYS:
        raise FetchError(f"单次最多取 {MAX_SPAN_DAYS} 天，请分段采集")
    return first, last


def _normalise(token, exchange=""):
    """Prefer an explicit venue, keeping the legacy bare stock-pool convention."""
    text = security_key(token)
    venue = VENUES.get(exchange.strip().lower())
    if exchange.strip() and venue is None:
        raise FetchError("股票池交易所无法识别，当前只支持 sh/sz")
    if not text:
        raise FetchError("股票池里出现空代码")
    if SECURITY.fullmatch(text):
        if venue and text[:2] != venue:
            raise FetchError("股票池证券代码与交易所不一致")
        return text
    if re.fullmatch(r"[0-9]{6}", text):
        market = venue or MARKET_BY_PREFIX.get(text[0])
        if market is None:
            raise FetchError(f"无法从代码 {text} 判断市场（当前只支持 sh/sz），请写成 sh.{text} 或 sz.{text}")
        return f"{market}.{text}"
    raise FetchError(f"证券代码须形如 sh.600519 或六位数字：{text}")


def read_symbols(path):
    """Pool file: a CSV with a code column (catalog output), or one code per line.

    Duplicates are collapsed: a pool assembled from several lists repeats rows,
    and fetching the same symbol twice would only produce the same bars.
    """
    try:
        raw = Path(path).read_bytes().decode("utf-8-sig")
        lines = [cells for cells in csv.reader(io.StringIO(raw, newline=""), strict=True)
                 if cells and any(cell.strip() for cell in cells) and not cells[0].lstrip().startswith("#")]
    except (csv.Error, UnicodeDecodeError):
        raise FetchError("股票池 CSV 格式无效，请核对 UTF-8 编码、引号和列数") from None
    if not lines:
        raise FetchError(f"股票池文件为空：{path}")
    header = [cell.strip().lower() for cell in lines[0]]
    columns = [i for i, name in enumerate(header) if name in POOL_COLUMNS]
    venues = [i for i, name in enumerate(header) if name in VENUE_COLUMNS]
    if len(header) > 1 or columns:
        if not columns:
            raise FetchError(f"CSV 里找不到代码列（{'/'.join(POOL_COLUMNS)}），实际列为：{header[:6]}")
        if len(columns) != 1 or len(venues) > 1:
            raise FetchError("股票池代码或交易所列含义重复")
        rows, column = lines[1:], columns[0]
    else:
        rows, column = lines, 0
    seen = {}
    for cells in rows:
        if len(cells) != len(header):
            raise FetchError("股票池 CSV 行列数与表头不一致")
        venue = cells[venues[0]] if venues else ""
        if venues and header[venues[0]] in ("市场", "market") and venue.strip().lower() in MAINLAND_MARKETS:
            venue = ""
        seen[_normalise(cells[column], venue)] = None
    if not seen:
        raise FetchError("股票池里没有可用的证券代码")
    return tuple(seen)


def _check_declarations(bar, symbol_id, source):
    code_declared = venue_declared = False
    for key in ("symbol", "security_id", "code"):
        if key not in bar:
            continue
        value = security_key(bar[key]) if isinstance(bar[key], str) else None
        if value not in (symbol_id, symbol_id[3:]):
            raise FetchError(f"{symbol_id} 的日线标的与请求不一致")
        code_declared = True
        venue_declared |= value == symbol_id
    for key in ("exchange", "market"):
        if key in bar:
            raw = str(bar[key]).strip().lower()
            if key == "market" and raw in MAINLAND_MARKETS:
                continue
            venue = VENUES.get(raw)
            if source == "market_eastmoney" and raw in ("1", "0"):
                venue = "sh" if raw == "1" else "sz"
            if venue != symbol_id[:2]:
                raise FetchError(f"{symbol_id} 的日线交易所与请求不一致")
            venue_declared = True
    if bar.get("synthetic", False) is not False or bar.get("source", source) != source:
        raise FetchError(f"{symbol_id} 的日线不是所请求来源的实测数据")
    for key in ("adjustment", "basis", "price_basis"):
        if key in bar and bar[key] not in ("none", "unadjusted", "不复权"):
            raise FetchError(f"{symbol_id} 的日线复权口径与请求不一致")
    if source == "market_eastmoney" and str(bar.get("fqt", 0)) != "0":
        raise FetchError(f"{symbol_id} 的日线复权口径与请求不一致")
    if bar.get("volume_unit", "lots") not in ("lots", "手"):
        raise FetchError(f"{symbol_id} 的日线成交量单位与请求不一致")
    return code_declared and venue_declared


def _row(bar, symbol_id, source, first, last, received, assume_session_close):
    if not isinstance(bar, dict):
        raise FetchError(f"{symbol_id} 的日线行格式无效")
    declared_identity = _check_declarations(bar, symbol_id, source)
    day = date.fromisoformat(bar["at"])
    if day.isoformat() != bar["at"] or not first <= day <= last:
        raise FetchError(f"{symbol_id} 返回了无效或区间外的日期 {day}")
    if received < datetime.combine(day, SESSION_CLOSE, SHANGHAI):
        raise FetchError(f"{symbol_id} 的 {day} 尚未收盘，请把 --end 设为上一交易日，或收盘后再取")
    available = datetime.combine(day, SETTLED_AT, SHANGHAI) if assume_session_close else received
    for field in ("observed_at", "available_at"):
        if field in bar:
            declared = timestamp(bar[field]).astimezone(SHANGHAI)
            if not datetime.combine(day, time(15), SHANGHAI) <= declared <= received:
                raise FetchError(f"{symbol_id} 的日线声明时间早于收盘或晚于接收")
            available = max(available, declared)
    if isinstance(bar["volume"], bool):
        raise FetchError(f"{symbol_id} 的日线成交量无效")
    row = {"date": bar["at"], "security_id": symbol_id, "source": source, "available_at": available.isoformat(),
           "open": bar["open"], "high": bar["high"], "low": bar["low"], "close": bar["close"],
           "volume": float(bar["volume"]) * LOT_SIZE}
    return row, declared_identity


def _collect_one(fetch, source, symbol_id, first, last, timeout, clock, assume_session_close):
    try:
        response = fetch(symbol_id.replace(".", ""), first, last, timeout)
        # A lazy adapter may keep downloading until the last row is read.
        # One more than the maximum number of distinct days exposes overflow.
        bars = list(islice(response, MAX_SPAN_DAYS + 2)) if response is not None else []
    except FetchError:
        raise
    except Exception as exc:
        # A plugin failure must read as a fetch failure, not as a generic
        # runtime error the CLI would report as "another delivery is running".
        raise FetchError(f"{symbol_id} 取数失败：{exc}") from exc
    if not bars:
        raise FetchError(f"{symbol_id} 在 {first}..{last} 没有返回任何日线")
    received = clock() if clock else datetime.now(SHANGHAI)
    if not isinstance(received, datetime) or received.utcoffset() is None:
        raise FetchError("取数时间必须带时区")
    received = received.astimezone(SHANGHAI)
    try:
        rows, unconfirmed = [], 0
        for bar in bars:
            row, declared_identity = _row(bar, symbol_id, source, first, last, received, assume_session_close)
            rows.append(row)
            if not declared_identity:
                unconfirmed += 1
        if len({r["date"] for r in rows}) != len(rows):
            raise FetchError(f"{symbol_id} 的日线日期重复出现")
        return validate_rows(rows), received, unconfirmed
    except (KeyError, ValueError, TypeError, OverflowError):
        raise FetchError(f"{symbol_id} 的日线日期、开高低收、成交量或时间格式无效") from None


def collect(symbol_ids, first, last, *, source="market_eastmoney", timeout=8.0,
            assume_session_close=False, clock=None, fetch=None, on_error="stop"):
    """Fetch and validate; returns ``(rows, provenance)`` and never writes a partial file."""
    if on_error not in ("stop", "skip"):
        raise FetchError("on_error 只接受 stop 或 skip")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise FetchError("取数超时须为有限正数")
    if type(assume_session_close) is not bool:
        raise FetchError("历史可用时间假设必须明确为布尔值")
    symbol_ids = parse_symbols(symbol_ids) if isinstance(symbol_ids, str) else _symbols(symbol_ids)
    first, last = parse_window(first, last)
    adapter = _adapter(source)
    rows, receipts, failures, unconfirmed = [], {}, [], {}
    for symbol_id in symbol_ids:
        try:
            fetched, received, missing = _collect_one(fetch or adapter.bars, source, symbol_id, first, last,
                                                       timeout, clock, assume_session_close)
        except FetchError as exc:
            if on_error == "stop":
                raise
            failures.append({"symbol": symbol_id, "error": str(exc)})
            continue
        receipts[symbol_id] = received
        if missing:
            unconfirmed[symbol_id] = missing
        rows.extend(fetched)
        if len(rows) > MAX_ROWS:
            raise FetchError(f"本次 {len(rows)} 行超过 {MAX_ROWS} 行上限，请分段采集")
    if not rows:
        raise FetchError("全部标的都没有可用日线，未写出文件")
    fetched_at = max(receipts.values())
    warnings = []
    if not assume_session_close and last < fetched_at.date() - timedelta(days=1):
        warnings.append(f"区间止于 {last}，但 available_at 记为各标的接收时间，最晚 {fetched_at.date()}；"
                        f"若要回溯历史，请加 --assume-session-close 并接受其假设")
    rows.sort(key=lambda item: (item["security_id"], item["date"]))
    provenance = {
        "fetched_at": fetched_at.isoformat(),
        "received_at": {symbol: moment.isoformat() for symbol, moment in receipts.items()},
        "adapter_override": fetch is not None,
        "rows_without_declared_identity": unconfirmed,
        "source": registry.identity(source) | {"label": adapter.manifest.label},
        "symbols": list(symbol_ids), "start": first.isoformat(), "end": last.isoformat(),
        "rows": len(rows), "first_date": min(r["date"] for r in rows), "last_date": max(r["date"] for r in rows),
        "available_at": "session_close" if assume_session_close else "fetched",
        "price_basis": "unadjusted",
        "volume_unit": "shares",
        "source_volume_unit": "lots",
        "failed": failures,
        "warnings": warnings,
        "timeout_seconds": timeout,
    }
    return rows, provenance


def _adapter(source_id):
    adapter = registry.resolve(source_id, "market_source")
    if "bars" not in adapter.manifest.capabilities:
        raise FetchError(f"行情源 {source_id} 没有声明 bars 能力，无法用于采集")
    return adapter


def write(output, rows, provenance):
    """Write the CSV and its provenance sidecar atomically."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path = Path(output)
    payload = buffer.getvalue().encode("utf-8")
    provenance["csv_sha256"] = digest(payload)
    atomic_write(path, payload)
    sidecar = Path(str(path) + ".provenance.json")
    write_json(sidecar, provenance)
    return path, sidecar


def run(symbols_value, start, end, output, *, source="market_eastmoney", timeout=8.0,
        assume_session_close=False, clock=None, fetch=None, on_error="stop"):
    rows, provenance = collect(symbols_value, start, end, source=source, timeout=timeout,
                               assume_session_close=assume_session_close, clock=clock, fetch=fetch,
                               on_error=on_error)
    path, sidecar = write(output, rows, provenance)
    return {**provenance, "ok": not provenance["failed"], "output": str(path), "provenance": str(sidecar)}
