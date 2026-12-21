"""DeepSeek Chat Completions rules for workflow nodes on the direct API only.

The model name is not a capability declaration on a proxy or another provider.
See https://api-docs.deepseek.com/guides/build_a_chatbot/#ignored-parameters
and https://api-docs.deepseek.com/guides/thinking_mode/ .
"""

from ..agent_service.contracts import FieldError

EXTENSIONS = ("enable_read_url", "safety_check", "enable_title")
FLASH = "deepseek-flash"
PRO = "deepseek-v4-pro"
SERVER_TOOLS = {"enable_search": "deepseek_web_search", "enable_read_url": "deepseek_read_url"}
SAMPLING = ("temperature", "top_p", "stop")
EFFORTS = ("none", "low", "high", "max")
ENDPOINTS = ("https://api.deepseek.com", "https://api.deepseek.com/v1")


def rules(profile):
    """Additional adapter declarations, never written to the user's model profile."""
    model = profile.get("model")
    if (profile.get("provider") != "openai_compatible" or model not in (FLASH, PRO)
            or (profile.get("base_url") or "").rstrip("/") not in ENDPOINTS):
        return None
    names = ["max_tokens", "temperature", "top_p", "stop", "enable_thinking", "reasoning_effort"]
    if model == FLASH:
        names.extend(("enable_search", *EXTENSIONS))
    return {"adapter": model, "parameters": names, "efforts": list(EFFORTS),
            "top_p_min": 0.95 if model == FLASH else 0}


def extended(params):
    return (any(params.get(key) for key in SERVER_TOOLS)
            or params.get("safety_check") == "high" or params.get("enable_title") is True)


def unsupported(name, message):
    raise FieldError("parameters." + name, message, code="PARAMETER_UNSUPPORTED")


def resolve(rule, settings, profile, params, overrides, *, force_tool=False):
    """Reject ignored node overrides. Omit inapplicable inherited defaults from receipts."""
    if "max_completion_tokens" in params:
        params["max_tokens"] = params.pop("max_completion_tokens")
    for name in ("presence_penalty", "frequency_penalty", "seed"):
        params.pop(name, None)
    # Explicit controls take precedence over the per-task effort mapping.
    task_effort = settings.get("reasoning_effort", settings.get("default_reasoning_effort"))
    mapped = profile.get("reasoning_effort_map", {}).get(task_effort)
    effort = params.get("reasoning_effort", mapped)
    effort = {"minimal": "low", "medium": "high", "xhigh": "high"}.get(effort, effort)
    if "enable_thinking" in overrides and "reasoning_effort" in overrides:
        if overrides["enable_thinking"] == (overrides["reasoning_effort"] == "none"):
            unsupported("reasoning_effort", "思考模式与强度不一致，请更改强度或关闭其覆盖")
    if "reasoning_effort" in overrides and "enable_thinking" not in overrides:
        params["enable_thinking"] = effort != "none"
    if force_tool:
        if overrides.get("enable_thinking") or overrides.get("reasoning_effort", "none") != "none":
            unsupported("enable_thinking", "指定提取工具时需要关闭思考模式")
        for name in SERVER_TOOLS:
            if params.get(name):
                unsupported(name, "指定提取工具时不能使用联网工具，请改为提示词提取")
        if params.get("safety_check") == "high":
            unsupported("safety_check", "指定提取工具时不支持高等级检查，请改为提示词提取")
        params["enable_thinking"] = False
    thinking = params.get("enable_thinking", effort != "none")
    if thinking and params.get("enable_search") and params.get("enable_read_url"):
        unsupported("enable_read_url", "思考模式下启用搜索时不会单独读取链接。请关闭思考模式或联网搜索")
    if not thinking or effort == "none":
        params["enable_thinking"] = thinking
        params.pop("reasoning_effort", None)
    elif effort:
        params["reasoning_effort"] = effort
    if extended(params):
        for name in SAMPLING:
            if name in overrides:
                unsupported(name, "联网工具、高等级安全检查或生成标题开启时，服务端接管采样与停止序列。请取消冲突的覆盖")
            params.pop(name, None)
        return
    if thinking:
        if "temperature" in overrides:
            unsupported("temperature", "思考模式下温度不生效，请关闭思考模式或取消温度覆盖")
        params.pop("temperature", None)
    flash = rule["adapter"] == FLASH
    if thinking != flash:
        if "top_p" in overrides:
            unsupported("top_p", "当前模式下 Top P 不生效，请切换思考模式或取消 Top P 覆盖")
        params.pop("top_p", None)
    elif "top_p" in params and (params["top_p"] <= 0 or flash and params["top_p"] < rule["top_p_min"]):
        if "top_p" in overrides:
            unsupported("top_p", "Flash 思考模式的 Top P 范围为 0.95 至 1" if flash else "Top P 必须大于 0 且不超过 1")
        params.pop("top_p")


def apply(payload):
    """Map workbench settings to native fields without replacing function definitions."""
    if "enable_thinking" in payload:
        payload["thinking"] = {"type": "enabled" if payload.pop("enable_thinking") else "disabled"}
    if "safety_check" in payload:
        payload["safety_check"] = {"level": payload["safety_check"]}
    if "enable_title" in payload:
        payload["title"] = {"enabled": payload.pop("enable_title")}
    tools = [{"type": name} for key, name in SERVER_TOOLS.items() if payload.pop(key, False)]
    if tools:
        payload["tools"] = [*payload.get("tools", ()), *tools]


def receipt(response, message, payload):
    """Expose the requested title and aggregate counts only, never raw server calls."""
    metadata = {}
    title = message.get("title")
    if payload.get("title", {}).get("enabled") and isinstance(title, str) and title.strip():
        metadata["generated_title"] = " ".join(title.split())[:120]
    usage = response.get("usage")
    counts = usage.get("server_tool_use") if isinstance(usage, dict) else None
    if isinstance(counts, dict) and any(tool.get("type") in SERVER_TOOLS.values() for tool in payload.get("tools", ())):
        safe = {key: counts[key] for key in ("tool_search", "tool_fetch", "tool_image_search")
                if type(counts.get(key)) is int and 0 <= counts[key] <= 1_000_000}
        if safe:
            metadata["server_tool_use"] = safe
    return metadata
