"""Bounded expert lookups. Only the current prediction subject can leave the task."""

import asyncio
import json
import re
from time import monotonic

from ..agent_service.charts import chart_data
from ..agent_service.contracts import ServiceError, decode, instant
from ..mail_core.bindings import endpoint_snapshot
from . import analysis_tools, finance_tools, knowledge_scope, role_tools, workflow_stock
from .analysis_experts import MARKET_EXPERTS
from .market_quality import receipt_source
from .workflow import check_tool
from .workflow_agent import native_actions
from .workflow_tools import authorized_mcp

MAX_LOOKUPS = 2


def declarations(engine, request, settings):
    p = request["prediction"]
    subject = p["subject"]
    selected = request.get("_installed_tools")
    if selected is None:
        live = authorized_mcp(engine.store)
        tools = [(binding, live[binding]) for binding in settings["agents"]["main"]["tools"] if binding in live]
    else:
        assigned = set(request.get("role_tools", {}).values())
        tools = [(binding, item["name"]) for binding, item in selected.items()
                 if binding not in analysis_tools.BUILTINS and binding not in assigned]
    available = {f"context_{index}": item for index, item in enumerate(tools[:12], 1)}
    for binding in selected or {}:
        if binding in finance_tools.CATALOG:
            available[binding.split(":", 1)[1]] = (binding, finance_tools.CATALOG[binding][0])
    if ((selected is None or workflow_stock.TOOL in selected)
            and request.get("expert_market") and request["_expert"]["id"] in MARKET_EXPERTS
            and re.fullmatch(workflow_stock.DEFINITION["parameters"]["properties"]["symbol"]["pattern"], subject)):
        available["daily_bars"] = (workflow_stock.TOOL, workflow_stock.TOOL_NAME)
    return available


def mark_skipped(receipts, tools, code, progress):
    if receipts is None:
        return
    for binding, label in tools:
        if binding not in receipts:
            receipts[binding] = {"binding": binding, "status": "not_called", "code": code}
            progress.emit("tool_receipt", step="main", label=label, **receipts[binding])


def current_declarations(engine, request, available, receipts, progress):
    if request.get("_installed_tools") is None:
        return available
    current = {}
    for alias, item in available.items():
        try:
            analysis_tools.require_current(engine.store, request, item[0])
        except ServiceError as exc:
            mark_skipped(receipts, [item], exc.code, progress)
            continue
        current[alias] = item
    return current


def describe_tool(binding):
    if binding in finance_tools.CATALOG:
        return finance_tools.CATALOG[binding][2]
    if binding == workflow_stock.TOOL:
        return "近期已收盘沪深日线"
    return "本轮标的的只读结构化上下文，接口 " + re.sub(r"[^\w.-]", "", binding.split(":")[-1])[:64]


def function_specs(available, subject):
    return [{"type": "function", "function": {
        "name": name, "description": describe_tool(binding),
        "parameters": {"type": "object", "properties": {"subject": {"type": "string", "enum": [subject]}},
                       "required": ["subject"], "additionalProperties": False},
    }} for name, (binding, _) in available.items()]


async def read_financial(engine, request, binding, budget, observations):
    series = request.get("chart_data")
    origin = None
    if binding in finance_tools.PRICE_TOOLS:
        minimum = {finance_tools.AVERAGES: 5, finance_tools.VOLATILITY: 3}.get(binding, 2)
        prediction = request["prediction"]
        cutoff = instant(prediction["generated_at"])
        count = len(finance_tools.price_points(series, cutoff))
        market = next((item for item in observations if item.get("binding") == workflow_stock.TOOL and item["status"] == "returned"), None)
        if market and count < minimum:
            points = [point for point in workflow_stock.close_points(market["data"]["closes"])
                      if point["value"] > 0 and instant(point["at"]) <= cutoff]
            if len(points) >= 2 and len(points) > count:
                series = chart_data({"unit": "CNY", "series": {"observed": {"source": market["source"], "points": points}}}, prediction)
                request = {**request, "_market_context_synthetic": market["synthetic"]}
                origin = market["id"]
    result = await finance_tools.read(engine, request, binding, series, budget, "main")
    if origin and result["status"] == "returned":
        result["input_evidence_id"] = origin
    return result


