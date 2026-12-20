"""Typed JSON mappings between a workflow's visible variables and a single read-only tool."""
import asyncio
import json
import re
import time

from ..agent_service.contracts import ServiceError
from . import mcp_layer, workflow_paths

CONFIG = {"binding", "bindings", "source", "contracts", "arguments", "outputs", "timeout", "retry", "on_error"}
_TYPES = {"string": "text", "number": "number", "integer": "number", "boolean": "boolean", "object": "object", "array": "list"}
_RECOVERABLE = {"CALL_TIMEOUT", "MCP_UNAVAILABLE", "TOOL_FAILED", "INVALID_TOOL_DATA", "WORKFLOW_TOOL_OUTPUT"}
_JSON_TYPES = {dict: "object", list: "array", str: "string", bool: "boolean", int: "integer", float: "number", type(None): "null"}


_LITERAL_NAMES = frozenset({"default", "defaultRaw", "value", "valueRaw", "editing"})
_UNFINISHED_KEY = re.compile(r'"([^"\\]{1,100})"\s*:')


def secret_name(name):
    compact = re.sub(r"[^a-z]", "", str(name).lower())
    return workflow_paths.sensitive(compact) or compact.endswith(("apikey", "accesstoken", "refreshtoken", "clientsecret", "password"))


def secret_content(value, *, raw=False):
    if isinstance(value, list):
        return any(secret_content(item, raw=raw) for item in value)
    if isinstance(value, dict):
        return any(secret_name(name) or secret_content(item, raw=raw) for name, item in value.items())
    if not isinstance(value, str):
        return False
    if re.search(r"(?i)\bBearer\s+\S+", value):
        return True
    if raw:
        try:
            return secret_content(json.loads(value))
        except (ValueError, RecursionError):
            return any(secret_name(name) for name in _UNFINISHED_KEY.findall(value))
    return False


def guard_legacy(data, key, *, unmapped, path=""):
    """Unmapped cards have no executor to validate their arbitrary, nested configuration."""
    from .workflow import NODES
    from .workflow_subgraph import NODE_TYPES
    from .workflow_values import error

    for field in ("legacy", "modelVersion"):
        if field in data and secret_content(data[field], raw=True):
            error(key, "旧版节点包含凭据，请移除后再保存，并在服务设置中配置授权", field=path + field)
    kind = data.get("type")
    # An unapplied replacement can carry a different type than the stored card.
    if "type" in data and (not isinstance(kind, str) or kind not in (NODE_TYPES if path else NODES)):
        unmapped = True
    config = data.get("config")
    direct = any(secret_name(name) for obj in (data, config) if isinstance(obj, dict) for name in obj)
    if direct or unmapped and secret_content(data, raw=True):
        error(key, "节点内含凭据，请清理原配置并在服务设置中配置授权", field=path + "config")
    body = config.get("body") if isinstance(config, dict) else None
    nodes = body.get("nodes") if isinstance(body, dict) else None
    if isinstance(nodes, list):
        for index, child in enumerate(nodes):
            nested = child.get("data") if isinstance(child, dict) else None
            if isinstance(nested, dict):
                guard_legacy(nested, key, unmapped="type" not in nested, path=f"{path}body.nodes.{index}.data.")


def guard_literals(value, key, path=""):
    """Reject credentials even in unfinished parameter mappings and nested subgraphs."""
    from .workflow_values import error, redact

    if isinstance(value, list):
        for index, part in enumerate(value):
            guard_literals(part, key, f"{path}{index}.")
    elif isinstance(value, dict):
        params = value.get("arguments")
        if isinstance(params, dict):
            for name, item in params.items():
                if not isinstance(item, dict) or not {"value", "template", "editing"}.intersection(item):
                    continue
                literal = {name: item}
                editing = item.get("editing")
                if (redact(literal) != literal or isinstance(editing, str) and
                        re.search(r'(?i)"(?:api[_-]?key|authorization|password|secret|(?:access[_-]?|refresh[_-]?)?token)"\s*:', editing)):
                    error(key, "请在服务设置中管理凭据，不要把密钥写入流程", field="arguments." + name)
        for name, part in value.items():
            if name in _LITERAL_NAMES:
                if (secret_name(value.get("name", "")) or
                        secret_content(part, raw=name in {"defaultRaw", "valueRaw", "editing"})):
                    error(key, "请在服务设置中管理凭据，不要把密钥写入流程",
                          field=path + name.removesuffix("Raw"))
            elif isinstance(part, (dict, list)):
                guard_literals(part, key, f"{path}{name}.")


