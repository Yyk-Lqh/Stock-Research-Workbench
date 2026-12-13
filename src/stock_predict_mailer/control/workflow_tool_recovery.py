"""Bounded, opt-in recovery for read-only workflow tools."""
import asyncio
import time

from ..agent_service.contracts import ServiceError
from . import workflow_paths, workflow_stock

TRANSIENT = {"CALL_TIMEOUT", "MCP_UNAVAILABLE"}
ROUTABLE = TRANSIENT | {"TOOL_FAILED"}


def validate(config, key, error):
    rule = config["recovery"]
    if not isinstance(rule, dict) or not rule or rule.keys() - {"timeout", "retries", "interval_ms", "empty", "error", "path"}:
        error(key, "工具恢复配置无效", field="recovery")
    for name in ("empty", "error"):
        if name in rule and type(rule[name]) is not bool:
            error(key, "请确认工具出口设置", field="recovery")
    for name, label, low, high in (("timeout", "单次超时（秒）", 1, 60), ("retries", "重试次数", 0, 2),
                                    ("interval_ms", "重试间隔（毫秒）", 0, 5000)):
        if name in rule and (type(rule[name]) is not int or not low <= rule[name] <= high):
            error(key, f"{label}须为 {low} 至 {high} 的整数", field="recovery")
    if "interval_ms" in rule and not rule.get("retries"):
        error(key, "启用重试后才能设置间隔", field="recovery")
    if config.get("binding") == workflow_stock.TOOL and {"timeout", "retries", "interval_ms"} & rule.keys():
        error(key, "行情工具沿用行情源超时和重试策略", field="recovery")
    if "path" in rule:
        if not rule.get("empty"):
            error(key, "检测字段需要启用空结果出口", field="recovery")
        try:
            parts = workflow_paths.parse(rule["path"])
        except ValueError as exc:
            error(key, str(exc), field="recovery")
        if isinstance(parts[0], int):
            error(key, "从工具返回对象的字段名开始填写", field="recovery")


def outputs(config):
    rule = config.get("recovery")
    return {port: "object" for port in ("empty", "error") if isinstance(rule, dict) and rule.get(port) is True}


def classify(result, config):
    rule = config["recovery"]
    if config["binding"] == workflow_stock.TOOL:
        if result.get("status") == "unavailable" and rule.get("empty"):
            return "empty", "MARKET_UNAVAILABLE"
        if result.get("status") == "invalid_symbol":
            return ("error", "INVALID_SYMBOL") if rule.get("error") else ("value", "")
    if rule.get("empty"):
        try:
            value = workflow_paths.read(result, rule["path"]) if "path" in rule else result
        except ValueError:
            raise ServiceError("WORKFLOW_VALUE", "工具空结果检测路径的容器类型不匹配") from None
        if value is workflow_paths.MISSING or value is None or (isinstance(value, (str, list, dict)) and not value):
            return "empty", "TOOL_EMPTY"
    return "value", ""


async def pause(budget, milliseconds):
    until = time.monotonic() + milliseconds / 1000
    while True:
        budget.check()
        remaining = until - time.monotonic()
        if remaining <= 0:
            return
        await asyncio.sleep(min(remaining, 0.1))


async def execute(config, budget, key, invoke):
    rule = config["recovery"]
    for attempt in range(1, rule.get("retries", 0) + 2):
        budget.check()
        try:
            timeout = rule.get("timeout")
            if timeout is not None:
                timeout = min(timeout, max(0, budget.deadline - time.monotonic()))
            result = await invoke(attempt=attempt, timeout=timeout)
        except ServiceError as exc:
            budget.check()
            code = exc.code
            if code in TRANSIENT and attempt <= rule.get("retries", 0):
                interval = rule.get("interval_ms", 500)
                budget.progress.emit("workflow_tool_recovery", step=key, attempt=attempt, selected="retry",
                                     code=code, interval_ms=interval)
                await pause(budget, interval)
                continue
            if code not in ROUTABLE:
                raise
            if not rule.get("error"):
                budget.progress.emit("workflow_tool_recovery", step=key, attempt=attempt, selected="stop", code=code)
                raise
            port = "error"
        else:
            budget.check()
            port, code = classify(result, config)
        budget.progress.emit("workflow_tool_recovery", step=key, attempt=attempt, selected=port, code=code)
        if port == "value":
            return {"value": result}, port
        return {port: {"code": code, "attempts": attempt}}, port
