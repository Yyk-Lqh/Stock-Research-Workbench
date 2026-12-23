"""Read-only prediction checks and contract pins for professional workflow tools."""
import re
from math import hypot, sqrt
from zoneinfo import ZoneInfo

from ..agent_service.charts import backtest_pairs
from ..agent_service.contracts import FieldError, ServiceError, instant
from . import analysis_tools, finance_tools, market_context, workflow_stock
from .mcp_layer import public_schema
from .workflow_database import DEFAULTS, query

TOOL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}:[\w.-]{1,128}", re.ASCII)


def _prediction(engine, state):
    value = state["request"]["prediction"]
    return {key: value.get(key) for key in ("subject", "model_version", "horizon", "generated_at", "valid_until", "synthetic",
                                            "confidence")}, value["confidence"] is not None


def material_summary(state):
    """Summarize validated inputs without echoing raw observations or document text."""
    request = state["request"]
    p, facts = request["prediction"], state["facts"]
    data = state.get("series") or {}
    return {
        "subject": p["subject"], "model_version": p["model_version"], "horizon": p["horizon"],
        "synthetic": p["synthetic"], "generated_at": p["generated_at"], "valid_until": p["valid_until"],
        "facts": len(facts), "sources": len({item["source"] for item in facts}),
        "latest_available_at": max((item["available_at"] for item in facts), default=None),
        "unit": data.get("unit"), "series": {k: len(v["points"]) for k, v in data.get("series", {}).items()},
        "has_definition": request.get("evaluation_definition") is not None,
    }


def merge_series(current, extra):
    """Keep an input series intact. Count returned and actually adopted points separately."""
    if not extra:
        return current, {}
    existing = (current or {}).get("series", {})
    compatible = not current or current["unit"] == extra["unit"]
    usage = {}
    for name, row in extra["series"].items():
        reason = "unit_mismatch" if not compatible else "kept_input" if name in existing else "added"
        usage[name] = {"points": len(row["points"]), "status": reason}
    if not current or not compatible:
        return current or extra, usage
    return {**current, "series": {**extra["series"], **existing}}, usage


def chart_receipt(chart):
    return {"title": chart["title"], "unit": chart["unit"], "renderer": chart.get("renderer", "chart_line"),
            "series": {kind: {"source": row["source"], "points": len(row["points"]),
                              "first_at": row["points"][0]["at"], "last_at": row["points"][-1]["at"]}
                       for kind, row in chart["series"].items()}}


def report_summary(analysis, receipt):
    return {"analysis_id": analysis["analysis_id"], "report_renderer": analysis.get("report_renderer", "report_html"),
            "sections": {key: len(analysis.get(key, [])) for key in
                         ("facts", "inferences", "risks", "limitations", "recommendations", "charts")},
            **{k: receipt[k] for k in ("report_bytes", "report_text_bytes", "report_sha256") if k in receipt}}


def forecast_receipt(forecast):
    record = forecast["record"]
    definition = record["definition"]
    return {
        "forecast_id": record["forecast_id"], "forecast_record_id": record["integrity_id"],
        "created": forecast["created"], "registered_at": record["registered_at"],
        "generated_at": record["prediction"]["generated_at"], "model_version": record["prediction"]["model_version"],
        "target_at": definition["target_at"], "metric": definition["metric"], "unit": definition["unit"],
        "timezone": definition["timezone"], "reference_available_at": definition["reference"]["available_at"],
    }


def _facts(engine, state):
    facts = state["facts"]
    return {
        "count": len(facts),
        "sources": sorted({fact["source"] for fact in facts})[:20],
        "latest_observation": max((fact["observed_at"] for fact in facts), default=None),
    }, bool(facts)


def _series(engine, state):
    data = state["series"] or {}
    entries = [{
        "kind": kind, "source": item["source"], "points": len(item["points"]),
        "first_at": item["points"][0]["at"], "last_at": item["points"][-1]["at"],
    } for kind, item in data.get("series", {}).items()]
    return {"unit": data.get("unit"), "series": entries}, bool(entries)


def _history(engine, state):
    request = state["request"]
    result = query(engine.store, request, {**DEFAULTS, "query": "archived", "limit": 5},
                   archive_before=request["prediction"]["generated_at"])
    return result, bool(result["rows"])


def historical(graph):
    """Determine the evidence window before pruning the graph for debugging."""
    return any(node["data"].get("enabled", True) and node["data"].get("type") == "tool"
               and node["data"].get("config", {}).get("tool") == "forecast_performance"
               for node in graph["nodes"])