def _path(path, key, field):
    from .workflow_values import error

    if not isinstance(path, list) or not 1 <= len(path) <= 8 or any(
        not (type(part) is int and 0 <= part <= 10000 or isinstance(part, str) and 1 <= len(part) <= 128)
        for part in path
    ):
        error(key, "字段路径需要 1 至 8 个对象字段名或非负数组索引", field=field)


def _declared(schema, part):
    if not isinstance(schema, dict):
        return {}
    if isinstance(part, str):
        return schema.get("properties", {}).get(part, schema.get("additionalProperties", {}))
    prefix = schema.get("prefixItems", [])
    return prefix[part] if part < len(prefix) else schema.get("items", {})


def _type(schema):
    kind = schema.get("type") if isinstance(schema, dict) else None
    return _TYPES.get(kind, "any") if isinstance(kind, str) else "any"


def validate(config, definition, key):
    from .workflow_values import REFERENCES, TYPES, error, redact, template_refs, valid_node_name

    for name, low, high in (("timeout", 1, 30), ("retry", 0, 2)):
        if name in config and (type(config[name]) is not int or not low <= config[name] <= high):
            error(key, f"{name} 须为 {low} 至 {high} 的整数", field=name)
    if "on_error" in config and config["on_error"] not in ({"mode": "branch"}, {"mode": "stop"}):
        error(key, "工具出错时请选择停止或异常分支", field="on_error")
    if "arguments" in config and config.get("source"):
        error(key, "请选择整对象或逐项映射，不能同时设置", field="arguments")
    if "source" in config and config["source"] != "" and (
            not isinstance(config["source"], str) or not REFERENCES.fullmatch(config["source"])):
        error(key, "请选择上游对象变量", field="source")
    outputs = config.get("outputs", [])
    if not isinstance(outputs, list) or len(outputs) > 16:
        error(key, "最多声明 16 个工具输出字段", field="outputs")
    names = {"value", "error"}
    for index, row in enumerate(outputs):
        field = f"outputs.{index}"
        if (not isinstance(row, dict) or set(row) != {"name", "type", "path"} or not valid_node_name(row["name"])
                or row["name"] in names or row["type"] not in (*TYPES, "any")):
            error(key, "输出名重复、保留或类型无效，请检查名称和类型", field=field)
        _path(row["path"], key, field)
        names.add(row["name"])
        schema = definition.get("output_schema")
        for part in row["path"]:
            if _type(schema) not in ("any", "object" if isinstance(part, str) else "list"):
                error(key, "输出路径与工具返回结构不匹配", field=field)
            schema = _declared(schema, part)
            if schema is False:
                error(key, "工具没有声明此输出字段", field=field)
        if row["type"] != "any" and _type(schema) not in ("any", row["type"]):
            error(key, "所选输出类型与工具声明不符", field=field)
    if "arguments" not in config:
        return
    arguments = config["arguments"]
    if not isinstance(arguments, dict) or len(arguments) > 40:
        error(key, "最多映射 40 个工具参数", field="arguments")
    inputs = definition.get("input_schema") or {}
    missing = set(inputs.get("required", [])) - arguments.keys()
    if missing:
        name = sorted(missing)[0]
        error(key, f"请填写必填参数 {name}", field="arguments." + name)
    fixed = {}
    for name, item in arguments.items():
        field = "arguments." + name
        if (not 1 <= len(name) <= 128 or name in ("__proto__", "prototype", "constructor") or not isinstance(item, dict)
                or set(item) not in ({"source"}, {"source", "path"}, {"value"}, {"template"})):
            error(key, "请为参数选择固定值、上游变量或模板", field=field)
        schema = _declared(inputs, name)
        if schema is False and not inputs.get("patternProperties"):
            error(key, f"工具不接受参数 {name}", field=field)
        if "source" in item:
            if not isinstance(item["source"], str) or not REFERENCES.fullmatch(item["source"]):
                error(key, f"请为 {name} 选择上游变量", field=field)
            if "path" in item:
                _path(item["path"], key, field)
        elif "template" in item:
            template_refs(item["template"], key, field)
            if _type(schema) not in ("text", "any"):
                error(key, f"模板只生成文本，参数 {name} 需要其他类型", field=field)
        else:
            fixed[name] = item["value"]
            if redact({name: item["value"]}) != {name: item["value"]}:
                error(key, "请在服务设置中管理凭据，不要把密钥写入流程", field=field)
            try:
                valid = mcp_layer._validator(inputs).evolve(schema=schema).is_valid(item["value"])
            except (RecursionError, LookupError, ValueError, TypeError, mcp_layer.Unresolvable):
                valid = False
            if not valid:
                error(key, f"固定值不符合工具参数 {name} 的类型或范围", field=field)
    if len(fixed) == len(arguments):
        try:
            mcp_layer.validate_data(inputs, fixed)
        except ServiceError:
            error(key, "固定参数组合不符合工具契约", field="arguments")


