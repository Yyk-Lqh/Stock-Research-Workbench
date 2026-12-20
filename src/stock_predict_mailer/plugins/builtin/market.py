"""Built-in quote relays, registered as data-source plugins.

These are seams, not relocations: HTTP, decoding and the "reject an implausible
quote" checks stay in ``control.market_feed``, which remains the single owner of
the display contract. A provider with its own parsing (AKShare, Tushare) would
implement ``quotes`` from scratch behind the same declaration.
"""
from __future__ import annotations

import json
import math
import re
import urllib.request
from datetime import date, timedelta

from ...control import market_feed
from ...naming import PROJECT_NAME
from ..contract import declare

BARS_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={symbol},day,{beg},{end},640,"
CHUNK_DAYS = 365
MAX_BODY = 2 * 1024 * 1024
USER_AGENT = f"Mozilla/5.0 (compatible; {PROJECT_NAME}/1)"


class TencentError(RuntimeError):
    """The quote relay returned rows that cannot enter a snapshot."""


def _get(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://gu.qq.com/"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise TencentError("日线响应超过 2 MiB")
    return body.decode("utf-8", "replace")


def parse_bars(text, symbol):
    """``data[symbol].day`` rows are ``[date, open, close, high, low, volume]``."""
    try:
        body = json.loads(text)
    except (ValueError, TypeError, RecursionError):
        raise TencentError("日线接口返回的不是 JSON") from None
    if not isinstance(body, dict) or str(body.get("code", 0)) != "0" or not isinstance(body.get("data"), dict):
        raise TencentError("日线接口未返回有效数据")
    node = body["data"].get(symbol)
    if not isinstance(node, dict) or not isinstance(node.get("day"), list):
        raise TencentError(f"{symbol} 没有返回日线")
    if node.get("symbol", symbol) != symbol:
        raise TencentError("日线标的与请求不一致")
    bars = []
    for item in node["day"]:
        if not isinstance(item, list) or len(item) < 6:
            raise TencentError("日线行格式无效")
        day = item[0]
        try:
            if date.fromisoformat(day).isoformat() != day or any(isinstance(value, bool) for value in item[1:6]):
                raise ValueError()
            open_, close, high, low, volume = map(float, item[1:6])
        except (TypeError, ValueError, OverflowError):
            raise TencentError("日线数值无效") from None
        if not all(math.isfinite(value) and 0 < value <= 1e9 for value in (open_, close, high, low)):
            raise TencentError("日线数值无效")
        if not math.isfinite(volume) or not 0 <= volume <= 1e18:
            raise TencentError("日线成交量无效")
        if low > min(open_, close) or high < max(open_, close) or low > high:
            raise TencentError("日线高低范围无效")
        bars.append({"at": day, "open": open_, "high": high, "low": low, "close": close, "volume": volume,
                     "symbol": symbol, "adjustment": "none"})
    return bars


class TencentSource:
    manifest = declare(id="market_tencent", kind="market_source", label="腾讯行情",
                       capabilities=("quotes", "candles", "bars"))

    @staticmethod
    def quotes(instruments, timeout):
        return market_feed.tencent_quotes(instruments, timeout)

    @staticmethod
    def candles(symbol, timeout):
        return market_feed.tencent_candles(symbol, timeout)

    @staticmethod
    def bars(symbol, start, end, timeout):
        """Unadjusted daily bars, requested in yearly chunks.

        The endpoint caps a response at 640 rows and would silently drop the
        older part of a longer window, so the window is split rather than
        trusting the server to return everything asked for.
        """
        if not isinstance(symbol, str) or not re.fullmatch(r"(sh|sz)[0-9]{6}", symbol):
            raise TencentError("不支持的日线标的代码")
        rows, cursor = [], start
        while cursor <= end:
            chunk = min(cursor + timedelta(days=CHUNK_DAYS - 1), end)
            url = BARS_URL.format(symbol=symbol, beg=cursor.isoformat(), end=chunk.isoformat())
            rows.extend(parse_bars(_get(url, timeout), symbol))
            cursor = chunk + timedelta(days=1)
        return rows


class SinaSource:
    manifest = declare(id="market_sina", kind="market_source", label="新浪行情",
                       capabilities=("quotes",))

    @staticmethod
    def quotes(instruments, timeout):
        return market_feed.sina_quotes(instruments, timeout)
