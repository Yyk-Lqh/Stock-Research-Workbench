"""Validate one daily-price response without combining prices from different sources."""
from datetime import date, datetime, time, timezone

from ..agent_service import contracts
from ..agent_service.contracts import ServiceError, instant
from .market_feed import SHANGHAI
from .personal_watchlist import canonical_symbol

BASIS = {"none": "不复权", "qfq": "前复权", "hfq": "后复权", "unknown": "未确认复权口径"}
ADJUSTMENTS = {**{label: key for key, label in BASIS.items()}, **{key: key for key in BASIS},
               "unadjusted": "none", "forward": "qfq", "backward": "hfq"}
# Keep the board segments from 数据面（大股池）/相对市场跌涨/验证/板块验证.py
# scoped to their exchange. This is a candidate filter, not a listing check.
A_SHARE_PREFIXES = {"SH": ("600", "601", "603", "605", "688"), "SZ": ("000", "001", "002", "003", "300", "301")}


class QualityError(ValueError):
    """Only a fixed code, never raw provider data, may be put into a fallback receipt."""


def is_a_share(symbol):
    ticker = canonical_symbol(symbol)
    return ticker is not None and ticker.startswith(A_SHARE_PREFIXES.get(ticker[-2:], ()))


def receipt_source(result):
    return result["source"] + (" · 备用来源" if result.get("fallback") else "")


def for_prediction(result, prediction):
    """A displayable series may still lack evidence needed by a dated prediction.

    Keep price-only legacy samples usable exclusively in a simulated analysis.
    Do not issue a dated close fact without an actual availability declaration.
    """
    simulated = prediction["synthetic"]
    declared = result.get("synthetic")
    subject = canonical_symbol(prediction["subject"])
    cutoff = instant(prediction["generated_at"])
    if declared is not None and declared is not simulated:
        raise ServiceError("MARKET_KIND_MISMATCH", "行情与本轮预测的合成标记不一致")
    if not subject or ("symbol" in result and canonical_symbol(result["symbol"]) != subject):
        raise ServiceError("MARKET_SYMBOL_MISMATCH", "行情返回的证券与本轮标的不一致")
    if simulated and "quality" not in result and "observations" not in result:
        closes = [(day, price) for day, price in result.get("closes", ())
                  if instant(day + "T15:00:00+08:00") <= cutoff]
        if not closes or (result.get("available_at") and instant(result["available_at"]) > cutoff):
            raise ServiceError("MARKET_UNVERIFIED", "旧版演示日线缺少截止时点前的可用数据")
        return {**result, "closes": closes[-20:], "as_of": closes[-1][0],
                "synthetic": True, "warning": "MARKET_DEMO_ONLY"}
    points = result.get("observations")
    if (declared is None or "symbol" not in result or result.get("unit") != "CNY"
            or result.get("adjustment") != "none" or not points
            or result.get("quality", {}).get("issues") != [] or not result.get("collected_at")
            or any(not point.get("available_at") for point in points)):
        raise ServiceError("MARKET_UNVERIFIED", "行情缺少可核实的证券、单位、复权、合成标记或可用时间")
    if (any(not instant(point["observed_at"]) <= instant(point["available_at"]) <= cutoff for point in points)
            or result.get("closes") != [(point["at"], point["close"]) for point in points]
            or any(result.get(field) != points[-1][field] for field in ("observed_at", "available_at"))):
        raise ServiceError("MARKET_UNVERIFIED", "行情数据与可用时点不一致")
    # Preserve the ordinary context contract's one-day age bound. Never refresh
    # a stale fact by replacing its observation time with the request timestamp.
    if (contracts.utcnow() - instant(result["observed_at"])).total_seconds() > 86400:
        if not simulated:
            raise ServiceError("STALE_CONTEXT", "日线观测已超过本轮事实的时效限制")
        return {**result, "warning": "STALE_CONTEXT"}
    return result


def _adjustment(row, default, historical):
    declared = set()
    for key in ("adjustment", "basis", "price_basis"):
        if key in row:
            raw = row[key]
            if not isinstance(raw, str) or raw.strip().lower() not in ADJUSTMENTS:
                raise QualityError("invalid_adjustment")
            declared.add(ADJUSTMENTS[raw.strip().lower()])
    if len(declared) > 1:
        raise QualityError("conflicting_adjustment")
    adjustment = declared.pop() if declared else default
    # Today's corporate actions can rewrite an adjusted series seen at a past cutoff.
    if historical and adjustment in ("qfq", "hfq"):
        raise QualityError("adjusted_history")
    return adjustment