def knowledge_window(request, *, historical=False):
    from ..core import timestamp
    from .knowledge_scope import window

    definition = request.get("evaluation_definition")
    issued = instant(request["prediction"]["generated_at"])
    if definition:
        issued = issued.astimezone(ZoneInfo(definition["timezone"]))
    if run := request.get("_prediction_run"):
        # A historical score is generated now, but can use only the snapshot's authorized cutoff.
        issued = min(issued, timestamp(run["cutoff"]))
    options = request.get("knowledge_options", {})
    result = window(options, issued, prior_day_only=bool(definition or historical or run), prediction=True)
    if options.get("start_date", "") > result["as_of"]:
        raise ServiceError("INVALID_INPUT", "检索起始日期不能晚于预测资料截止日期")
    return result


def knowledge_context(result, evidence):
    fields = {key: result[key] for key in ("as_of", "cutoff_at", "prior_day_only", "prediction_cutoff_at") if key in result}
    return {**fields, "results": evidence}


def knowledge_note(window):
    if not window.get("prior_day_only"):
        return f"资料可用时间截至 {window['cutoff_at']}。"
    return f"资料可用时间截至 {window['cutoff_at']}。仅标注日期的资料须早于 {window['as_of']}。"


def check_forecast_facts(state, *, node=None):
    cutoff = instant(state["request"]["prediction"]["generated_at"])
    for index, fact in enumerate(state["facts"]):
        if instant(fact["available_at"]) > cutoff:
            message = "存在预测生成后才可用的事实，请核对资料的可用时间和预测时点"
            if node:
                from .workflow_values import error

                error(node, f"第 {index + 1} 条事实在预测生成后才可用，请核对可用时间和预测时点",
                      "FORECAST_FUTURE_DATA", field=f"context.facts.{index}.available_at")
            raise FieldError(f"context.facts.{index}.available_at", message, code="FORECAST_FUTURE_DATA")


def _performance(engine, state):
    check_forecast_facts(state)
    request = state["request"]
    stamp = request["prediction"]["generated_at"]
    views = finance_tools.archive_views(engine.store, request, instant(stamp))
    metrics, as_of, source = finance_tools.numeric_errors(views, request, "工作区预测归档", compare=True)
    series = (state["series"] or {}).get("series", {})
    pairs, error = backtest_pairs(series)
    facts = []

    def fact(key, name, value, unit, origin):
        facts.append({"id": "forecast_performance:" + key, "name": name, "value": value, "unit": unit,
                      "source": origin, "observed_at": stamp, "available_at": stamp})

    for key, name, value, unit in metrics:
        fact(key, name, value, unit, f"{source} · 评价截至 {as_of}")
    if pairs:
        origin = f"历史预测 {series['backtest']['source'][:200]} · 实际观测 {series['observed']['source'][:200]}"
        fact("pairs", "输入序列同一时点配对数", len(pairs), "组", origin)
        fact("paired_mae", "输入序列平均绝对误差", float(f"{error:.6g}"), state["series"]["unit"], origin)
        actual = {p["at"]: p["value"] for p in series["observed"]["points"]}
        rmse = hypot(*(actual[p["at"]] - p["value"] for p in pairs)) / sqrt(len(pairs))
        fact("paired_rmse", "输入序列均方根误差", float(f"{rmse:.6g}"), state["series"]["unit"], origin)
    return {"archive_count": len(views), "paired_count": len(pairs), "as_of": stamp, "facts": facts,
            "archives": [{"forecast_id": view["record"]["forecast_id"],
                          "evaluation_id": view["evaluations"][-1]["evaluation_id"] if view["evaluations"] else None}
                         for view in views]}, bool(facts)


def _mail(engine, state):
    request = state["request"]
    policy = engine.store.settings()["mail"]
    recipients = request["recipients"]
    authorized = sum(address in policy["recipient_allowlist"] for address in recipients)
    allowed = not request["prediction"]["synthetic"] or policy["allow_synthetic"]
    ready = bool(request["notify"] and recipients and authorized == len(recipients) and allowed)
    return {"requested": request["notify"], "transport": policy["transport"], "recipients": len(recipients),
            "authorized": authorized, "synthetic_allowed": allowed}, ready


