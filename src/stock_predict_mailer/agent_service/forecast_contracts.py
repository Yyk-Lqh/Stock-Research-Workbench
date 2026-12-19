"""Predeclared forecast targets and strictly matched, point-in-time observations."""
import re
from datetime import date, time, timedelta, timezone
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..market_symbols import canonical_symbol, is_a_share
from .contracts import FieldError, ServiceError, decode, fail, instant, keys, number, prediction, string, utcnow
from .input_evidence import canonical, fingerprint

MARKET_PREFIX = "授权日线核对 · "


def daily_source(provider, symbol, day):
    return f"{MARKET_PREFIX}{string(provider)[:200]} · {symbol} · {day} · 不复权"


def check_market_evidence(evidence, actual, evaluated_at):
    """Recheck the original lookup without network access or a live authorization."""
    keys(evidence, ("source_id", "provider", "fallback", "queried_at", "collected_at"))
    provider = string(evidence["provider"])
    target = instant(actual["observed_at"]).astimezone(timezone(timedelta(hours=8)))
    symbol = canonical_symbol(actual["subject"])
    if (not is_a_share(symbol) or target.weekday() >= 5 or target.time() != time(15)
            or actual["metric"] != "close_unadjusted" or actual["unit"] != "CNY"
            or not isinstance(evidence["source_id"], str) or not re.fullmatch(r"market_[a-z0-9_]{1,64}", evidence["source_id"])
            or provider != evidence["provider"] or len(provider) > 200
            or type(evidence["fallback"]) is not bool
            or daily_source(provider, symbol, target.date()) != actual["source"]):
        fail("行情核对记录与观测来源或口径不一致")
    queried, collected = instant(evidence["queried_at"]), instant(evidence["collected_at"])
    if not instant(actual["available_at"]) <= queried <= collected <= evaluated_at:
        fail("行情可用、查询、采集和保存时间顺序不一致")


def forecast_id(p):
    return fingerprint({k: p[k] for k in ("prediction_id", "subject", "model_version")})


def registration(raw):
    """Validate a self-contained receipt at its registration time, without I/O."""
    value = decode(canonical(raw))
    keys(value, ("schema_version", "forecast_id", "registered_at", "prediction", "definition", "content_id", "integrity_id"))
    at = instant(value["registered_at"])
    p = prediction(value["prediction"], now=at)
    d = definition(value["definition"], p, at)
    if (value["schema_version"] != "1" or value["forecast_id"] != forecast_id(p)
            or fingerprint(value["prediction"]) != fingerprint(p)
            or value["content_id"] != fingerprint({"prediction": p, "definition": d})
            or value["integrity_id"] != fingerprint({k: v for k, v in value.items() if k != "integrity_id"})):
        fail("预测注册记录的内容或摘要无效")
    return value


def binding(raw, predicted):
    """Reconstruct the archived prediction using the report's exact input."""
    keys(raw, ("schema_version", "forecast_id", "registered_at", "definition", "content_id", "integrity_id"))
    record = registration({**raw, "prediction": predicted})
    if instant(record["registered_at"]) > utcnow():
        fail("报告不能引用未来的注册记录")
    return {k: v for k, v in record.items() if k != "prediction"}


