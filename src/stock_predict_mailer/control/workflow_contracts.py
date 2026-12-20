"""Read-only replacement checks. The MCP client still checks live schemas on execution."""
import re
from collections import defaultdict

from ..agent_service.contracts import ServiceError
from . import (
    analysis_tools,
    workflow_contract_history,
    workflow_dependencies,
    workflow_paths,
    workflow_session,
    workflow_stock,
    workflow_tools,
    workflow_wiring,
)
from . import workflow_values as values
from .workflow import _TOOL
from .workflow_runtime import ancestors

JSON_TYPES = {"text": "string", "number": "number", "boolean": "boolean", "list": "array", "object": "object"}


def _cached(con, profile, name):
    saved = analysis_tools._state(con, "analysis-tool-discovery:" + profile["id"], {})
    if not saved or saved.get("revision") != profile.get("analysis_revision", ""):
        return {}, "没有当前连接的发现记录，请在服务详情执行“测试与发现”。"
    if saved.get("error") or not saved.get("token"):
        return {}, "上次发现失败或已失效，请重新测试与发现。"
    return saved["tools"].get(name, {}), ""


def _snapshot(store, before, after, neighbors):
    with store.lock, store.db() as con:
        granted = set(store.settings()["agents"]["main"]["tools"])
        profiles = {item["id"]: item for item in store.list("mcp")}
        sid, name = after.split(":")
        profile = profiles.get(sid)
        if not profile or after not in granted or not workflow_tools.can_read_mcp(profile, name):
            raise ServiceError("PERMISSION_DENIED", "候选工具未启用或缺少主 Agent 只读授权")
        candidate, reason = _cached(con, profile, name)
        definition = None
        if before == after:
            definition = workflow_tools.local_definition(store, profile, name)
            if reason or not definition["reviewed"]:
                raise ServiceError("PERMISSION_DENIED", "请先在工具中心测试与发现，并复核当前工具契约")
        sid, name = before.split(":") if before else ("", "")
        # A rebind has only the original pin. The cached schema belongs to the new version.
        old = profiles.get(sid) if before != after else None
        previous = {}
        if old and before in granted and name in old["allowed_tools"] and old["effects"].get(name) == "read":
            previous, _ = _cached(con, old, name)
        stamp = [before, after, profile.get("analysis_revision"), candidate.get("contract"), previous.get("contract")]
        cached = {}
        for binding in sorted(set(neighbors.values())):
            sid, name = binding.split(":")
            source = profiles.get(sid)
            if source and binding in granted and workflow_tools.can_read_mcp(source, name):
                tool, _ = _cached(con, source, name)
                cached[binding] = tool
                stamp.append([binding, source.get("analysis_revision"), tool.get("contract")])
        return previous, candidate, reason, stamp, cached, definition


def _type(nodes, ref):
    if not isinstance(ref, str) or not values.REFERENCES.fullmatch(ref):
        return None
    key, port = ref.split(".")
    return values.outputs(nodes[key]).get(port) if key in nodes else None


def _upstream(edges, key):
    incoming = defaultdict(list)
    for edge in edges:
        incoming[edge["target"]].append(edge)
    return ancestors(key, incoming) - {key}


def _mapped_types(store, nodes, rows, upstream):
    origins = {}
    for row in rows:
        source, port = row["source"].split(".")
        node = nodes.get(source, {})
        if ("path" in row and source in upstream and port == "value" and node.get("type") == "tool"
                and node.get("enabled", True)):
            binding = node["config"].get("binding")
            if isinstance(binding, str) and _TOOL.fullmatch(binding) and binding != workflow_stock.TOOL:
                origins[source] = binding
    if not origins:
        return {}
    with store.lock, store.db() as con:
        granted = set(store.settings()["agents"]["main"]["tools"])
        profiles = {item["id"]: item for item in store.list("mcp")}
        paths = {}
        for source, binding in origins.items():
            sid, name = binding.split(":")
            profile = profiles.get(sid)
            if not profile or binding not in granted or not workflow_tools.can_read_mcp(profile, name):
                raise ServiceError("PERMISSION_DENIED", "上游工具未启用或缺少主 Agent 只读授权")
            tool, _ = _cached(con, profile, name)
            paths[source] = (tool.get("output_shape") or {}).get("paths", [])
    return paths