def _check_symbol(row, symbol, issues):
    exchange = symbol[-2:]
    if "code" in row and row["code"] != symbol[:6]:
        raise QualityError("symbol_mismatch")
    for field in ("exchange", "market"):
        if field in row and str(row[field]).upper() not in (exchange, "1" if exchange == "SH" else "0"):
            raise QualityError("symbol_mismatch")
    bound = "code" in row and ("exchange" in row or "market" in row)
    for field in ("symbol", "subject", "security_id"):
        if field not in row:
            continue
        raw = row[field]
        # Snapshot CSV also supports the sh.600519 spelling.
        if isinstance(raw, str) and len(raw) == 9 and raw[:3].lower() in ("sh.", "sz."):
            raw = raw[:2] + raw[3:]
        if canonical_symbol(raw) != symbol:
            raise QualityError("symbol_mismatch")
        bound = True
    if not bound:
        issues.add("symbol_unknown")
    if "instrument_type" in row and (row["instrument_type"] == "a_share") != is_a_share(symbol):
        raise QualityError("instrument_mismatch")


def _price(row, issues):
    for key in ("unit", "currency"):
        if key in row and (not isinstance(row[key], str) or row[key].strip().upper() not in ("CNY", "RMB", "人民币", "元")):
            raise QualityError("unit_mismatch")
    if "unit" not in row:
        issues.add("unit_unknown")
    close = row.get("close")
    opening = row.get("open", close)
    for value in (close, opening, row.get("high", close), row.get("low", close)):
        if type(value) not in (float, int) or not 0 < value <= 1e9:
            raise QualityError("invalid_price")
    if ("high" in row and row["high"] < max(opening, close)) or ("low" in row and row["low"] > min(opening, close)):
        raise QualityError("invalid_range")
    volume = row.get("volume", 0)
    if type(volume) not in (int, float) or not 0 <= volume <= 1e18:
        raise QualityError("invalid_volume")
    return close


def _time(value):
    try:
        return instant(value)
    except ServiceError:
        raise QualityError("invalid_time") from None


def project(rows, symbol, cutoff, last_closed, *, historical, default_adjustment):
    """Keep up to 20 distinct, eligible sessions. An absent availability is never imputed."""
    observations = {}
    issues, suspended = set(), set()
    flags, adjustments = set(), set()
    quality = {"excluded_future": 0, "excluded_unavailable": 0, "excluded_suspended": 0, "duplicate_rows": 0}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("at"), str):
            raise QualityError("invalid_row")
        stamp = row["at"]
        try:
            day = date.fromisoformat(stamp)
        except ValueError:
            raise QualityError("invalid_date") from None
        if day.isoformat() != stamp:
            raise QualityError("invalid_date")
        observed = datetime.combine(day, time(15), SHANGHAI).astimezone(timezone.utc)
        if day > last_closed or observed > cutoff:
            quality["excluded_future"] += 1
            continue
        if "observed_at" in row and _time(row["observed_at"]) != observed:
            raise QualityError("observation_mismatch")
        available = _time(row["available_at"]) if "available_at" in row else None
        if available is not None:
            if available < observed:
                raise QualityError("invalid_time")
            if available > cutoff:
                quality["excluded_unavailable"] += 1
                continue
        if type(row.get("suspended", False)) is not bool:
            raise QualityError("invalid_suspension")
        if row.get("suspended"):
            if stamp in observations:
                raise QualityError("conflicting_rows")
            suspended.add(stamp)
            quality["excluded_suspended"] += 1
            continue
        if stamp in suspended:
            raise QualityError("conflicting_rows")
        _check_symbol(row, symbol, issues)
        if "synthetic" in row and type(row["synthetic"]) is not bool:
            raise QualityError("invalid_synthetic")
        flags.add(row.get("synthetic"))
        adjustments.add(_adjustment(row, default_adjustment, historical))
        if len(flags) > 1 or len(adjustments) > 1:
            raise QualityError("mixed_series")
        if available is None:
            issues.add("availability_unknown")
        item = {"at": stamp, "close": _price(row, issues), "observed_at": observed.isoformat(),
                "available_at": available.isoformat() if available else None}
        if stamp in observations:
            if observations[stamp] != item:
                raise QualityError("conflicting_rows")
            quality["duplicate_rows"] += 1
        observations[stamp] = item

    if None in flags:
        issues.add("synthetic_unknown")
    if "unknown" in adjustments:
        issues.add("adjustment_unknown")
    quality["issues"] = sorted(issues)
    if len(observations) < 2:
        return {"status": "unavailable", "quality": quality}
    points = [observations[key] for key in sorted(observations)[-20:]]
    last = points[-1]
    adjustment = adjustments.pop()
    quality["lag_days"] = (last_closed - date.fromisoformat(last["at"])).days
    return {"status": "ok", "symbol": symbol, "synthetic": flags.pop(), "as_of": last["at"],
            "unit": None if "unit_unknown" in issues else "CNY",
            "adjustment": adjustment, "basis": BASIS[adjustment], "data_kind": "历史收盘",
            "observed_at": last["observed_at"], "available_at": last["available_at"],
            "closes": [(point["at"], point["close"]) for point in points], "observations": points, "quality": quality}
