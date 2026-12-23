"""One explicitly assigned, parent-mediated read per local role. Never grant tools to A2A peers."""

from ..agent_service.contracts import ServiceError
from . import analysis_tools
from .execution import DEFAULT_EFFORT, envelope
from .models import completion_reserve
from .modes import STANDARD


def required_calls(assignments, knowledge=()):
    """Reserve only explicit reads, one call per distinct local role and one final review."""
    roles = set(assignments) | set(knowledge)
    return len(assignments) + len(roles) + 1 if roles else 0


def freeze(engine, settings, request):
    plan = request["role_tools"]
    knowledge = request.get("role_knowledge", {})
    roles = dict.fromkeys([*plan, *knowledge])
    selected = request.get("_installed_tools", {})
    level = request["reasoning_effort"] or settings.get("default_reasoning_effort", DEFAULT_EFFORT)
    limits = envelope(level, settings["limits"])
    if (request["_mode"] != STANDARD or request["complexity"] == "simple" or request["depth"] >= limits["max_depth"]
            or len(roles) > limits["max_subagents"]):
        raise ServiceError("INVALID_INPUT", "普通模式分工需要自动或复杂任务、极高或 Ultra 推理强度和足够的角色额度")
    if len(set(plan.values())) != len(plan):
        raise ServiceError("INVALID_INPUT", "同一工具本轮只能分配给一个角色")
    models = {}
    for role in roles:
        conf = settings["agents"][role]
        binding = plan.get(role)
        if role in knowledge and (conf["endpoint_id"] or settings["agents"]["main"]["endpoint_id"]):
            raise ServiceError("PERMISSION_DENIED", "本轮知识资料仅可分配给使用本机模型配置的主 Agent 和角色")
        if binding is not None and (binding not in selected or binding in analysis_tools.BUILTINS or binding not in conf["tools"]
                                    or conf["endpoint_id"] or binding not in settings["agents"]["main"]["tools"]):
            raise ServiceError("PERMISSION_DENIED", "角色分工仅可使用本轮选中并分别授权的本机只读 MCP 工具")
        if binding is not None and (conf.get("max_calls") == 1 or limits["max_calls"] == 1):
            raise ServiceError("INVALID_INPUT", "分派工具的角色至少需要两次调用额度，分别用于补查和分析")
        mid = conf["model_id"] or settings["default_model_id"]
        if not mid:
            raise ServiceError("MODEL_REQUIRED", "请先配置角色模型或默认模型")
        profile = engine.models.profile(mid, settings, "analysis")
        models[role] = {"id": mid, "config_revision": profile.get("config_revision")}
    request["_role_models"] = models


def check(engine, request, role, budget):
    budget.check()
    binding = request["role_tools"].get(role)
    with engine.store.lock:
        if binding is not None:
            analysis_tools.require_current(engine.store, request, binding)
        settings = engine.store.settings()
        conf = settings["agents"][role]
        if conf["endpoint_id"] or (binding is not None and binding not in conf["tools"]):
            raise ServiceError("PERMISSION_DENIED", "当前角色的本机模型或工具授权已失效")
        mid = conf["model_id"] or request.get("model_id") or settings["default_model_id"]
        admission = request["_role_models"][role]
        if mid != admission["id"]:
            raise ServiceError("MODEL_PROFILE_CHANGED", "本轮角色模型已切换")
        return engine.models.profile(mid, {**settings, "_model_admission": admission}, "analysis")


async def fetch(engine, request, role, existing, budget):
    progress = budget.progress
    binding = request["role_tools"][role]
    sid, name = binding.split(":", 1)
    prediction = request["prediction"]
    arguments = analysis_tools.call_arguments(request, binding, prediction["subject"])

    def dispatch():
        with engine.store.lock:
            check(engine, request, role, budget)
            analysis_tools.record_dispatch(progress, request, binding, role)

    def verify(tool):
        analysis_tools.require_current(engine.store, request, binding, tool)

    for attempt in (1, 2):
        profile = check(engine, request, role, budget)
        if profile["provider"] != "mock":
            # Reject an unaffordable role before disclosing its subject. The
            # final reservation also accounts for the completed request body.
            params = profile["parameters"]
            tokens = params.get("max_tokens", params.get("max_completion_tokens"))
            budget.check_cost(completion_reserve(profile, 0, tokens))
        try:
            with budget.model_after_read(), progress.tool(
                role, "角色补查只读事实", charge_to=budget, tool=binding, provider=sid, transport="mcp", attempt=attempt,
            ) as counts:
                raw = await engine.mcp.call(sid, name, arguments, role_tools=[binding], before_call=dispatch, check_contract=verify)
                check(engine, request, role, budget)
                if not isinstance(raw, dict):
                    raise ServiceError("INVALID_TOOL_DATA", "角色补查结果须为结构化上下文")
                # Subject-only tools still have to respect the forecast cutoff.
                # Apply it locally without sending an undeclared input field.
                scope = {**arguments, "as_of": prediction["generated_at"]}
                facts, _, synthetic = analysis_tools.checked_facts(raw, scope, prediction)
                if facts and synthetic is None:
                    raise ServiceError("TOOL_UNVERIFIED", "角色补查缺少资料合成标记")
                if facts and (synthetic is not prediction["synthetic"] or raw.get("synthetic", synthetic) is not synthetic):
                    raise ServiceError("TOOL_SYNTHETIC_MISMATCH", "角色补查资料的合成标记不一致")
                if any(f["id"] == "prediction:" + prediction["prediction_id"] for f in facts):
                    raise ServiceError("INVALID_TOOL_DATA", "角色事实与预测的证据编号冲突")
                facts = _distinct(existing, facts)
                counts.update(argument_count=len(arguments), fact_count=len(facts))
                return facts, {"status": "returned" if facts else "empty", "synthetic": synthetic,
                               "as_of": max((f["observed_at"] for f in facts), default=""),
                               "evidence_ids": [f["id"] for f in facts]}
        except ServiceError as exc:
            if (attempt == 2 or not exc.retryable or exc.code not in ("CALL_TIMEOUT", "MCP_UNAVAILABLE")
                    or budget.max_calls - budget.calls < 2  # A successful retry still needs a model call.
                    or progress.tools >= progress.budget.limits["max_tool_calls"]):
                raise
            progress.retries[role] = 1


def _distinct(existing, incoming):
    known = {f["id"]: f for f in existing}
    if any(f["id"] in known and f != known[f["id"]] for f in incoming):
        raise ServiceError("INVALID_TOOL_DATA", "角色返回了同一编号但内容冲突的事实")
    return [f for f in incoming if f["id"] not in known]


def record(progress, request, receipts, role, receipt):
    binding = request["role_tools"][role]
    item = {"binding": binding, "role": role, **receipt}
    receipts[binding] = item
    progress.emit("tool_receipt", step=role, label=request["_installed_tools"][binding]["name"], **item)


def combine(engine, request, progress, facts, contributions, receipts):
    combined = list(facts)
    for role in request["role_tools"]:
        if role not in contributions:
            continue
        check(engine, request, role, progress.budget)
        incoming, _ = contributions[role]
        combined.extend(_distinct(combined, incoming))
    for role, (_, receipt) in contributions.items():
        record(progress, request, receipts, role, receipt)
    return combined
