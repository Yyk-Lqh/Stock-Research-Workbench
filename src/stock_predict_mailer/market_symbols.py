"""Compare explicitly qualified securities without guessing a market for opaque IDs."""
from __future__ import annotations

import re

from .control.market_quality import is_a_share

_QUALIFIED = re.compile(r"(sh|sz|bj)\.?([0-9]{6})|([0-9]{6})\.(sh|sz|bj)", re.ASCII | re.IGNORECASE)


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