def _arguments(store, nodes, edges, key, typed, errors, warnings):
    node = nodes[key]
    config = node["config"]
    if node["type"] == "analysis" and config.get("strategy", "fixed") != "fixed":
        warnings.append("模型在运行时生成参数，需在调试中确认实际取值。")
        return "模型动态生成", None
    if not typed:
        return "预测标的", {"subject": "string"}
    links = [edge for edge in edges if edge["target"] == key and edge.get("input") == "source"]
    if node["type"] == "tool" and "arguments" in config:
        from . import workflow_tool_fields

        if links or config.get("source"):
            errors.append("契约参数与整对象输入冲突，请移除参数对象连线或变量。")
        params = config["arguments"]
        if not isinstance(params, dict):
            raise ServiceError("INVALID_WORKFLOW", "工具参数应为对象")
        upstream = _upstream(edges, key)
        for ref, field in workflow_tool_fields.references(config):
            if not _type(nodes, ref) or ref.split(".")[0] not in upstream:
                errors.append(f"{field} 缺少有效的上游变量。")
        mapped = {}
        for name, item in params.items():
            if "value" in item:
                mapped[name] = next((kind for typ, kind in JSON_TYPES.items() if values.matches_type(item["value"], typ)), "null")
            elif "template" in item:
                mapped[name] = "string"
            else:
                mapped[name] = None if "path" in item else JSON_TYPES.get(_type(nodes, item["source"]))
        return f"契约参数 · {len(mapped)} 项", mapped
    if node["type"] == "tool" and "bindings" in config:
        if links or config.get("source"):
            errors.append("逐项映射与整对象输入冲突，请移除参数对象连线或变量。")
        mapped = {}
        upstream = _upstream(edges, key)
        rows = values.tool_bindings(config, key)
        if not rows:
            errors.append("请至少映射一个参数。")
        paths = _mapped_types(store, nodes, rows, upstream)
        labels = []
        for row in rows:
            name, ref = row["name"], row["source"]
            origin = ref.split(".")[0]
            kind = _type(nodes, ref)
            if not kind or origin not in upstream:
                errors.append(f"{name} 缺少有效的上游变量。")
            mapped[name] = JSON_TYPES.get(kind)
            label = f"{name} ← {ref}"
            if "path" in row:
                path = row["path"]
                if not workflow_paths.check_root(kind, path):
                    errors.append(f"{name} 的字段路径与来源类型不匹配。")
                types = workflow_paths.declared(paths.get(origin, []), path)
                mapped[name] = types[0] if len(types) == 1 else None
                policy = {"error": "报错", "omit": "省略", "null": "传 null"}[row.get("missing", "error")]
                label += ("" if path.startswith("[") else ".") + path + f"（缺失时{policy}）"
            labels.append(label)
        return "逐项映射 · " + "、".join(labels), mapped
    if len(links) > 1:
        warnings.append("参数端口有多个来源，需核对分支实际输入。")
        return "分支连线", None
    ref = config.get("source")
    if links:
        edge = links[0]
        ref = values.edge_reference(nodes[edge["source"]], edge)
    if not ref:
        return "空对象 {}", {}
    kind = _type(nodes, ref)
    if not kind:
        errors.append("找不到参数来源，请重新选择上游变量。")
        return "未解析的变量", None
    label = ("端口 · " if links else "变量 · ") + ref
    if kind not in ("object", "any"):
        errors.append("上游参数必须是对象，当前类型为 " + kind + "。")
        return label, None
    source, port = ref.split(".")
    if source not in _upstream(edges, key):
        errors.append("参数来源不在当前节点上游，请核对连线。")
        return label, None
    origin = nodes[source]
    cfg = origin["config"]
    if origin["type"] == "aggregate" and cfg.get("mode") == "object" and port in ("value", "output"):
        entries = cfg["entries"]
        upstream = _upstream(edges, source)
        mapped = {}
        for entry in entries:
            field, variable = entry["name"], entry["source"]
            kind = _type(nodes, variable)
            if not kind or variable.split(".")[0] not in upstream:
                errors.append(f"聚合字段 {field} 缺少有效的上游变量。")
            mapped[field] = JSON_TYPES.get(kind)
        if cfg.get("empty") != "error":
            warnings.append("聚合节点允许缺值，部分参数可能为空或缺失。")
            mapped = dict.fromkeys(mapped)
        return label + " · " + "、".join(item["name"] + " ← " + item["source"] for item in entries), mapped
    warnings.append("上游对象的字段取决于运行时数据，请核对必填项。")
    return label, None