TOOLS = {
    "prediction_check": ("预测检查", "读取预测周期、有效期、上游模型及置信度", "上游未提供置信度", _prediction),
    "facts_audit": ("事实来源盘点", "统计已校验事实并列出来源和最近观测时间", "没有已校验事实", _facts),
    "series_audit": ("时间序列盘点", "检查已校验序列的来源、点数和覆盖时间", "没有已校验的时间序列", _series),
    "forecast_history": ("历史归档查询", "查询本人在预测生成时已完成的同模式、同标的、同合成标记的最近五条归档分析", "当前标的没有可访问的归档分析", _history),
    "forecast_performance": ("历史表现分析", "用同批归档对照预测与基准不变假设的误差，另算可比方向相符比例与输入序列配对误差",
                             "没有可比的历史数值评价或同时间点的历史预测与实际观测", _performance),
    "mail_check": ("邮件交付检查", "预检通知开关、当前收件人授权及合成数据策略", "当前任务不具备邮件交付条件", _mail),
}


def catalog():
    return {key: {"label": label, "detail": detail, "requirement": requirement}
            for key, (label, detail, requirement, _) in TOOLS.items()}


def validate(config):
    tool, required = config.get("tool"), config.get("required", False)
    if not isinstance(tool, str) or tool not in TOOLS or type(required) is not bool:
        raise ServiceError("WORKFLOW_TOOL", "请选择已登记的内置工具及有效的检查选项")
    return {"tool": tool, "required": required}


def call(engine, state, config, node):
    label, _, requirement, handler = TOOLS[config["tool"]]
    result, ready = handler(engine, state)
    if config["required"] and not ready:
        raise ServiceError("WORKFLOW_TOOL_NOT_READY", f"{node} · {requirement}")
    return {"tool": config["tool"], "label": label, "ready": ready, "reason": None if ready else requirement, **result}


def can_read_mcp(profile, tool):
    return profile["enabled"] and tool in profile["allowed_tools"] and profile["effects"].get(tool) == "read"


def authorized_mcp(store, selection=None):
    allowed = set(store.settings()["agents"]["main"]["tools"] if selection is None else selection)
    if not allowed:
        return {}
    bindings = {}
    for profile in store.list("mcp"):
        for tool in profile["allowed_tools"]:
            binding = f"{profile['id']}:{tool}"
            if binding in allowed and can_read_mcp(profile, tool):
                bindings[binding] = f"{profile['name']} · {tool}"
    return bindings


def _discovery(con, sid):
    return (analysis_tools._state(con, "analysis-tool-discovery:" + sid, {}),
            analysis_tools._state(con, "analysis-tool-review:" + sid, {}))


def _definition(profile, name, discovery, reviews):
    item = discovery.get("tools", {}).get(name, {})
    revision = profile.get("analysis_revision", "")
    reason = ""
    if not can_read_mcp(profile, name):
        reason = "请启用服务并授予只读权限"
    elif discovery:
        if discovery.get("revision") != revision or discovery.get("error"):
            reason = "服务已变更或连接失败，请重新测试与发现"
        elif not item:
            reason = "最新发现已无此工具，请重新选择"
        elif reviews.get(name) != item["contract"]:
            reason = "请在工具中心重新测试与发现，并复核当前工具契约"
    return {
        "name": item.get("name", name), "source": profile["name"], "available": not reason, "reason": reason,
        "description": item.get("description", "尚无发现记录，调用时校验参数。请先测试与发现以使用参数表单。"),
        "input_schema": item.get("input"), "output_schema": item.get("output"),
        "contract": analysis_tools.signature([profile["id"], name, revision, item.get("contract")]),
        "reviewed": bool(item and not reason), "context": item.get("compatible"),
    }


def local_definition(store, profile, name):
    """Read the cached definition after the caller has checked the binding grant."""
    with store.db() as con:
        return _definition(profile, name, *_discovery(con, profile["id"]))


def stock_definition(store):
    schema = workflow_stock.DEFINITION["parameters"]
    output = {"type": "object", "properties": {
        "status": {"type": "string"}, "reason": {"type": "string"}, "source": {"type": "string"},
        "symbol": {"type": "string"}, "as_of": {"type": "string"},
        "closes": {"type": "array", "items": {"type": "array", "prefixItems": [{"type": "string"}, {"type": "number"}]}},
    }, "required": ["status"]}
    enabled = market_context.enabled(store)
    return {"name": workflow_stock.TOOL_NAME, "source": "内置行情", "available": enabled,
            "reason": "" if enabled else "工作区已停用行情，请先启用行情源",
            "description": "读取沪深日线收盘价，最多 20 个交易日。无数据时查看 status 和 reason。",
            "input_schema": schema, "output_schema": output,
            "contract": analysis_tools.signature([workflow_stock.TOOL, schema, output])}


