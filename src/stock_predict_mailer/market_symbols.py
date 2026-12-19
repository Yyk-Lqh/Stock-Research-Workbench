"""Compare explicitly qualified securities without guessing a market for opaque IDs."""
from __future__ import annotations

import re

# Keep the board segments from 数据面（大股池）/相对市场跌涨/验证/板块验证.py
# scoped to their exchange. This is a candidate filter, not a listing check.
A_SHARE_PREFIXES = {"SH": ("600", "601", "603", "605", "688"), "SZ": ("000", "001", "002", "003", "300", "301")}
_QUALIFIED = re.compile(r"(sh|sz|bj)\.?([0-9]{6})|([0-9]{6})\.(sh|sz|bj)", re.ASCII | re.IGNORECASE)


def canonical_symbol(value):
    if isinstance(value, str) and value.isascii():
        code = value.strip().upper()
        if match := re.fullmatch(r"(SH|SZ|BJ)([0-9]{6})", code):
            return f"{match[2]}.{match[1]}"
        if re.fullmatch(r"[0-9]{6}[.](SH|SZ|BJ)", code):
            return code
    return None


def is_a_share(symbol):
    ticker = canonical_symbol(symbol)
    return ticker is not None and ticker.startswith(A_SHARE_PREFIXES.get(ticker[-2:], ()))


def security_key(value: str) -> str:
    """Use one comparison key for SH600519, sh.600519 and 600519.SH.

    A bare 000001 can denote different instruments. Only callers explicitly
    reading a stock pool may infer the venue from the numeric prefix.
    """
    text = value.strip()
    match = _QUALIFIED.fullmatch(text)
    if not match:
        return text
    return f"{(match[1] or match[4]).lower()}.{match[2] or match[3]}"


def equity_candidate(value: str) -> bool:
    """Reuse the workbench board filter. No assertion about listing or trading status."""
    key = security_key(value)
    return len(key) == 9 and key[2] == "." and is_a_share(key[:2] + key[3:])