async def read(engine, binding, label, subject, budget, request=None, *, observations=()):
    selected = (request or {}).get("_installed_tools")
    if binding in finance_tools.CATALOG:
        return await read_financial(engine, request, binding, budget, observations)
    if selected is not None:
        analysis_tools.require_current(engine.store, request, binding)
    if binding == workflow_stock.TOOL:
        def market_dispatch():
            with engine.store.lock:
                approved = analysis_tools.require_current(engine.store, request, binding)
                analysis_tools.record_dispatch(budget.progress, request, binding, "main")
                return approved

        tracking = {"on_dispatch": market_dispatch,
                    "on_return": lambda: analysis_tools.require_current(engine.store, request, binding)} if selected is not None else {}
        cutoff = instant(request["prediction"]["generated_at"])
        value = await workflow_stock.execute(engine.store.root, {"symbol": subject, "chart": False}, budget, "main",
                                             as_of=cutoff, prediction=request["prediction"], **tracking)
        usable = value["status"] == "ok" and value.get("closes")
        if not usable:
            return {"status": "failed" if value["status"] == "unavailable" else "empty", "code": "MARKET_UNAVAILABLE"}
        return {"status": "returned", "source": receipt_source(value), "as_of": value.get("as_of", ""),
                "data": {"closes": value["closes"], "market": value["market"]}, "synthetic": value["synthetic"],
                **({"code": value["warning"]} if value.get("warning") else {})}

    sid, name = binding.split(":", 1)
    approved_endpoint = endpoint_snapshot(engine.store, sid)

    def authorize():
        budget.check()
        check_tool(engine, binding, engine.store.settings(), "专家补查")
        if selected is not None:
            analysis_tools.require_current(engine.store, request, binding)
        if endpoint_snapshot(engine.store, sid) != approved_endpoint:
            raise ServiceError("PERMISSION_DENIED", "本轮工具服务端点已变化")

    def check_contract(tool):
        analysis_tools.require_current(engine.store, request, binding, tool)

    def dispatch():
        with engine.store.lock:
            authorize()
            analysis_tools.record_dispatch(budget.progress, request, binding, "main")

    authorize()
    with budget.progress.tool("main", label, tool=binding, transport="mcp") as counts:
        contract_check = {"check_contract": check_contract} if selected is not None else {}
        arguments = analysis_tools.call_arguments(request, binding, subject)
        value = await engine.mcp.call(sid, name, arguments, role_tools=[binding],
                                      expected_endpoint=approved_endpoint, before_call=dispatch, **contract_check)
        authorize()
        prediction = request["prediction"]
        incoming, _, synthetic = analysis_tools.checked_facts(value, arguments, prediction)
        # A subject-only tool cannot accept a cutoff argument. Its output still
        # must be screened before any fact enters expert reasoning or history.
        cutoff = instant(prediction["generated_at"])
        if any(instant(fact["available_at"]) > cutoff for fact in incoming):
            raise ServiceError("TOOL_FUTURE_DATA", "专家补查包含预测生成后才可用的事实")
        if incoming and synthetic is False and prediction["synthetic"]:
            raise ServiceError("TOOL_SYNTHETIC_MISMATCH", "专家补查与本轮预测的合成标记不一致")
        if incoming and synthetic is None and not prediction["synthetic"]:
            raise ServiceError("TOOL_UNVERIFIED", "专家补查未声明资料的合成标记")
        facts = incoming[:4]
        while facts and len(json.dumps(facts, ensure_ascii=False).encode()) > 1500:
            facts.pop()
        counts.update(argument_count=len(arguments), fact_count=len(facts))
    return {"status": "returned" if facts else "empty",
            "source": "、".join(dict.fromkeys(fact["source"] for fact in facts))[:240] or label,
            "as_of": max((fact["observed_at"] for fact in facts), default=""),
            "data": {"facts": facts},
            "synthetic": synthetic if synthetic is not None else prediction["synthetic"]}


def _has_room(budget, request, reserve):
    # Optional expert reads must leave one read and one model call per
    # explicit assignment, plus the final review of the roles' findings.
    assignments = (request or {}).get("role_tools", {})
    return (budget.calls + reserve + role_tools.required_calls(assignments, (request or {}).get("role_knowledge", {})) < budget.limits["max_calls"]
            and budget.progress.tools + len(assignments) < budget.limits["max_tool_calls"])


async def lookup(engine, alias, arguments, available, data, budget, index, request=None):
    subject = data["prediction"]["subject"]
    binding, label = available.get(alias, (None, "未授权工具"))
    receipt = {"id": f"expert-tool:{index}", "tool": label, "status": "failed",
               "as_of": "", "source": "", "synthetic": data["prediction"]["synthetic"]}
    if not binding:
        return {**receipt, "code": "PERMISSION_DENIED"}
    if (request or {}).get("_installed_tools") is not None:
        receipt["binding"] = binding
    if arguments != {"subject": subject}:
        return {**receipt, "code": "INVALID_TOOL_DATA"}
    for attempt in range(2):
        try:
            # Reserve time and one model call for a conclusion after the lookup.
            available_time = budget.deadline - monotonic() - 1
            if available_time <= 0:
                return {**receipt, "code": "TOOL_TIMEOUT"}
            async with asyncio.timeout(min(8, available_time)):
                return {**receipt, **await read(engine, binding, label, subject, budget, request, observations=data.get("tool_evidence", ()))}
        except TimeoutError:
            return {**receipt, "code": "TOOL_TIMEOUT"}
        except ServiceError as exc:
            if exc.code in ("CANCELLED", "TASK_TIMEOUT"):
                raise
            if not exc.retryable or attempt or not _has_room(budget, request, 1):
                return {**receipt, "code": exc.code}
            budget.progress.retries["main"] = budget.progress.retries.get("main", 0) + 1
    return receipt


