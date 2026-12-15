"""One explicitly assigned, parent-mediated read per local role. Never grant tools to A2A peers."""

from ..agent_service.contracts import ServiceError
from . import analysis_tools
from .execution import DEFAULT_EFFORT, envelope
from .modes import STANDARD
from .workflow_tools import check_forecast_facts


def freeze(engine, settings, request):
    plan = request["role_tools"]
    selected = request.get("_installed_tools", {})
    level = request["reasoning_effort"] or settings.get("default_reasoning_effort", DEFAULT_EFFORT)
    limits = envelope(level, settings["limits"])
    if (request["_mode"] != STANDARD or request.get("_expert", {}).get("id") != "general"
            or request["complexity"] == "simple" or request["depth"] >= limits["max_depth"]
            or len(plan) > limits["max_subagents"]):
        raise ServiceError("INVALID_INPUT", "工具分工需要通用分析、可委派的推理强度和足够的角色额度")
    if len(set(plan.values())) != len(plan):
        raise ServiceError("INVALID_INPUT", "同一工具本轮只能分配给一个角色")
    models = {}
    for role, binding in plan.items():
        conf = settings["agents"][role]
        if (binding not in selected or binding in analysis_tools.BUILTINS or binding not in conf["tools"]
                or conf["endpoint_id"] or binding not in settings["agents"]["main"]["tools"]):
            raise ServiceError("PERMISSION_DENIED", "角色分工仅可使用本轮选中并分别授权的本机只读 MCP 工具")
        if conf.get("max_calls") == 1 or limits["max_calls"] == 1:
            raise ServiceError("INVALID_INPUT", "分派工具的角色至少需要两次调用额度，分别用于补查和分析")
        mid = conf["model_id"] or settings["default_model_id"]
        if not mid:
            raise ServiceError("MODEL_REQUIRED", "请先配置角色模型或默认模型")
        profile = engine.models.profile(mid, settings, "analysis")
        models[role] = {"id": mid, "config_revision": profile.get("config_revision")}
    request["_role_models"] = models


def check(engine, request, role, budget):
    budget.check()
    binding = request["role_tools"][role]
    with engine.store.lock:
        analysis_tools.require_current(engine.store, request, binding)
        settings = engine.store.settings()
        conf = settings["agents"][role]
        if conf["endpoint_id"] or binding not in conf["tools"]:
            raise ServiceError("PERMISSION_DENIED", "当前角色的工具授权已失效")
        mid = conf["model_id"] or request.get("model_id") or settings["default_model_id"]
        admission = request["_role_models"][role]
        if mid != admission["id"]:
            raise ServiceError("MODEL_PROFILE_CHANGED", "本轮角色模型已切换")
        engine.models.profile(mid, {**settings, "_model_admission": admission}, "analysis")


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
        check(engine, request, role, budget)
        # A read that cannot be followed by an analysis has no usable result.
        if budget.parent.limits["max_calls"] - budget.parent.calls < 2:
            raise ServiceError("BUDGET_EXHAUSTED", "剩余任务额度不足以补查并分析")
        try:
            with progress.tool(role, "角色补查只读事实", charge_to=budget, tool=binding,
                               provider=sid, transport="mcp", attempt=attempt) as counts:
                raw = await engine.mcp.call(sid, name, arguments, role_tools=[binding], before_call=dispatch, check_contract=verify)
                check(engine, request, role, budget)
                facts, _, synthetic = analysis_tools.checked_facts(raw, arguments, prediction)
                if request.get("evaluation_definition"):
                    check_forecast_facts({"request": request, "facts": facts})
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
    item = {"binding": binding, **receipt}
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