def references(config):
    from .workflow_values import VARIABLE

    for name, item in config["arguments"].items():
        if "source" in item:
            yield item["source"], "arguments." + name
        for ref in VARIABLE.findall(item.get("template", "")):
            yield ref, "arguments." + name


def validate_types(config, actual, definition, key):
    from .workflow_values import error

    for name, item in config["arguments"].items():
        if "source" not in item:
            continue
        path = item.get("path")
        expected = _type(_declared(definition.get("input_schema"), name))
        if path:
            expected = "object" if isinstance(path[0], str) else "list"
        got = actual[item["source"]]
        if expected != "any" and got not in (expected, "any"):
            error(key, f"参数 {name} 引用 {item['source']} 为 {got}，需要 {expected}", field="arguments." + name)


def _pick(value, path, key, field, *, output=False):
    from .workflow_values import error

    for part in path:
        if isinstance(value, dict) and isinstance(part, str) and part in value:
            value = value[part]
        elif isinstance(value, (list, tuple)) and type(part) is int and part < len(value):
            value = value[part]
        else:
            error(key, f"{field} 找不到字段或索引 {part}", "WORKFLOW_TOOL_OUTPUT" if output else "WORKFLOW_VALUE", field=field)
    return value


def arguments(config, values, key, *, trace=None):
    from .workflow_values import render_references, resolve

    result = {}
    for name, item in config["arguments"].items():
        kind = "source" if "source" in item else "value" if "value" in item else "template"
        entry = {"name": name, "mapping": kind, "state": "unavailable"}
        if kind == "source":
            entry.update(source=item["source"], depth=len(item.get("path", ())))
        if trace is not None:
            trace.append(entry)
        if "value" in item:
            result[name] = item["value"]
        elif "source" in item:
            result[name] = _pick(resolve(values, item["source"], key), item.get("path", ()), key, "arguments." + name)
        else:
            result[name] = render_references(item["template"], values, key)
        entry.update(state="resolved", type=_JSON_TYPES.get(type(result[name]), "JSON"))
    return result


def _output(config, raw, key):
    from .workflow_values import error, matches_type

    result = {"value": raw}
    for index, row in enumerate(config.get("outputs", [])):
        field = f"outputs.{index}"
        value = _pick(raw, row["path"], key, field, output=True)
        if row["type"] != "any" and not matches_type(value, row["type"]):
            error(key, f"工具返回的 {row['name']} 不符合声明类型", "WORKFLOW_TOOL_OUTPUT", field=field)
        result[row["name"]] = value
    return result


async def execute(engine, config, values, bound, budget, spec, key, *, trace=None):
    from .workflow_agent import receipt_keys
    from .workflow_values import read_tool, tool_arguments

    progress = budget.progress
    params = tool_arguments(config, values, bound, key, trace=trace)
    binding = config["binding"]
    progress.emit("workflow_tool_input", step=key, tool=binding,
                  fields={name: _JSON_TYPES.get(type(params[name]), "JSON") for name in receipt_keys(params)})
    for attempt in range(config.get("retry", 0) + 1):
        budget.check()
        remaining = budget.deadline - time.monotonic()
        try:
            try:
                async with asyncio.timeout(min(remaining, config.get("timeout", remaining))):
                    raw = await read_tool(engine, binding, params, budget, spec, key, attempt=attempt + 1)
            except TimeoutError:
                budget.check()
                raise ServiceError("CALL_TIMEOUT", "工具调用超时", True) from None
            budget.check()
            return _output(config, raw, key)
        except ServiceError as exc:
            if exc.code not in _RECOVERABLE:
                raise
            if (attempt < config.get("retry", 0) and exc.retryable and progress.tools < budget.limits["max_tool_calls"]
                    and budget.calls < budget.limits["max_calls"]):
                progress.retries[key] = attempt + 1
                progress.emit("adjustment", step=key, label=f"{exc.code} · 重试只读工具", tool=binding, attempt=attempt + 2)
                await asyncio.sleep(0.1 * (attempt + 1))
                continue
            if config.get("on_error", {}).get("mode") != "branch":
                raise
            return {"error": {"code": exc.code, "message": exc.message, "attempts": attempt + 1}}