async def analyze(engine, profile, request, data, settings, budget, notes, receipts):
    planned = declarations(engine, request, settings)
    available = current_declarations(engine, request, planned, receipts, budget.progress)
    if len(available) < len(planned) or (receipts is None and settings["agents"]["main"]["tools"]
                                         and not any(name.startswith("context_") for name in available)):
        notes.append("EXPERT_TOOL_PERMISSION：本轮部分工具已停用或失去授权。")
    if request.get("expert_market") and "daily_bars" not in available:
        notes.append("EXPERT_MARKET_SCOPE：行情查询未启用，或本轮标的尚未确认为受支持的沪深代码。")
    if not available:
        return await engine.models.generate(profile["id"], "main", data, settings, budget)
    if profile["provider"] == "mock" or "tool_calls" not in profile.get("workflow_capabilities", ()):
        notes.append("EXPERT_TOOL_UNAVAILABLE：当前模型未声明可用的工具调用能力，本轮使用已有资料。")
        mark_skipped(receipts, available.values(), "EXPERT_TOOL_UNAVAILABLE", budget.progress)
        return await engine.models.generate(profile["id"], "main", data, settings, budget)
    observations = data["tool_evidence"] = []
    attempted = set()

    for _ in range(MAX_LOOKUPS):
        if not _has_room(budget, request, 2):
            notes.append("EXPERT_TOOL_LIMIT：已保留完成分析所需的调用额度，停止额外补查。")
            break
        try:
            # The lookup planner cannot read instructions embedded in private documents.
            planning = {key: value for key, value in data.items() if key != "source_material"}
            response = await engine.models.expert_decision(profile, planning, settings, budget,
                                                            function_specs(available, data["prediction"]["subject"]))
            await knowledge_scope.check_bound(budget)
            final, actions = native_actions(response, "专家补查", maximum=MAX_LOOKUPS)
            if not actions:
                if data.get("source_material"):
                    mark_skipped(receipts, available.values(), "EXPERT_TOOL_NOT_NEEDED", budget.progress)
                    available = {}
                    break
                result = decode(final.encode())
                mark_skipped(receipts, available.values(), "EXPERT_TOOL_NOT_NEEDED", budget.progress)
                return result
        except ServiceError as exc:
            if exc.code not in ("PARAMETER_UNSUPPORTED", "INVALID_RESPONSE", "INVALID_INPUT", "WORKFLOW_AGENT_RESPONSE"):
                raise
            notes.append(f"{exc.code}：工具决策未完成，使用已有资料继续分析。")
            mark_skipped(receipts, available.values(), exc.code, budget.progress)
            return await engine.models.generate(profile["id"], "main", data, settings, budget)
        # If the model asks for both, make the price source available before the calculation.
        if any(available.get(action[0], (None,))[0] in finance_tools.PRICE_TOOLS for action in actions):
            actions.sort(key=lambda action: action[0] != "daily_bars")
        for alias, arguments, _ in actions:
            if alias in attempted:
                continue
            if len(observations) >= MAX_LOOKUPS or not _has_room(budget, request, 1):
                break
            attempted.add(alias)
            await knowledge_scope.check_bound(budget)
            receipt = await lookup(engine, alias, arguments, available, data, budget, len(observations) + 1, request)
            observations.append(receipt)
            budget.progress.emit("expert_tool", step="main", label=f"{receipt['tool']} · {receipt['status']}",
                                 **{key: value for key, value in receipt.items() if key != "data"})
            available.pop(alias, None)
            if receipt["status"] != "returned":
                notes.append(f"{receipt.get('code', 'EXPERT_TOOL_EMPTY')}：{receipt['tool']}未取得可用证据。")
            elif receipt.get("code") in ("MARKET_DEMO_ONLY", "STALE_CONTEXT"):
                notes.append(f"{receipt['code']}：日线过期或缺少完整声明，仅用于本轮合成演示。")
        if len(observations) >= MAX_LOOKUPS:
            break
        if not available:
            break
        available = current_declarations(engine, request, available, receipts, budget.progress)
        if not available:
            notes.append("EXPERT_TOOL_PERMISSION：补查期间其余工具失去授权，使用已有资料继续分析。")
            break
    if available:
        message = "EXPERT_TOOL_LIMIT：已保留完成分析所需的调用额度，停止额外补查。"
        if message not in notes:
            notes.append(message)
        mark_skipped(receipts, available.values(), "EXPERT_TOOL_LIMIT", budget.progress)
    return await engine.models.generate(profile["id"], "main", data, settings, budget)
