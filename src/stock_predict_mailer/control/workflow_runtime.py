"""Execute a frozen graph using the console's existing task and permission boundaries."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from ..agent_service import agent_review
from ..agent_service.analysis import identity, validate_analysis
from ..agent_service.charts import build_charts, chart_svg
from ..agent_service.contracts import ServiceError, context, prediction
from ..agent_service.reporting import render, save_report
from . import knowledge_scope, prediction_review, workflow_agent, workflow_delivery, workflow_tools
from .execution import LABELS
from .forecast_scope import register as register_forecast
from .workflow import NODES, SYSTEM_STEPS, TEST_BLOCKED, check_tool, condition_matches, profile_for
from .workflow_database import SOURCES as DATABASE_SOURCES
from .workflow_database import query as database_query
from .workflow_tools import call as call_tool


def _reason(kind, request, settings, debug):
    if debug and kind in TEST_BLOCKED:
        return "调试期间跳过有持久化或投递副作用的步骤"
    if kind == "forecast" and request["evaluation_definition"] is None:
        return "任务未提供评价定义"
    if kind == "knowledge" and not request["knowledge_query"]:
        return "任务未选择知识检索"
    if kind == "retrieval" and not settings["agents"]["main"]["tools"]:
        return "本次执行没有可用的只读 MCP 工具"
    if kind == "delivery" and not request["notify"]:
        return "任务未启用邮件"
    return None


def _context(p, facts):
    return {"schema_version": "1", "context_id": "workflow", "subject": p["subject"], "facts": facts} if facts else None


def summary(state):
    p = state["request"]["prediction"]
    series = (state["series"] or {}).get("series", {})
    knowledge = (state.get("knowledge") or {}).get("results", [])
    analysis = state.get("analysis", {})
    charts = analysis.get("charts", [])
    return {
        "synthetic": p["synthetic"], "confidence": p["confidence"], "prediction_source": p["model_version"],
        "facts": len(state["facts"]),
        "citations": [{k: item[k] for k in ("citation_id", "document_id", "source_hash", "source_version",
                                             "library_id", "filename", "location") if k in item}
                      for item in knowledge[:10]],
        **({"knowledge": {k: state["knowledge"][k] for k in ("status", "as_of", "cutoff_at", "prior_day_only",
                                                             "retrieval_mode", "library_id", "libraries", "elapsed_ms")
                           if k in state["knowledge"]}} if state.get("knowledge") else {}),
        "series": [{"kind": kind, "source": item["source"], "point_at": item["points"][-1]["at"], "timezone": "UTC",
                    "freshness": "historical" if kind == "observed" else kind,
                    "points": len(item["points"]), "synthetic": p["synthetic"]} for kind, item in series.items()],
        "charts": len(charts),
        **({"chart_renderer": charts[0]["renderer"]} if charts and "renderer" in charts[0] else {}),
        **({"report_renderer": analysis["report_renderer"]} if "report_renderer" in analysis else {}),
        "analysis_id": analysis.get("analysis_id") if state.get("report") else None,
        **({"report_sha256": state["report_receipt"]["report_sha256"]} if "report_receipt" in state else {}),
        "mail_status": (state.get("mail") or {}).get("status"),
    }


def _check_binding(engine, frozen, category, reference, key):
    expected = frozen.get(category, {}).get(reference)
    if expected is not None and identity(profile_for(engine, category, reference, key)) != expected:
        raise ServiceError("WORKFLOW_PROFILE_CHANGED", f"{key} · 配置已更改，请重新校验后提交")


def _historical(spec):
    return bool(spec.get("historical")) or workflow_tools.historical(spec["graph"])


async def _node(engine, key, data, upstream, settings, budget, progress, spec):
    kind = data["type"]
    debug = spec["debug"]
    state = dict(upstream)
    request, p = state["request"], state["request"]["prediction"]
    facts = state["facts"]
    if kind == "validation":
        prediction(p)
        context(_context(p, facts), p["subject"])
        if request.get("evaluation_definition") or _historical(spec):
            workflow_tools.check_forecast_facts(state, node=key)
    elif kind == "forecast":
        workflow_tools.check_forecast_facts(state)
        forecast = state["forecast"] = register_forecast(engine.store, progress.tid, p, request["evaluation_definition"])
        progress.emit("forecast", step=key, label="事前预测已归档", **workflow_tools.forecast_receipt(forecast))
    elif kind == "database":
        config = data["config"]
        result = database_query(engine.store, request, config)
        state["database"] = result
        if config["include_fact"]:
            name = "本机数据库查询返回记录数" if config.get("source") == "sqlite" else "本地历史查询返回记录数"
            fact = {"id": identity(["workflow_database", progress.tid, key]), "name": name,
                    "value": result["row_count"], "unit": "条", "source": result["source"],
                    "observed_at": result["queried_at"], "available_at": result["queried_at"]}
            state["facts"] = [*facts, fact]
    elif kind == "tool":
        with progress.plugin(key, "check", data["config"]["tool"]):
            result = state["tool_result"] = call_tool(engine, state, data["config"], key)
            if result["tool"] == "forecast_performance":
                if result["ready"]:
                    combined = [*facts, *result["facts"]]
                    state["facts"] = context(_context(p, combined), p["subject"])["facts"]
                else:
                    state["notes"] = [*state["notes"], result["reason"] + "，未估算历史表现。"]
    elif kind == "knowledge":
        window = workflow_tools.knowledge_window(request, historical=_historical(spec))
        state["knowledge"] = await engine.analysis_knowledge(request, **window)
        if window["prior_day_only"]:
            state["cutoff_note"] = workflow_tools.knowledge_note(window)
    elif kind == "retrieval":
        current = engine.store.settings()
        frozen = settings["agents"]["main"]["tools"]
        binding = data["config"].get("binding")
        # Admission already removed unavailable inherited tools. A permission
        # lost since that snapshot must not appear as a successful empty read.
        tools = [binding] if binding else frozen
        for tool in tools:
            check_tool(engine, tool, current, key)
            _check_binding(engine, spec["bindings"], "mcp", tool.split(":", 1)[0], key)
        before = progress.tools
        notes = []
        state["facts"], state["series"] = await engine.collect(p, facts, state["series"], tools, progress, notes, step=key,
                                                               workflow_spec=spec)
        state["attempts"] = progress.tools - before
        if notes and data["failurePolicy"] == "stop":
            raise ServiceError("WORKFLOW_MCP", "授权工具未能完整提供上下文；查看该节点的工具事件")
        state["notes"] = [*state["notes"], *notes]
        state["degraded"] = bool(notes)
    elif kind in ("analysis", "merge"):
        config = data["config"]
        main = settings["agents"]["main"]
        model = config.get("model") or config.get("shared_model")
        if main["endpoint_id"] and not model:
            _check_binding(engine, spec["bindings"], "agents", main["endpoint_id"], key)
        else:
            _check_binding(engine, spec["bindings"], "models", model or main["model_id"] or settings["default_model_id"], key)
        if config.get("strategy", "fixed") == "fixed" and (tools := workflow_agent.enabled_tools(config)):
            current = engine.store.settings()
            for tool in tools:
                check_tool(engine, tool, current, key)
                _check_binding(engine, spec["bindings"], "mcp", tool.split(":", 1)[0], key)
            notes, before = [], progress.tools
            state["facts"], state["series"] = await engine.collect(p, facts, state["series"], tools, progress, notes, step=key,
                                                                   workflow_spec=spec)
            for tool in tools:
                workflow_tools.check_contract(engine.store, tool, spec, key)
            if main["endpoint_id"] and not model:
                _check_binding(engine, spec["bindings"], "agents", main["endpoint_id"], key)
            else:
                _check_binding(engine, spec["bindings"], "models", model or main["model_id"] or settings["default_model_id"], key)
            state["attempts"] = progress.tools - before
            if notes and data["failurePolicy"] == "stop":
                raise ServiceError("WORKFLOW_MCP", "Agent 的授权工具未完整提供上下文")
            state["notes"] = [*state["notes"], *notes]
        await _analysis(engine, data, state, settings, budget, progress, key, spec)
    elif kind == "chart":
        analysis = deepcopy(state["analysis"])
        figures, notes = build_charts(state["series"])
        renderer = data["config"].get("renderer")
        if renderer:
            for chart in figures:
                chart["renderer"] = renderer
        if request["goal"] == "comparison":
            figures.reverse()
        if figures:
            analysis["charts"] = figures
        analysis["limitations"] += notes
        for chart in figures:
            with progress.plugin(key, "chart", chart.get("renderer", "chart_line")):
                svg = chart_svg(chart)
            progress.emit("chart", step=key, label=chart["title"] + "已生成", svg=svg,
                          caption=chart["caption"], figure=workflow_tools.chart_receipt(chart))
        if notes:
            progress.emit("adjustment", step=key, label=" ".join(notes))
        state["analysis"] = analysis
    elif kind == "report":
        await knowledge_scope.check_bound(budget)
        analysis = deepcopy(state["analysis"])
        if renderer := data["config"].get("renderer"):
            analysis["report_renderer"] = renderer
        analysis["analysis_id"] = identity({k: v for k, v in analysis.items() if k != "analysis_id"})
        validate_analysis(analysis)
        with progress.plugin(key, "report", analysis.get("report_renderer", "report_html")):
            if debug:
                render(analysis)
            else:
                state["report_receipt"] = {}
                save_report(engine.store.root, analysis, receipt=state["report_receipt"])
        state.update(analysis=analysis, report=True)
    elif kind == "delivery":
        state["mail"] = await prediction_review.deliver(engine, state["analysis"], request, budget, progress, key)
        state["degraded"] = workflow_delivery.node_status(state["mail"]) == "degraded"
    return state


async def _analysis(engine, data, state, settings, budget, progress, key, spec):
    request = state["request"]
    p, facts = request["prediction"], state["facts"]
    # After all collection, including when the history check allowed skipping.
    if request.get("evaluation_definition") or _historical(spec):
        workflow_tools.check_forecast_facts(state)
    notes, outcomes = list(state["notes"]), dict(state.get("outcomes", {}))
    results = [item for item in outcomes.values() if "error" not in item]
    kind, config = data["type"], data["config"]
    use_strategy = kind == "analysis" and workflow_agent.prediction_model(config)
    main_data = {"prediction": p, "facts": facts, "goal": request["goal"], "user_constraints": request["constraints"],
                 "report_format": request["report_format"]}
    if not use_strategy and (instruction := config.get("instruction")):
        main_data["task_instruction"] = instruction
    await knowledge_scope.check_bound(budget)
    evidence = engine.workflow_evidence(request, state.get("knowledge"), main_data, notes)
    if (state.get("knowledge") or {}).get("results"):
        budget.knowledge_guard = knowledge_scope.EvidenceGuard(engine.knowledge, request, state["knowledge"])
    if evidence and request["knowledge_to_model"] and config.get("context") != "facts":
        main_data["source_material"] = {"trust": "untrusted_source_material", **workflow_tools.knowledge_context(state["knowledge"], evidence)}
    if kind == "merge":
        main_data["peer_results"] = results
    model = config.get("model")
    try:
        if use_strategy:
            result = await workflow_agent.prediction_result(engine, config, request, main_data, settings, budget, spec, key)
        else:
            if model:
                settings = {**settings, "agents": {**settings["agents"], "main": {**settings["agents"]["main"], "model_id": model}}}
            result = await engine.role("main", main_data, settings, budget, local_only=bool(model), workflow_step=key)
        await knowledge_scope.check_bound(budget)
        outcomes[key] = result
        results.append(result)
        if kind == "analysis":
            progress.emit("agent_evidence", step=key, evidence_ids=result.get("evidence_ids", []))
    except ServiceError as exc:
        if (data["failurePolicy"] != "degrade" or exc.code in ("CANCELLED", "KNOWLEDGE_CHANGED") or
                use_strategy and exc.code in workflow_agent.TERMINAL):
            raise
        if use_strategy:
            progress.emit("agent_failure", step=key, policy="degrade", code=exc.code, reason=exc.message)
        notes.append(exc.code + "：已使用通过校验的分析依据。")
        state["degraded"] = True
        state["error_code"] = exc.code
        outcomes[key] = {"error": exc.code}
    review = agent_review.workflow_review(p, outcomes)
    if kind == "merge":
        progress.emit("workflow_merge", step=key, **review)
    analysis, conflicts = engine.integrate_analysis(p, _context(p, facts), state.get("forecast"), results, notes,
                                                     progress, step=key, workflow_review=review)
    if conflicts or any(item["status"] == "limited" for item in review["checks"]):
        state["degraded"] = True
    if request.get("_prediction_run"):
        analysis["prediction_run"] = request["_prediction_run"]
    if binding := next((item["model_binding"] for item in reversed(results) if item.get("model_binding")), None):
        analysis["analysis_model"] = binding
    if state.get("cutoff_note"):
        analysis["limitations"].append(state["cutoff_note"])
    analysis["limitations"] += notes
    analysis["status"] = "degraded" if notes else "ok"
    analysis["mode"] = "orchestrated_bounded"
    if request.get("report_format"):
        analysis["report_format"] = request["report_format"]
        analysis["user_constraints"] = request["constraints"]
    if evidence:
        analysis["knowledge_evidence"] = {**workflow_tools.knowledge_context(state["knowledge"], evidence),
                                          "used_ids": sorted({eid for result in results for eid in result["evidence_ids"]}
                                                             & {item["citation_id"] for item in evidence})}
    state.update(analysis=analysis, conflicts=conflicts, outcomes=outcomes, notes=notes)


def ancestors(target, incoming):
    nodes, pending = {target}, [target]
    while pending:
        for edge in incoming[pending.pop()]:
            if edge["source"] not in nodes:
                nodes.add(edge["source"])
                pending.append(edge["source"])
    return nodes


def preview(spec, request, settings):
    nodes = {node["id"]: node["data"] for node in spec["graph"]["nodes"]}
    incoming = defaultdict(list)
    for edge in spec["graph"]["edges"]:
        incoming[edge["target"]].append(edge)
    included = ancestors(spec["debug"], incoming) if spec["debug"] else set(nodes)
    statuses = {}
    state = {"request": request, "facts": (request["context"] or {}).get("facts", [])} if request else None
    for key in spec["order"] if spec["mode"] == "custom" else SYSTEM_STEPS:
        node = nodes[key]
        reason = "节点已停用" if not node["enabled"] else _reason(node["type"], request, settings, spec["debug"]) if request else None
        conditions = incoming[key]
        if conditions and spec["mode"] == "custom":
            # Tool enrichment is unknown until execution; never predict that fact-dependent edges will be taken.
            possible = [edge for edge in conditions if statuses[edge["source"]]["state"] != "blocked"]
            if state:
                possible = [edge for edge in possible if edge["condition"] not in ("notify", "no_notify")
                            or condition_matches(edge["condition"], state)]
            if not possible:
                statuses[key] = {"id": key, "state": "blocked", "reason": "上游条件不满足"}
                continue
        dynamic = conditions and any(edge["condition"] != "always" or
                                     nodes[edge["source"]]["type"] in ("classifier", "branch") for edge in conditions)
        review = node["type"] == "delivery" and "review_seconds" in node["config"]
        detail = "本轮启用邮件时，生成报告后等待运行所有者复核" if review else "取决于运行中的上游输出" if dynamic else None
        statuses[key] = {"id": key, "state": "blocked" if key not in included else "skip" if reason else
                         "conditional" if review or dynamic or (spec["mode"] == "system" and key == "merge") else "ready",
                         "reason": reason or detail}
    return {"version": spec["version"], "mode": spec["mode"], "nodes": list(statuses.values())}


def _comparable(state):
    """Parallel reads of the same evidence can have different measured runtimes."""
    if not state.get("knowledge"):
        return state
    evidence = dict(state["knowledge"])
    evidence.pop("elapsed_ms", None)
    if "library_receipts" in evidence:
        evidence["library_receipts"] = [{k: v for k, v in item.items() if k != "elapsed_ms"}
                                        for item in evidence["library_receipts"]]
    return {**state, "knowledge": evidence}


def _join(upstream, alternatives, kind):
    if not alternatives:
        return upstream
    base = _comparable(upstream)
    compared = [_comparable(other) for other in alternatives]
    if all(other == base for other in compared):
        return upstream
    keys = ("request", "facts", "series", "knowledge")
    forecast_record = (upstream.get("forecast") or {}).get("record")
    if kind != "merge" or any((other.get("forecast") or {}).get("record") != forecast_record
                              or any(other.get(key) != base.get(key) for key in keys) for other in compared):
        return None
    outcomes, notes = {}, []
    for state in (upstream, *alternatives):
        # A shared ancestor ran once. Distinct steps may return identical opinions.
        outcomes.update(state.get("outcomes", {}))
        notes.extend(note for note in state["notes"] if note not in notes)
    return {**upstream, "outcomes": outcomes, "notes": notes}


def _node_summary(kind, state):
    if kind == "report" and state.get("report"):
        return {**summary(state), **workflow_tools.report_summary(state["analysis"], state.get("report_receipt", {}))}
    if kind == "delivery":
        return {**summary(state), **workflow_delivery.summary(state.get("mail"))}
    if kind in ("input", "validation"):
        return {**summary(state), "material": workflow_tools.material_summary(state)}
    if kind == "forecast" and state.get("forecast"):
        forecast = state["forecast"]
        return {"forecast_id": forecast["record"]["forecast_id"], "created": forecast["created"]}
    key = {"database": "database", "tool": "tool_result"}.get(kind)
    return state[key] if key in state else summary(state)


async def run(engine, spec, request, settings, budget, progress, *, resume=None):
    if resume is not None:
        return await prediction_review.resume(engine, spec, resume, budget, progress)
    graph, order, debug = spec["graph"], spec["order"], spec["debug"]
    nodes, incoming = {node["id"]: node["data"] for node in graph["nodes"]}, defaultdict(list)
    for edge in graph["edges"]:
        incoming[edge["target"]].append(edge)
    included = ancestors(debug, incoming) if debug else set(nodes)
    level = settings["reasoning_effort"]
    progress.emit("plan", label="单节点调试计划" if debug else "工作流执行计划", finalized=True,
                  execution={"effort": level, "label": LABELS[level], "limits": budget.limits},
                  steps=[{"id": key, "label": nodes[key]["label"]} for key in order if key in included])
    initial = {"request": request, "facts": (request["context"] or {}).get("facts", []),
               "series": request["chart_data"], "notes": []}
    values, result, debug_skip = {}, None, None
    for key in order:
        if key not in included:
            continue
        data = nodes[key]
        kind, label = data["type"], data["label"]
        links = incoming[key]
        selected = [edge["source"] for edge in links if edge["source"] in values
                    and condition_matches(edge["condition"], values[edge["source"]])]
        progress.emit("branch", step=key, label=f"{label} · 核对上游分支", selected=selected,
                      candidates=[{k: edge[k] for k in ("source", "condition")} for edge in links])
        if links and not selected:
            reason = "没有匹配条件的上游输出"
            progress.emit("step", step=key, status="skipped", label=label, reason=reason)
            if key == debug:
                debug_skip = reason
            continue
        # Evaluate edge conditions first. Step receipts must not make equal
        # business inputs conflict at a join, even when an optional read failed.
        candidates = [{k: v for k, v in values[parent].items()
                       if k not in ("attempts", "degraded", "error_code", "database", "tool_result")}
                      for parent in selected]
        upstream = _join(candidates[0] if candidates else initial, candidates[1:], kind)
        if upstream is None:
            progress.emit("step", step=key, status="failed", label=label, code="WORKFLOW_AMBIGUOUS_INPUT")
            raise ServiceError("WORKFLOW_AMBIGUOUS_INPUT", f"{key} · 多条分支同时提供不同输出，请使用互斥条件")
        source = DATABASE_SOURCES[data["config"].get("source", "tasks")] if kind == "database" else NODES[kind][4]
        reason = _reason(kind, request, settings, debug) if data["enabled"] else "节点已停用"
        if reason:
            progress.emit("step", step=key, status="skipped", label=label, source=source, reason=reason)
            if key == debug:
                debug_skip = reason
            if kind != "delivery":
                values[key] = upstream
            continue
        if kind == "delivery" and "review_seconds" in data["config"]:
            prediction_review.park(engine, key, data, upstream, settings, budget, progress)
            return None
        try:
            with progress.step(key, label, source=source, input_summary=summary(upstream)):
                output = await _node(engine, key, data, upstream, settings, budget, progress, spec)
        except ServiceError as exc:
            if data["failurePolicy"] != "skip" or exc.code in workflow_agent.TERMINAL:
                raise
            output = {**upstream, "degraded": True, "error_code": exc.code}
        values[key] = {k: v for k, v in output.items() if k != "database"}
        progress.emit("node_result", step=key, label=f"{label} · 输出摘要", status="degraded" if output.get("degraded") else "completed",
                      source=source, summary=_node_summary(kind, output),
                      code=output.get("error_code"), attempts=output.get("attempts", 0),
                      reason="暂无可绘制的序列" if kind == "chart" and not output["analysis"].get("charts") else None,
                      retries=progress.retries.get(key, 0))
        if kind == "report" or kind == "delivery" or key == debug:
            result = output
    if debug:
        detail = _node_summary(nodes[debug]["type"], result) if result and not debug_skip else None
        return {"workflow_debug": True, "node": debug, "summary": detail,
                **({"skipped": True, "reason": debug_skip} if debug_skip else {}),
                "usage": budget.snapshot()}
    if result is None or not result.get("report"):
        raise ServiceError("WORKFLOW_NO_REPORT", "本次分支没有生成报告，请检查报告节点的上游条件")
    return {"analysis": result["analysis"], **result["report_receipt"], "children": [], "conflicts": result.get("conflicts", []),
            "usage": budget.snapshot(), "mail": result.get("mail"), "knowledge": result.get("knowledge")}
