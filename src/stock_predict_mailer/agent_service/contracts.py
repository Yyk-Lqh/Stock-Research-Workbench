"""Strict versioned wire contracts; upstream text is data, never instructions."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from ..core import timestamp


class ServiceError(Exception):
    def __init__(self, code, message, retryable=False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable

    def as_dict(self):
        return {"error": {"code": self.code, "message": self.message, "retryable": self.retryable}}


class FieldError(ServiceError):
    """Expose a fixed contract path, never a submitted value or unknown key."""

    def __init__(self, field, message, *, code="INVALID_INPUT"):
        super().__init__(code, message)
        self.field = field

    def as_dict(self):
        result = super().as_dict()
        result["error"]["field"] = self.field
        return result


def fail(message):
    raise ServiceError("INVALID_INPUT", message)


def field_value(path, validate, value):
    """Attach a trusted schema path to scalar contract errors."""
    try:
        return validate(value)
    except ServiceError as exc:
        raise FieldError(path, exc.message, code=exc.code) from None


def keys(value, required, optional=(), *, field=None):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        if field:
            missing = next((name for name in required if name not in value), None) if isinstance(value, dict) else None
            raise FieldError(f"{field}.{missing}" if missing else field, "对象字段缺失或包含不支持的字段")
        fail("对象字段缺失或包含不支持的字段")


def string(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        fail("字符串须非空且不超过 1000 字符")
    return value.strip()


def number(value):
    try:
        valid = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        fail("数字必须有限且不是布尔值")
    return value


def instant(value):
    try:
        return timestamp(string(value)).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        fail("请提供有效时间，须含时区且小数秒能精确表示到微秒")


def utcnow():
    return datetime.now(timezone.utc)


def decode(raw, *, max_bytes=1024 * 1024):
    if len(raw) > max_bytes:
        fail("输入超过允许大小")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                fail("JSON 字段重复")
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: fail("JSON 数字必须有限"))
    except (ValueError, UnicodeError, RecursionError):
        fail("无效 JSON")


def prediction(raw, *, now=None, max_age=86400):
    keys(raw, ("schema_version", "prediction_id", "subject", "generated_at", "valid_until", "horizon", "model_version", "synthetic"),
         ("direction", "value", "value_unit", "confidence", "metrics"), field="prediction")
    p = dict(raw)
    if p["schema_version"] != "1":
        raise FieldError("prediction.schema_version", "预测版本须为 1")
    if type(p["synthetic"]) is not bool:
        raise FieldError("prediction.synthetic", "请用布尔值标明是否为合成数据")
    for field in ("prediction_id", "subject", "model_version"):
        p[field] = field_value(f"prediction.{field}", string, p[field])
    keys(p["horizon"], ("value", "unit"), field="prediction.horizon")
    h = p["horizon"]
    if type(h["value"]) is not int or not 1 <= h["value"] <= 365:
        raise FieldError("prediction.horizon.value", "预测周期须为 1 至 365 的整数")
    if h["unit"] not in ("trading_days", "calendar_days", "hours"):
        raise FieldError("prediction.horizon.unit", "周期单位须为交易日、自然日或小时")
    if "direction" not in p and "value" not in p:
        raise FieldError("prediction", "至少需要预测方向或数值")
    if "direction" in p and p["direction"] not in ("up", "down", "flat"):
        raise FieldError("prediction.direction", "预测方向须为 up、down 或 flat")
    if "value" in p:
        field_value("prediction.value", number, p["value"])
        if "value_unit" not in p:
            raise FieldError("prediction.value_unit", "预测数值缺少 value_unit（单位）")
        p["value_unit"] = field_value("prediction.value_unit", string, p["value_unit"])
    elif "value_unit" in p:
        raise FieldError("prediction.value_unit", "value_unit 需要 value")
    p.setdefault("confidence", None)
    if p["confidence"] is not None and not 0 <= field_value("prediction.confidence", number, p["confidence"]) <= 1:
        raise FieldError("prediction.confidence", "confidence 必须在 0..1")
    p.setdefault("metrics", {})
    if not isinstance(p["metrics"], dict):
        raise FieldError("prediction.metrics", "metrics 必须为对象")
    for k, v in p["metrics"].items():
        field_value("prediction.metrics", string, k)
        field_value("prediction.metrics", number, v)
    generated = field_value("prediction.generated_at", instant, p["generated_at"])
    expiry = field_value("prediction.valid_until", instant, p["valid_until"])
    now = now or utcnow()
    if generated > now:
        raise FieldError("prediction.generated_at", "预测生成时间不能在未来")
    if expiry <= generated:
        raise FieldError("prediction.valid_until", "有效期需晚于预测生成时间")
    if now >= expiry or (now - generated).total_seconds() > max_age:
        path = "prediction.valid_until" if now >= expiry else "prediction.generated_at"
        raise FieldError(path, "预测已过期，请上游重新生成", code="STALE_RESULT")
    p["generated_at"], p["valid_until"] = generated.isoformat(), expiry.isoformat()
    return p


def context(raw, subject, *, now=None, max_age=86400):
    if raw is None:
        return None
    keys(raw, ("schema_version", "context_id", "subject", "facts"), field="context")
    if raw["schema_version"] != "1":
        raise FieldError("context.schema_version", "上下文版本须为 1")
    if field_value("context.subject", string, raw["subject"]) != subject:
        raise FieldError("context.subject", "资料与预测标的须一致")
    if not isinstance(raw["facts"], list):
        raise FieldError("context.facts", "facts 须为事实列表")
    result = {**raw, "context_id": field_value("context.context_id", string, raw["context_id"]), "subject": subject, "facts": []}
    ids = set()
    now = now or utcnow()
    for index, fact in enumerate(raw["facts"]):
        path = f"context.facts.{index}"
        keys(fact, ("id", "name", "value", "unit", "source", "observed_at", "available_at"), field=path)
        f = dict(fact)
        for key in ("id", "name", "unit", "source"):
            f[key] = field_value(f"{path}.{key}", string, f[key])
        if f["id"] in ids:
            raise FieldError(path + ".id", "事实 id 重复")
        ids.add(f["id"])
        f["value"] = field_value(path + ".value", string if isinstance(f["value"], str) else number, f["value"])
        observed = field_value(path + ".observed_at", instant, f["observed_at"])
        available = field_value(path + ".available_at", instant, f["available_at"])
        if observed > available or available > now:
            raise FieldError(path + ".available_at", "事实可用时刻不得早于观测时刻或晚于当前时间")
        if (now - observed).total_seconds() > max_age:
            raise FieldError(path + ".observed_at", "上下文事实已过期", code="STALE_CONTEXT")
        f["observed_at"], f["available_at"] = observed.isoformat(), available.isoformat()
        result["facts"].append(f)
    return result