def definition(raw, predicted, registered_at):
    keys(raw, ("schema_version", "target_at", "timezone", "metric", "unit", "reference", "flat_tolerance"), ("calendar",))
    if raw["schema_version"] != "1":
        fail("评价定义版本无效")

    def invalid(path, message):
        raise FieldError("evaluation_definition." + path, message)

    def read(path, validate, value):
        try:
            return validate(value)
        except ServiceError as exc:
            if exc.code != "INVALID_INPUT":
                raise
            invalid(path, exc.message)

    d = dict(raw)
    for field in ("metric", "unit", "timezone"):
        d[field] = read(field, string, raw[field])
    try:
        zone = ZoneInfo(d["timezone"])
    except (ZoneInfoNotFoundError, ValueError, OSError):
        invalid("timezone", "评价定义需要有效的 IANA 时区，如 Asia/Shanghai")
    target = read("target_at", instant, d["target_at"])
    generated = instant(predicted["generated_at"])
    if target <= registered_at or target <= generated:
        invalid("target_at", "目标时点须晚于注册与预测生成时点")
    d["target_at"] = target.isoformat()
    d["flat_tolerance"] = read("flat_tolerance", number, d["flat_tolerance"])
    if d["flat_tolerance"] < 0:
        invalid("flat_tolerance", "平盘阈值不能为负")
    if "value" in predicted and predicted["value_unit"] != d["unit"]:
        invalid("unit", "数值预测与评价定义的单位不同")
    keys(d["reference"], ("value", "observed_at", "available_at", "source", "synthetic"))
    r = dict(d["reference"])
    r["value"] = read("reference.value", number, r["value"])
    r["source"] = read("reference.source", string, r["source"])
    observed = read("reference.observed_at", instant, r["observed_at"])
    available = read("reference.available_at", instant, r["available_at"])
    if available > generated:
        invalid("reference.available_at", "基准可用时间不能晚于预测生成时间")
    if observed > available:
        invalid("reference.observed_at", "基准观测时间不能晚于基准可用时间")
    if type(r["synthetic"]) is not bool or r["synthetic"] != predicted["synthetic"]:
        fail("基准与预测的合成标记不一致")
    r.update(observed_at=observed.isoformat(), available_at=available.isoformat())
    d["reference"] = r
    h = predicted["horizon"]
    if h["unit"] != "trading_days" and "calendar" in d:
        raise FieldError("prediction.horizon.unit", "非交易日周期不接受交易日清单")
    if h["unit"] == "hours":
        if target != generated + timedelta(hours=h["value"]):
            invalid("target_at", "小时目标必须精确匹配预测周期")
        return d

    try:
        target_date = target.astimezone(zone).date()
        start_date = generated.astimezone(zone).date()
    except OverflowError:
        invalid("target_at", "目标时点超出所选时区支持的日期范围")
    if h["unit"] == "calendar_days":
        if (target_date - start_date).days != h["value"]:
            invalid("target_at", "目标日期与所声明时区的自然日周期不匹配")
    else:
        calendar = d.get("calendar")
        if not isinstance(calendar, dict):
            invalid("calendar.source", "交易日周期需要日历来源和后续交易日清单")
        keys(calendar, ("source", "sessions"))
        source = read("calendar.source", string, calendar["source"])
        sessions = calendar["sessions"]
        if not isinstance(sessions, list) or len(sessions) != h["value"]:
            invalid("calendar.sessions", "必须声明与预测周期等长的后续交易日清单")
        previous = start_date
        for i, text in enumerate(sessions, 1):
            try:
                day = date.fromisoformat(text)
                if day.isoformat() != text:
                    raise ValueError()
            except (ValueError, TypeError):
                invalid("calendar.sessions", f"第 {i} 个交易日须为有效日期，格式为 YYYY-MM-DD")
            if day <= previous:
                invalid("calendar.sessions", f"第 {i} 个交易日须晚于预测生成日及前一个交易日")
            previous = day
        if target_date != previous:
            invalid("target_at", "所选时区的目标日须与最后一个交易日一致")
        d["calendar"] = {"source": source, "sessions": list(sessions)}
    return d


def observation(raw, record):
    keys(raw, ("schema_version", "subject", "metric", "unit", "value", "observed_at", "available_at", "source", "synthetic"))
    p, d = record["prediction"], record["definition"]
    result = dict(raw)
    for field in ("subject", "metric", "unit", "source"):
        result[field] = string(result[field])
    if (result["schema_version"] != "1" or result["subject"] != p["subject"] or result["metric"] != d["metric"]
            or result["unit"] != d["unit"] or type(result["synthetic"]) is not bool or result["synthetic"] != p["synthetic"]):
        fail("观测版本、对象、指标、单位或合成标记不匹配")
    result["value"] = number(result["value"])
    observed, available = instant(result["observed_at"]), instant(result["available_at"])
    if observed != instant(d["target_at"]) or available < observed:
        fail("观测必须精确匹配事前目标时点，且可用时间不早于观测")
    result.update(observed_at=observed.isoformat(), available_at=available.isoformat())
    return result


def score(record, actual):
    p, d = record["prediction"], record["definition"]
    # Compare the declared decimal values, so 0.4-0.1 at tolerance 0.3 stays
    # flat instead of moving up because of a binary floating-point residue.
    with localcontext() as context:
        context.prec = 1024
        change_decimal = Decimal(str(actual["value"])) - Decimal(str(d["reference"]["value"]))
        threshold = Decimal(str(d["flat_tolerance"]))
        realized = "up" if change_decimal > threshold else "down" if change_decimal < -threshold else "flat"
        signed_error = Decimal(str(actual["value"])) - Decimal(str(p["value"])) if "value" in p else None
    change = number(float(change_decimal))
    result = {"unit": d["unit"], "change_from_reference": change, "realized_direction": realized,
              "direction_correct": realized == p["direction"] if "direction" in p else None}
    if "value" in p:
        result["signed_error"] = number(float(signed_error))
        result["absolute_error"] = abs(result["signed_error"])
    return result