def _consumers(nodes, edges, key, typed, warnings):
    incoming = defaultdict(set)
    used = set()
    for edge in edges:
        target = edge["target"]
        destination = nodes[target]
        if destination.get("enabled", True) is False:
            continue
        port = edge.get("input", "value")
        if not typed or port in values.input_ports(destination) and not values.explicit_variable_source(destination):
            incoming[target].add(port)
            if edge["source"] == key:
                used.add(target)
    if typed:
        for target, node in nodes.items():
            if target == key or node.get("enabled", True) is False:
                continue
            try:
                refs = values.reference_requirements(node, incoming[target], target)
                if any(isinstance(ref, str) and ref.startswith(key + ".") for ref, _ in refs):
                    used.add(target)
            except (ServiceError, KeyError, ValueError, TypeError, AttributeError, IndexError):
                warnings.append("部分下游引用未解析，请核对完整流程校验结果。")
    return [nodes[item].get("label") or item for item in nodes if item in used]


def _conflict(actual, expected):
    return bool(actual and expected and not set(actual).intersection(expected)
                and not ("number" in actual and "integer" in expected or "integer" in actual and "number" in expected))


def _adjacent(nodes, edges, key):
    """Find whole-object and mapped path transfers, excluding control edges."""
    neighbors = {}
    for target, node in nodes.items():
        if node.get("enabled", True) is False or node.get("type") not in ("tool", "analysis"):
            continue
        if node["type"] == "analysis" and node["config"].get("strategy", "fixed") != "fixed":
            continue
        if node["type"] == "tool" and "bindings" in node["config"]:
            rows = values.tool_bindings(node["config"], target)
            if any(row["source"] == key + ".value" and "path" in row for row in rows):
                binding = node["config"].get("binding")
                if isinstance(binding, str) and _TOOL.fullmatch(binding):
                    neighbors[target, False] = binding
            continue
        wires = [e for e in edges if e["target"] == target and e.get("input") == "source"]
        if len(wires) > 1:
            continue
        ref = values.edge_reference(nodes[wires[0]["source"]], wires[0]) if wires else node["config"].get("source")
        if not isinstance(ref, str) or not ref.endswith(".value"):
            continue
        origin = ref[:-6]
        if origin not in nodes or nodes[origin].get("type") != "tool" or nodes[origin].get("enabled") is False:
            continue
        if target == key:
            other = origin
        elif origin == key and node["type"] == "tool":
            other = target
        else:
            continue
        for kind, binding in workflow_dependencies.references(nodes[other], True):
            if kind == "mcp":
                neighbors[other, target == key] = binding
    return neighbors


def _check_paths(key, consumer, output, schema, errors, warnings):
    paths = (output or {}).get("paths", [])
    for row in consumer["config"]["bindings"]:
        if row["source"] != key + ".value" or "path" not in row:
            continue
        label = f"下游 {consumer.get('label') or row['name']} · {row['name']} ← {row['path']}"
        kinds = workflow_paths.declared(paths, row["path"])
        expected = (schema or {}).get("fields", {}).get(row["name"])
        if not kinds:
            warnings.append(label + " 未在候选输出中找到类型声明，请核对字段与缺失策略。")
        elif not expected:
            warnings.append(label + " 缺少参数类型声明，请在运行时确认。")
        elif _conflict(kinds, expected):
            errors.append(label + " 类型冲突：" + "/".join(kinds) + " → " + "/".join(expected))
        elif any(_conflict([kind], expected) for kind in kinds):
            warnings.append(label + " 仅部分类型匹配，请在运行时确认。")