def mcp_catalog(store):
    """Read one discovery snapshot per service. Never connect from a catalog request."""
    stock = stock_definition(store)
    definitions = {workflow_stock.TOOL: stock}
    bindings = {}
    with store.db() as con:
        granted = set(store.settings()["agents"]["main"]["tools"])
        for profile in store.list("mcp"):
            discovery, reviews = _discovery(con, profile["id"])
            for name in profile["allowed_tools"]:
                binding = f"{profile['id']}:{name}"
                if binding not in granted or not can_read_mcp(profile, name) or not TOOL_ID.fullmatch(binding):
                    continue
                definition = _definition(profile, name, discovery, reviews)
                for field in ("input_schema", "output_schema"):
                    definition[field] = public_schema(definition[field])
                definitions[binding] = definition
                if definition["available"]:
                    bindings[binding] = f"{profile['name']} · {name}"
    agent_tools = {workflow_stock.TOOL: workflow_stock.TOOL_NAME} if stock["available"] else {}
    return {"bindings": bindings, "agent_tools": agent_tools, "definitions": definitions}


def _checked(binding, definition, expected, key):
    from .workflow_values import error

    if not definition["available"]:
        error(key, f"{binding} · {definition['reason']}", "PERMISSION_DENIED", field="contracts")
    if expected is not None and expected != definition["contract"]:
        error(key, f"{binding} · 服务或契约已变更，请核对权限、参数和输出后重新绑定",
              "TOOL_CONTRACT_CHANGED", field="contracts")
    return definition


def pin(store, config, bindings, key, *, typed):
    """Only explicit selections are pinned. Inherited permissions remain dynamic."""
    from .workflow_values import error

    saved = config.get("contracts", {})
    selected = config.get("tools", bindings)
    if (not isinstance(saved, dict) or set(saved) - set(selected)
            or any(not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value) for value in saved.values())):
        error(key, "绑定与工具版本不匹配，请重新选择工具", field="contracts")
    contracts = dict(saved)
    definition = None
    if bindings:
        with store.db() as con:
            for binding in bindings:
                if typed and binding == workflow_stock.TOOL:
                    definition = stock_definition(store)
                else:
                    sid, name = binding.split(":", 1)
                    definition = _definition(store.get("mcp", sid), name, *_discovery(con, sid))
                _checked(binding, definition, saved.get(binding), key)
                contracts[binding] = definition["contract"]
    return ({**config, "contracts": contracts} if contracts else config), definition


def check_contract(store, binding, spec, key, tool=...):
    """Recheck immediately before dispatch, including after a pause or a retry."""
    from ..agent_service.analysis import identity

    sid, name = binding.split(":", 1)
    config = next(node["data"]["config"] for node in spec["graph"]["nodes"] if node["id"] == key)
    expected = config.get("contracts", {}).get(binding)
    with store.db() as con:
        try:
            profile = store.get("mcp", sid)
        except ServiceError as exc:
            if exc.code != "NOT_FOUND":
                raise
            raise ServiceError("WORKFLOW_PROFILE", f"{key} · 服务已移除，请重新配置") from None
        if binding not in store.settings()["agents"]["main"]["tools"] or not can_read_mcp(profile, name):
            raise ServiceError("PERMISSION_DENIED", f"{key} · 主 Agent 或服务只读授权已撤销")
        if identity(profile) != spec.get("bindings", {}).get("mcp", {}).get(sid):
            raise ServiceError("WORKFLOW_PROFILE_CHANGED", f"{key} · 服务配置已变化，请重新预检")
        discovery, reviews = _discovery(con, sid)
        definition = _checked(binding, _definition(profile, name, discovery, reviews), expected, key)
        if tool is ...:
            return definition
        actual = analysis_tools._contract(tool) if tool is not None else None
        if discovery:
            signature = reviews.get(name)
            if signature != actual:
                analysis_tools.invalidate_review(con, sid, name, discovery, reviews, removed=tool is None)
        else:
            # Older profiles can predate discovery. Record the first live hash only,
            # never tool arguments, credential values or remote descriptions.
            slot = "workflow-tool-contract:" + definition["contract"]
            signature = analysis_tools._state(con, slot, None)
            if signature is None and actual is not None:
                analysis_tools._save(con, slot, actual)
                signature = actual
    # Commit stale-review invalidation before signalling the failure.
    if tool is None:
        raise ServiceError("TOOL_NOT_FOUND", f"{key} · 服务已移除此工具，请重新测试与发现")
    if signature != actual:
        raise ServiceError("TOOL_CONTRACT_CHANGED", f"{key} · 工具用途或参数已变更，请重新测试与发现、复核并重新绑定")
    return definition
