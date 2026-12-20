"""Loopback relay for display-only market quotes.

Quotes decorate the hall wall and nothing else: they never become task input,
prediction input or model input. A failed fetch keeps the last validated snapshot
and says so; a first failure returns no snapshot at all rather than inventing one.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ..naming import PROJECT_NAME
from ..plugins.errors import PluginError

SHANGHAI = timezone(timedelta(hours=8))
SYMBOL = re.compile(r"^(sh|sz)[0-9]{6}$")
TENCENT_QUOTE = "https://qt.gtimg.cn/q={symbols}"
TENCENT_KLINE = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={symbol},day,,,{count},qfq"
SINA_QUOTE = "https://hq.sinajs.cn/list={symbols}"
SINA_REFERER = "https://finance.sina.com.cn"
DEFAULT_INSTRUMENTS = (
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000300", "沪深300"),
)
MAX_INSTRUMENTS = 4
MAX_SOURCES = 4
MAX_POINTS = 500
KLINE_COUNT = 40
LIVE_SECONDS = 180
CANDLE_SECONDS = 600
ACTIVE_TTL = 5
IDLE_TTL = 300
TIMEOUT_SECONDS = 6.0


class MarketError(RuntimeError):
    """The provider answered with data that cannot be shown as a real quote."""


def _number(value, field, low=None, high=None):
    try:
        if isinstance(value, bool):
            raise ValueError()
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise MarketError(f"{field}不是数值") from None
    if not math.isfinite(number):
        raise MarketError(f"{field}不是有限数值")
    if low is not None and number < low:
        raise MarketError(f"{field}低于下限")
    if high is not None and number > high:
        raise MarketError(f"{field}高于上限")
    return number


def _http(url, timeout, encoding, referer=None):
    headers = {"User-Agent": f"Mozilla/5.0 (compatible; {PROJECT_NAME}/1)", "Accept": "*/*"}
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(2 * 1024 * 1024 + 1)
    if len(body) > 2 * 1024 * 1024:
        raise MarketError("行情响应超过 2 MiB")
    return body.decode(encoding, "replace")


def _tencent_time(value):
    text = str(value).strip()
    try:
        return datetime.strptime(text[:14], "%Y%m%d%H%M%S").replace(tzinfo=SHANGHAI)
    except ValueError:
        raise MarketError("行情源时间无效") from None


def _sina_time(day, clock):
    try:
        return datetime.strptime(f"{str(day).strip()} {str(clock).strip()}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=SHANGHAI)
    except ValueError:
        raise MarketError("行情源时间无效") from None


def _rows(text, prefix, separator):
    rows = {}
    for line in text.split(";"):
        line = line.strip()
        if not line.startswith(prefix) or "=" not in line:
            continue
        head, body = line.split("=", 1)
        symbol = head[len(prefix):].strip().lower()
        if symbol in rows:
            raise MarketError("行情标的重复")
        rows[symbol] = body.strip().strip('"').split(separator)
    return rows


def parse_tencent(text, instruments):
    """Return one quote per configured symbol, in configured order."""
    rows = _rows(text, "v_", "~")
    quotes = []
    for symbol, label in instruments:
        fields = rows.get(symbol)
        if not fields or len(fields) < 33:
            raise MarketError(f"行情源未返回 {symbol}")
        if fields[2].strip() != symbol[2:]:
            raise MarketError("行情标的与请求不一致")
        name = (fields[1].strip() or label)[:60]
        quotes.append({"symbol": symbol, "name": name, "last": _number(fields[3], "最新价", 0.0001, 1e9),
                       "change_pct": _number(fields[32], "涨跌幅", -100, 100), "at": _tencent_time(fields[30])})
    return quotes


def parse_sina(text, instruments):
    """Same contract as :func:`parse_tencent` for the fallback provider."""
    rows = _rows(text, "var hq_str_", ",")
    quotes = []
    for symbol, label in instruments:
        fields = rows.get(symbol)
        if not fields or len(fields) < 32:
            raise MarketError(f"行情源未返回 {symbol}")
        name = (fields[0].strip() or label)[:60]
        last, previous = _number(fields[3], "最新价", 0.0001, 1e9), _number(fields[2], "昨收", 0.0001, 1e9)
        change = (last / previous - 1) * 100
        if not -100 <= change <= 100:
            raise MarketError("涨跌幅超出范围")
        quotes.append({"symbol": symbol, "name": name, "last": last, "change_pct": round(change, 4),
                       "at": _sina_time(fields[30], fields[31])})
    return quotes


def tencent_quotes(instruments, timeout):
    return parse_tencent(_http(TENCENT_QUOTE.format(symbols=",".join(s for s, _ in instruments)), timeout, "gbk"), instruments)


def sina_quotes(instruments, timeout):
    return parse_sina(_http(SINA_QUOTE.format(symbols=",".join(s for s, _ in instruments)), timeout, "gbk", SINA_REFERER), instruments)


def _candle(day, open_, close, high, low, volume, previous):
    try:
        if date.fromisoformat(day).isoformat() != day or day <= previous:
            raise ValueError()
    except (ValueError, TypeError):
        raise MarketError("日线日期须有效且严格递增") from None
    open_, close = _number(open_, "开盘", 0, 1e9), _number(close, "收盘", 0, 1e9)
    high, low = _number(high, "最高", 0, 1e9), _number(low, "最低", 0, 1e9)
    if low <= 0 or low > min(open_, close) or high < max(open_, close):
        raise MarketError("日线高低范围无效")
    return {"at": day, "open": open_, "high": high, "low": low, "close": close,
            "volume": _number(volume, "成交量", 0, 1e18)}


def parse_candles(text, symbol):
    """Daily OHLC for the overview chart; raises instead of synthesising bars."""
    try:
        body = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        raise MarketError("日线数据不是 JSON") from None
    if not isinstance(body, dict) or str(body.get("code", 0)) != "0" or not isinstance(body.get("data"), dict):
        raise MarketError("日线数据格式无效")
    node = body["data"].get(symbol)
    if not isinstance(node, dict) or node.get("symbol", symbol) != symbol:
        raise MarketError("日线标的与请求不一致")
    field, adjustment = ("day", "none") if node.get("day") else ("qfqday", "qfq")
    rows = node.get(field)
    if not isinstance(rows, list):
        raise MarketError("日线数据格式无效")
    candles = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 6:
            raise MarketError("日线行格式无效")
        candle = _candle(*row[:6], candles[-1]["at"] if candles else "")
        candles.append({**candle, "symbol": symbol, "adjustment": adjustment})
    if len(candles) < 2:
        raise MarketError("日线数据不足")
    return candles[-MAX_POINTS:]


def tencent_candles(symbol, timeout, count=KLINE_COUNT):
    return parse_candles(_http(TENCENT_KLINE.format(symbol=symbol, count=count), timeout, "utf-8"), symbol)


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("行情配置存在重复字段")
    return fields


def _settings(root, *, strict=False):
    """Read ``market.json``; display knobs fall back, the source list does not.

    Analysis requests opt into strict reads. Missing configuration uses the
    default providers, but an unreadable file or invalid switch cannot silently
    authorize them. Display settings keep their existing fallback behavior.
    """
    fallback = (DEFAULT_INSTRUMENTS, 10, True, None)
    if not root:
        return fallback
    try:
        raw = json.loads((Path(root) / "market.json").read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    except FileNotFoundError:
        return fallback
    except (OSError, ValueError, RecursionError):
        if strict:
            raise ValueError("无法读取工作区行情配置") from None
        return fallback
    if strict and (not isinstance(raw, dict) or not isinstance(raw.get("enabled", True), bool)
                   or "sources" in raw and raw["sources"] is None):
        raise ValueError("工作区行情配置无效")
    if not isinstance(raw, dict):
        return fallback
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        enabled = True
    refresh = raw.get("refresh_seconds", 10)
    if isinstance(refresh, bool) or not isinstance(refresh, int) or not 5 <= refresh <= 60:
        refresh = 10
    sources = raw.get("sources")
    items = raw.get("instruments")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_INSTRUMENTS:
        return (DEFAULT_INSTRUMENTS, refresh, enabled, sources)
    instruments, seen = [], set()
    for item in items:
        symbol = item.get("symbol") if isinstance(item, dict) else item
        label = item.get("name") if isinstance(item, dict) else None
        symbol = symbol.strip().lower() if isinstance(symbol, str) else ""
        if not SYMBOL.match(symbol) or symbol in seen:
            return (DEFAULT_INSTRUMENTS, refresh, enabled, sources)
        seen.add(symbol)
        instruments.append((symbol, label.strip()[:60] if isinstance(label, str) and label.strip() else ""))
    return (tuple(instruments), refresh, enabled, sources)


def _sources(raw):
    """An explicit, validated source chain; ``None`` means the declared default."""
    if raw is None:
        return None
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SOURCES:
        raise ValueError(f"market.json 的 sources 须为 1 到 {MAX_SOURCES} 个插件 id")
    ids = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"market.json 的 sources 须为 1 到 {MAX_SOURCES} 个插件 id")
        if item.strip() in ids:
            raise ValueError(f"market.json 的 sources 重复：{item.strip()}")
        ids.append(item.strip())
    return tuple(ids)


def source_chain(root=None):
    """The validated source ids this workspace would use; ``None`` for the default chain."""
    _, _, _, sources = _settings(root, strict=True)
    return _sources(sources)


def _stamp(root):
    """Cheap change detector for ``market.json``; ``None`` when the file is absent."""
    if not root:
        return None
    try:
        info = (Path(root) / "market.json").stat()
    except FileNotFoundError:
        return None
    except OSError:
        return ("unreadable",)
    return (info.st_mtime_ns, info.st_size, info.st_ino, info.st_ctime_ns)


class MarketFeed:
    """One validated snapshot shared by every browser tab, refreshed on demand."""

    def __init__(self, root=None, fetchers=None, candles=None, timeout=TIMEOUT_SECONDS, clock=time.time):
        self.root = root
        self.timeout = timeout
        self.clock = clock
        self._custom = fetchers is not None or candles is not None
        self._applied = _stamp(root)
        self._rejected = None
        self.reload_problem = ""
        self._lock = threading.Lock()
        self._apply(fetchers, candles)

    def _apply(self, fetchers=None, candles=None):
        """Build the chain from the current file; a bad config raises at construction."""
        instruments, refresh, enabled, raw = _settings(self.root, strict=True)
        sources = _sources(raw)
        # Defaults come from the declared plugin table. A source whose optional
        # extra is missing raises here instead of quietly shortening the chain.
        if fetchers is None or candles is None:
            from ..plugins.registry import BUILTIN, market_candles, market_fetchers
        if fetchers is None:
            fetchers = market_fetchers(sources)
        chart_source = None
        if candles is None:
            candles = market_candles(sources)
            chart_source = next((a.manifest.label for a in BUILTIN.select("market_source")
                                 if getattr(a, "candles", None) == candles), None)
        # Do not partially publish a rejected configuration or let either
        # cache outlive the selected instruments, source chain or data kind.
        self.instruments, self.refresh_seconds, self.enabled = instruments, refresh, enabled
        self.sources, self.fetchers = sources, tuple(fetchers) if enabled else ()
        self.candles, self.chart_source = candles, chart_source
        self._blocked = False
        self._clear()

    def _clear(self):
        self._snapshot, self._retrieved = None, 0.0
        self._stale = False
        self._candles, self._candles_symbol, self._candles_at = (), "", 0.0
        self._candles_failed_at, self._candles_demo = 0.0, None

    def sync_config(self):
        """Apply a changed ``market.json``. Startup is strict, a live edit is not.

        A rejected file keeps the previous chain and leaves a reason behind; it is
        never replaced by a different provider the operator did not ask for.
        """
        if self._custom:
            return False
        stamp = _stamp(self.root)
        # A missing file is a real configuration (the default chain). Compare
        # only with the latest attempt so reverting a rejected edit unblocks it.
        if stamp == (self._rejected if self._rejected is not None else self._applied):
            return False
        try:
            self._apply()
        except (PluginError, ValueError) as exc:
            self._rejected = stamp
            # A bad source selection must never negate an explicit disable.
            try:
                self._blocked = not _settings(self.root, strict=True)[2]
            except ValueError:
                self._blocked = True
            if self._blocked:
                self._clear()
            action = "暂停行情请求" if self._blocked else "继续使用上一组行情源"
            self.reload_problem = f"新的 market.json 未被采用：{exc}；{action}"
            return False
        self._applied, self._rejected, self.reload_problem = stamp, None, ""
        return True

    def _ttl(self, now):
        local = datetime.fromtimestamp(now, SHANGHAI)
        minutes = local.hour * 60 + local.minute
        return ACTIVE_TTL if local.weekday() < 5 and 9 * 60 + 10 <= minutes < 15 * 60 + 10 else IDLE_TTL

    def _series(self, symbol, now, demo):
        if self._candles_demo is not demo or now < self._candles_at:
            self._candles, self._candles_failed_at = (), 0.0
            self._candles_demo = demo
        if self._candles and self._candles_symbol == symbol and now - self._candles_at < CANDLE_SECONDS:
            return list(self._candles)
        if self._candles_failed_at and 0 <= now - self._candles_failed_at < 60:
            return list(self._candles) if self._candles_symbol == symbol else []
        try:
            today = datetime.fromtimestamp(now, SHANGHAI).date().isoformat()
            candles = []
            adjustments = set()
            for row in self.candles(symbol, self.timeout):
                if (row.get("symbol", symbol) != symbol or row.get("synthetic", False) is not demo
                        or row["at"] > today or len(candles) >= MAX_POINTS):
                    raise MarketError("K 线的日期、标的或合成标记不适用")
                item = _candle(row["at"], row["open"], row["close"], row["high"], row["low"],
                               row["volume"], candles[-1]["at"] if candles else "")
                adjustments.add(row.get("adjustment"))
                if len(adjustments) > 1 or row.get("adjustment") not in (None, "none", "qfq", "hfq"):
                    raise MarketError("K 线复权口径不一致")
                if row.get("adjustment"):
                    item["adjustment"] = row["adjustment"]
                candles.append(item)
        except Exception:
            self._candles_failed_at = now
            return list(self._candles) if self._candles_symbol == symbol else []
        self._candles, self._candles_symbol, self._candles_at = tuple(candles), symbol, self.clock()
        self._candles_failed_at = 0.0
        return candles

    def _quotes(self, rows):
        if not rows or len(rows) != len(self.instruments):
            raise MarketError("行情标的数量与配置不符")
        demo = rows[0].get("synthetic", False)
        now = self.clock()
        quotes = []
        for (symbol, label), row in zip(self.instruments, rows, strict=True):
            at = row["at"]
            if (row["symbol"] != symbol or type(demo) is not bool or row.get("synthetic", False) is not demo
                    or not isinstance(at, datetime) or at.utcoffset() is None or at.timestamp() > now):
                raise MarketError("行情标的、时间或合成标记不一致")
            quotes.append({"symbol": symbol, "name": str(row.get("name") or label or symbol)[:60],
                           "last": _number(row["last"], "最新价", 0.0001, 1e9),
                           "change_pct": _number(row["change_pct"], "涨跌幅", -100, 100),
                           "observed_at": at.astimezone(SHANGHAI).isoformat()})
        return quotes, demo, datetime.fromtimestamp(now, SHANGHAI).isoformat()

    def _fetch(self, now):
        for index, (name, fetcher) in enumerate(self.fetchers):
            if self.sync_config() or self._blocked:
                raise MarketError("行情配置已变更")
            try:
                quotes, demo, collected = self._quotes(fetcher(self.instruments, self.timeout))
                source, fallback = name, index > 0
                break
            except Exception:
                continue
        else:
            raise MarketError("所有行情源均不可用")
        if self.sync_config() or self._blocked:
            raise MarketError("行情配置已变更")
        candles = self._series(quotes[0]["symbol"], now, demo)
        if self.sync_config() or self._blocked:
            raise MarketError("行情配置已变更")
        times = [quote["observed_at"] for quote in quotes]
        return {"demo": demo, "source": source, "fallback": fallback, "timezone": "Asia/Shanghai",
                "quotes": quotes, "as_of": max(times), "oldest_at": min(times), "collected_at": collected,
                "history_source": self.chart_source if candles else None,
                "history_stale": bool(candles and self._candles_failed_at),
                "history_collected_at": datetime.fromtimestamp(self._candles_at, SHANGHAI).isoformat() if candles else None,
                "history": [{"at": candle["at"], "value": candle["close"]} for candle in candles],
                "candles": candles}

    def _decorate(self, now):
        snapshot = dict(self._snapshot)
        for field in ("quotes", "history", "candles"):
            snapshot[field] = [dict(row) for row in snapshot[field]]
        age = now - datetime.fromisoformat(snapshot["oldest_at"]).timestamp()
        snapshot["session"] = "live" if age <= LIVE_SECONDS else "delayed"
        body = {"status": "stale" if self._stale else snapshot["session"],
                "snapshot": snapshot, "refresh_seconds": self.refresh_seconds}
        detail = "行情源暂时不可用，保留上一份快照" if self._stale else ""
        detail = "；".join(filter(None, (detail, self.reload_problem)))
        if detail:
            body["detail"] = detail
        return body

    def payload(self, force=False):
        """Return ``{status, snapshot, refresh_seconds}``; never raises for provider failures."""
        with self._lock:
            self.sync_config()
            now = self.clock()
            if self._snapshot and (now < self._retrieved or datetime.fromisoformat(self._snapshot["as_of"]).timestamp() > now):
                self._clear()
            if self._snapshot is not None and not force and now - self._retrieved < self._ttl(now):
                return self._decorate(now)
            try:
                self._snapshot, self._retrieved = self._fetch(now), now
                self._stale = False
            except Exception:
                self.sync_config()
                if self._snapshot is None:
                    return {"status": "unavailable", "snapshot": None, "refresh_seconds": self.refresh_seconds,
                            "detail": self.reload_problem or "行情源不可用，尚未取得实时报价"}
                self._stale = True
            return self._decorate(now)