def _transfer(label, produced, accepted, errors, warnings):
    if not produced or not accepted:
        warnings.append(label + " 的字段契约不完整。")
        return
    emitted, needed = set(produced["required"]), set(accepted["required"])
    missing = needed - produced["fields"].keys() if produced["closed"] else set()
    forbidden = emitted - accepted["fields"].keys() if accepted["closed"] else set()
    mismatch = {name for name in needed | emitted
                if _conflict(produced["fields"].get(name), accepted["fields"].get(name))}
    for message, fields in (("缺少必填字段", missing), ("不接受字段", forbidden), ("字段类型冲突", mismatch)):
        if fields:
            errors.append(label + " · " + message + "：" + "、".join(sorted(fields)[:10]))
    uncertain = needed - emitted - missing - mismatch
    if uncertain:
        warnings.append(label + " · 不保证提供：" + "、".join(sorted(uncertain)[:10]))


def _check_inputs(schema, mapped, errors, warnings):
    if schema["types"] and "object" not in schema["types"]:
        errors.append("候选工具不接受 JSON 对象。")
    if schema["complex"]:
        warnings.append("嵌套结构或其他约束需在运行时校验。")
    if mapped is None:
        return
    missing = set(schema["required"]) - mapped.keys()
    if missing:
        errors.append("缺少必填参数：" + "、".join(sorted(missing)[:12]))
    for name, kind in mapped.items():
        types = schema["fields"].get(name, [])
        if name not in schema["fields"] and schema["closed"]:
            errors.append("不接受参数 " + name)
        elif kind and _conflict([kind], types):
            errors.append(f"{name} 类型冲突：{kind} → {' / '.join(types)}")
        elif not kind or kind == "number" and "integer" in types and "number" not in types:
            warnings.append(f"{name} 的实际类型需运行时确认。")


def _check_outputs(old, new, warnings, errors, *, compared=False):
    if not new:
        warnings.append("候选工具未声明输出结构，或需重新发现以读取输出。")
        return
    if new["complex"] or not new["fields"]:
        warnings.append("输出字段未完整声明或有复杂约束，请在运行时核对。")
    if new["types"] and "object" not in new["types"]:
        errors.append("工作流要求工具返回 JSON 对象。")
    if compared:
        return
    if not old:
        warnings.append("缺少原工具输出说明，无法比较输出字段。")
        return
    changed = sorted(field for field, types in old["fields"].items()
                     if field not in new["fields"] or types != new["fields"][field]
                     or field in old["required"] and field not in new["required"])
    if changed:
        warnings.append("输出字段声明有变化，请核对下游：" + "、".join(changed[:12]))


def _fields(shape):
    if not shape:
        return []
    required = set(shape["required"])
    names = list(dict.fromkeys([*shape["required"], *shape["fields"]]))
    return [{"name": name[:80], "types": shape["fields"].get(name, []), "required": name in required} for name in names[:20]]


