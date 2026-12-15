"""Local tool checks for the canvas and encrypted human-input checkpoints."""

import re
from collections import defaultdict

from ..agent_service.analysis import identity
from ..agent_service.contracts import ServiceError
from ..plugins import registry
from ..plugins.errors import PluginError
from . import prediction_review, workflow_agent, workflow_http, workflow_stock, workflow_tools, workflow_values, workflow_wiring
from .market_feed import _settings, _sources
from .workflow import _TOOL, check_tool


def references(data, typed):
    config, kind = data.get("config", {}), data.get("type")
    if data.get("enabled", True) is False:
        return
    if kind in ("chart", "report"):
        renderer = config.get("renderer", "chart_line" if kind == "chart" else "report_html")
        if isinstance(renderer, str):
            yield kind, renderer
        return
    if kind == "http":
        yield "http", "HTTP 目标"
        return
    if kind == "analysis":
        if not isinstance(config.get("tools", []), list) or not isinstance(config.get("disabled_tools", []), list):
            return
        tools = workflow_agent.enabled_tools(config)
    elif kind == "retrieval" or kind == "tool" and typed:
        tools = [config.get("binding")]
    else:
        return
    for binding in tools[:8]:
        if isinstance(binding, str) and _TOOL.fullmatch(binding):
            if typed and binding == workflow_stock.TOOL:
                yield "market", workflow_stock.TOOL_NAME
            else:
                yield "mcp", binding


def market_status(root):
    """The stock tool supports unavailable data. Do not promote that case to a hard failure."""
    _, _, enabled, raw = _settings(root)
    if not enabled:
        return "工作区行情已停用，工具将返回不可用"
    try:
        sources = _sources(raw) or registry.DEFAULT_MARKET_SOURCES
    except ValueError:
        return "请检查行情来源配置"
    for source in sources:
        try:
            if "candles" in registry.resolve(source, "market_source").manifest.capabilities:
                return ""
        except PluginError:
            continue
    return "没有可用的日线插件，请检查插件及可选依赖"


def report(engine, value, selected, settings, issues):
    """Inspect only bindings already named by this draft. Never discover remote tools."""
    if not isinstance(value, dict) or value.get("mode") != "custom":
        return []
    try:
        graph = workflow_wiring.draft_graph(value.get("graph"))
    except ServiceError:
        return []
    debug = value.get("debug")
    if debug:
        if not any(node["id"] == debug for node in graph["nodes"]):
            return []
        graph = workflow_wiring.ancestor_graph(graph, debug)
    typed = workflow_values.dataflow(graph)
    rows = []
    for node in graph["nodes"]:
        key = node["id"]
        for kind, name in references(node["data"], typed):
            link = {}
            profile = tool = None
            status, message = "ready", "已授权"
            if kind == "mcp":
                binding = name
                link["binding"] = binding
                sid, tool = binding.split(":", 1)
                name = f"MCP {sid[:8]} · {tool}"
                try:
                    profile = check_tool(engine, binding, settings, key)
                    name = f"{profile['name']} · {tool}"
                    if selected is not None and (not isinstance(selected, list) or binding not in selected):
                        status, message = "blocked", "本轮未选择此工具"
                    else:
                        message = "已授权只读"
                except ServiceError as exc:
                    status, message = "blocked", exc.message.removeprefix(key + " · ")
            elif kind in ("chart", "report"):
                try:
                    plugin = registry.resolve(name, kind + "_renderer")
                    link["renderer"] = name
                    name = plugin.manifest.label
                    message = "渲染插件可用"
                except PluginError:
                    status, message = "warning", "请检查渲染插件及可选依赖"
            elif kind == "market":
                reason = market_status(engine.store.root)
                status, message = ("warning", reason) if reason else ("ready", "日线插件可用")
            else:
                # HTTP policy is verified during node validation. Don't probe a draft's target.
                if any(i["severity"] == "error" and i.get("node") in (None, key) for i in issues):
                    status, message = "warning", "请先处理校验问题"
            if kind in ("mcp", "market") and status == "ready":
                binding = link.get("binding", workflow_stock.TOOL)
                pins = node["data"].get("config", {}).get("contracts")
                expected = pins.get(binding) if isinstance(pins, dict) else None
                if isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected):
                    definition = (workflow_tools.stock_definition(engine.store) if kind == "market"
                                  else workflow_tools.local_definition(engine.store, profile, tool))
                    if not definition["available"]:
                        status, message = "blocked", definition["reason"]
                    else:
                        link["current_contract"] = definition["contract"]
                        if definition["contract"] != expected:
                            status, message = "blocked", "工具契约已变化，请核对后重新绑定"
            rows.append({"node": key, "kind": kind, "name": name, "status": status, "message": message, **link})
    return rows


def resume_nodes(spec, pending, runner, answer):
    """Follow the actual saved exits. Defer future choices until their own dispatch."""
    nodes = {node["id"]: node["data"] for node in spec["graph"]["nodes"]}
    incoming = defaultdict(list)
    for edge in spec["graph"]["edges"]:
        incoming[edge["target"]].append(edge)
    selected = dict(runner["selected"])
    if "@action" in answer:
        selected[pending.node] = answer["@action"]
    available = set(runner["scopes"]) | {pending.node}
    for key in spec["order"][runner["index"] + 1 :]:
        if incoming[key] and not any(edge["source"] in available and workflow_values.matches_exit(edge, nodes, selected) for edge in incoming[key]):
            continue
        data = nodes[key]
        if data["type"] == "human":
            break
        yield key, data
        if data["type"] not in ("branch", "classifier") and not workflow_values.error_branches(data):
            available.add(key)


def check_resume(engine, spec, pending, checkpoint, answer):
    """Reject changed permissions before consuming a pending confirmation."""
    if checkpoint.get("dialog") == prediction_review.DIALOG:
        # Prediction delivery has its own route and authorization checkpoint.
        return
    settings = engine.store.settings()
    frozen = spec.get("bindings", {})
    for key, data in resume_nodes(spec, pending, checkpoint["runner"], answer):
        for kind, name in references(data, True):
            if kind not in ("http", "mcp"):
                continue  # Local availability is evaluated at execution time.
            if kind == "mcp":
                profile = check_tool(engine, name, settings, key)
                expected = frozen.get("mcp", {}).get(name.split(":", 1)[0])
            else:
                profile = workflow_http.binding(data["config"], key)
                expected = frozen.get("http", {}).get(key)
            if not expected or identity(profile) != expected:
                raise ServiceError("WORKFLOW_PROFILE_CHANGED", f"{key} · 工具配置已变化，请核对并重新运行流程")