def preview(store, raw, *, owner=None):
    rebind = isinstance(raw, dict) and raw.get("rebind") is True
    fields = {"graph", "node", "before", "after"}
    if rebind:
        fields.add("rebind")
        if "baseline" in raw:
            fields.add("baseline")
    if (not isinstance(raw, dict) or set(raw) != fields
            or not all(isinstance(raw[k], str) and _TOOL.fullmatch(raw[k]) for k in ("before", "after"))
            or not isinstance(raw["node"], str) or (raw["before"] == raw["after"]) != rebind):
        raise ServiceError("INVALID_INPUT", "请指定不同的工具，或明确重新绑定原工具")
    graph = workflow_wiring.draft_graph(raw["graph"])
    typed = values.dataflow(graph)
    nodes = {node["id"]: {"config": {}, **node["data"]} for node in graph["nodes"]}
    key, before, after = raw["node"], raw["before"], raw["after"]
    node = nodes.get(key)
    if len(nodes) != len(graph["nodes"]) or not node or ("mcp", before) not in workflow_dependencies.references(node, typed):
        raise ServiceError("INVALID_WORKFLOW", "绑定不存在或已停用")
    if node["type"] == "analysis" and node["config"]["tools"].count(after) != (1 if rebind else 0):
        raise ServiceError("INVALID_WORKFLOW", "绑定不存在、已停用或候选工具已在节点内")
    if rebind:
        pins = node["config"].get("contracts")
        old_pin = pins.get(before) if isinstance(pins, dict) else None
        if not isinstance(old_pin, str) or not re.fullmatch("[0-9a-f]{64}", old_pin):
            raise ServiceError("INVALID_INPUT", "原节点缺少有效的契约指纹")
    errors, warnings = [], []
    try:
        source, mapped = _arguments(store, nodes, graph["edges"], key, typed, errors, warnings)
        users = _consumers(nodes, graph["edges"], key, typed, warnings)
        neighbors = _adjacent(nodes, graph["edges"], key) if typed else {}
    except (ServiceError, KeyError, ValueError, TypeError, AttributeError, IndexError):
        raise ServiceError("INVALID_WORKFLOW", "无法解析草稿中的参数或连线，请先校验流程") from None
    previous, candidate, reason, stamp, cached, definition = _snapshot(store, before, after, neighbors)
    comparison = None
    if rebind:
        current = definition["contract"]
        if current == old_pin:
            raise ServiceError("INVALID_INPUT", "原节点已绑定当前契约，无需重新绑定")
        if node["type"] == "tool":
            from . import workflow_tool_fields

            try:
                workflow_tool_fields.validate(node["config"], definition, key)
            except ServiceError as exc:
                errors.append(exc.message)
        stamp.extend([old_pin, current, analysis_tools.signature(graph)])
        if "baseline" in raw:
            comparison = workflow_contract_history.compare(store, owner, raw["baseline"], key, before, old_pin, definition)
            stamp.append(raw["baseline"])
        if comparison is None:
            warnings.append("仅保留旧版指纹，无法还原旧版字段。请核对当前输入、输出和下游引用。")
    inputs = analysis_tools.schema_outline(candidate.get("input"))
    outputs = candidate.get("output_shape")
    if reason:
        warnings.append(reason)
    elif not candidate:
        errors.append("最近一次发现未找到候选工具，请重新测试与发现。")
    else:
        _check_inputs(inputs, mapped, errors, warnings)
        prior = previous.get("input")
        if prior and mapped is None:
            added = set(inputs["required"]) - set(prior.get("required", []))
            if added:
                warnings.append("新增必填参数：" + "、".join(sorted(added)[:12]))
        _check_outputs(previous.get("output_shape"), outputs, warnings, errors, compared=comparison is not None)
        for (other, upstream), binding in neighbors.items():
            adjacent = cached.get(binding, {})
            label = nodes[other].get("label") or other
            if upstream:
                _transfer("上游 " + label, adjacent.get("output_shape"), inputs, errors, warnings)
            elif "bindings" in nodes[other]["config"]:
                schema = workflow_stock.DEFINITION["parameters"] if binding == workflow_stock.TOOL else adjacent.get("input")
                _check_paths(key, nodes[other], outputs, analysis_tools.schema_outline(schema), errors, warnings)
            else:
                _transfer("下游 " + label, outputs, analysis_tools.schema_outline(adjacent.get("input")), errors, warnings)
    if node["type"] == "analysis":
        warnings.append("工具结果供 Agent 使用，节点输出由模型生成。")
    report = {"source": source, "downstream": users, "inputs": _fields(inputs), "outputs": _fields(outputs),
              "errors": errors, "warnings": list(dict.fromkeys(warnings))}
    if rebind:
        report["current_contract"] = current
        if comparison is not None:
            report["field_diff"] = comparison
    return {**report, "revision": analysis_tools.signature([stamp, report])}


def arguments(store, raw):
    """Describe a tool or render a bounded argument preview without executing ancestors."""
    if (not isinstance(raw, dict) or set(raw) not in ({"binding"}, {"binding", "graph", "node", "request"})
            or not isinstance(raw.get("binding"), str) or not _TOOL.fullmatch(raw["binding"])):
        raise ServiceError("INVALID_INPUT", "请选择有效的工具")
    binding = raw["binding"]
    if binding == workflow_stock.TOOL:
        schema, reason, candidate = workflow_stock.DEFINITION["parameters"], "", {}
    else:
        _, candidate, reason, _, _, _ = _snapshot(store, None, binding, {})
        if not candidate and not reason:
            raise ServiceError("TOOL_NOT_FOUND", "最近发现中无此工具，请重新测试与发现")
        schema = candidate.get("input")
    shape = analysis_tools.schema_outline(schema)
    info = {"inputs": _fields(shape), "notice": reason,
            "paths": (candidate.get("output_shape") or {}).get("paths", [])}
    if "graph" not in raw:
        return info

    graph = workflow_wiring.draft_graph(raw["graph"])
    key, request = raw["node"], raw["request"]
    nodes = {n["id"]: {"config": {}, **n["data"]} for n in graph["nodes"]}
    start = [name for name, n in nodes.items() if n.get("type") == "input"]
    if (not isinstance(key, str) or len(nodes) != len(graph["nodes"]) or len(start) != 1 or not values.dataflow(graph)
            or nodes.get(key, {}).get("type") != "tool" or nodes[key]["config"].get("binding") != binding):
        raise ServiceError("INVALID_WORKFLOW", "请保存变量流程中的工具节点后再预览")
    if not isinstance(request, dict) or set(request) - {"message", "parameters", "tools"}:
        raise ServiceError("INVALID_INPUT", "请检查测试输入")
    selected = request.get("tools")
    if selected is not None and (not isinstance(selected, list) or binding != workflow_stock.TOOL and binding not in selected):
        raise ServiceError("PERMISSION_DENIED", "本轮未选择此工具")
    message, params = request.get("message", ""), request.get("parameters", {})
    if not isinstance(params, dict) or not isinstance(message, str) or len(message) > 4000:
        raise ServiceError("INVALID_INPUT", "请检查测试需求与参数对象")
    entry = start[0]
    fields = nodes[entry]["config"]["fields"]
    values.fields({"fields": fields, "_input": True}, entry)
    data = {"message": message, **values.bind_fields(fields, params, entry)}
    known = {entry + "." + name: value for name, value in data.items()}
    config = nodes[key]["config"]
    values.validate_config("tool", config, key)
    errors, warnings = [], []
    try:
        source, mapped = _arguments(store, nodes, graph["edges"], key, True, errors, warnings)
        links = [edge for edge in graph["edges"] if edge["target"] == key and edge.get("input") == "source"]
        refs = [values.edge_reference(nodes[e["source"]], e) for e in links] if links else [
            ref for ref, _ in values.reference_requirements(nodes[key], set(), key)
        ]
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        raise ServiceError("INVALID_WORKFLOW", "请检查上游变量与连线") from None
    if selected is not None:
        for row in config.get("bindings", []):
            origin = nodes.get(row["source"].split(".")[0], {})
            if "path" in row and origin.get("type") == "tool":
                tool = origin["config"].get("binding")
                if tool != workflow_stock.TOOL and tool not in selected:
                    raise ServiceError("PERMISSION_DENIED", "本轮未选择字段来源工具")
    pending = list(dict.fromkeys(ref for ref in refs if ref not in known))
    sample = None
    if not errors and not pending and len(links) <= 1:
        bound = {"source": known[refs[0]]} if links else {}
        payload = values.tool_arguments(config, known, bound, key)
        sample = values.summarize(workflow_session.mask_files(payload, workflow_session.file_ids(fields, data)), structured=True)
        warnings.clear()
        mapped = {name: next((json_type for kind, json_type in JSON_TYPES.items() if values.matches_type(value, kind)), "null")
                  for name, value in payload.items()}
    if shape:
        _check_inputs(shape, mapped, errors, warnings)
    if pending:
        for row in config.get("bindings", []):
            if shape and row.get("missing") == "omit" and row["name"] in shape["required"]:
                warnings.append(f"{row['name']} 是必填项，字段缺失时省略将导致调用失败。")
            if shape and row.get("missing") == "null" and _conflict(["null"], shape["fields"].get(row["name"], [])):
                warnings.append(f"{row['name']} 不接受 null，请检查缺失策略。")
        warnings.append("未取得变量值：" + "、".join(pending) + "。请补充测试输入或调试上游节点。")
    return {**info, "source": source, "arguments": sample, "pending": pending, "errors": errors[:12], "warnings": warnings[:12]}
