"""默认返回固定示例。显式授权后可查询单一本机测试端口，不访问规范中的服务地址。"""
import argparse
import asyncio
import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx
import yaml
from jsonschema import Draft202012Validator, SchemaError, ValidationError
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from stock_predict_mailer.naming import env

DEMO = Path(__file__).with_name("openapi_example.yaml")
LIMIT = 128 * 1024
GET_TIMEOUT = 3
NAME = re.compile(r"[A-Za-z_][\w.-]{0,63}", re.ASCII)
SENSITIVE = re.compile(r"(?i)password|secret|api[_-]?key|token|authorization|cookie|private[_-]?key|bearer\s+")
SCALARS = ("string", "boolean", "integer", "number")


class SpecError(ValueError):
    """只包含可安全返回给界面的中文说明。"""


def permitted_port():
    raw = env("OPENAPI_TEST_PORT")
    if re.fullmatch(r"[1-9][0-9]{3,4}", raw) and 1024 <= int(raw) <= 65535 and int(raw) not in (8766, 8767):
        return int(raw)
    return None


def _check_path(path):
    if any(segment in (".", "..") for segment in path.split("/")) or "//" in path:
        raise SpecError("请移除相对目录与连续斜线")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if type(key) is int:
            key = str(key)  # YAML 中未加引号的 200
        if not isinstance(key, str) or key in result:
            raise SpecError("规范中有重复或非字符串字段名")
        result[key] = value
    return result


class _Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return _unique(self.construct_pairs(node, deep))


def _yaml(raw):
    depth = 0
    for event in yaml.parse(raw, Loader=_Loader):
        if getattr(event, "anchor", None) or getattr(event, "tag", None):
            raise SpecError("请移除 YAML 标签、锚点和别名")
        if isinstance(event, yaml.events.CollectionStartEvent):
            depth += 1
            if depth > 24:
                raise SpecError("规范嵌套过深")
        if isinstance(event, yaml.events.CollectionEndEvent):
            depth -= 1
    loader = _Loader(raw)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def _check(value, depth=0):
    if depth > 24:
        raise SpecError("规范嵌套过深")
    if isinstance(value, dict):
        for name, item in value.items():
            if name.startswith("$") or SENSITIVE.search(name) or name in ("__proto__", "prototype", "constructor"):
                raise SpecError("请移除 Schema 引用、敏感或保留字段")
            _check(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check(item, depth + 1)
    elif isinstance(value, str) and SENSITIVE.search(value):
        raise SpecError("请移除凭据及敏感字段")


def _schema(value):
    kind = value["type"]
    allowed = {"type", "description", "title"}
    if kind in SCALARS:
        allowed.add("enum")
        if kind in ("number", "integer"):
            allowed.update(("minimum", "maximum"))
        if kind == "string":
            allowed.update(("minLength", "maxLength"))
    elif kind == "object":
        allowed.update(("properties", "required", "additionalProperties"))
        if value.get("additionalProperties", False) is not False:
            raise SpecError("对象不接受额外属性")
    elif kind == "array":
        allowed.update(("items", "minItems", "maxItems"))
    else:
        raise SpecError("不支持此 Schema 类型")
    if set(value) - allowed:
        raise SpecError("仅接受内联类型、枚举、长度、范围、对象与数组约束")
    schema = {k: v for k, v in value.items() if k not in ("description", "title")}
    if kind == "object":
        schema["properties"] = {k: _schema(v) for k, v in value["properties"].items()}
        schema["additionalProperties"] = False
        if set(value.get("required", [])) - schema["properties"].keys():
            raise SpecError("必填字段须在对象的属性中声明")
    elif kind == "array":
        schema["items"] = _schema(value["items"])
    for lower, upper in (("minimum", "maximum"), ("minLength", "maxLength"), ("minItems", "maxItems")):
        if lower in schema and upper in schema:
            low, high = schema[lower], schema[upper]
            if low > high or kind == "integer" and math.ceil(low) > math.floor(high):
                raise SpecError("范围或长度约束没有可用值")
    if "enum" in schema:
        validator = Draft202012Validator({k: v for k, v in schema.items() if k != "enum"})
        if not any(validator.is_valid(item) for item in schema["enum"]):
            raise SpecError("枚举中没有符合类型和范围的值")
    return schema


@dataclass
class Operation:
    tool: types.Tool
    route: str
    locations: dict
    example: object
    port: int | None = None

    def _request(self, arguments):
        try:
            json.dumps(arguments, allow_nan=False, ensure_ascii=False).encode()
            Draft202012Validator(self.tool.inputSchema).validate(arguments)
        except (ValidationError, TypeError, ValueError, RecursionError, OverflowError):
            raise SpecError("请检查请求参数的名称、类型和取值范围") from None
        _check(arguments)
        path, query, headers = self.route, {}, {}
        for name, value in arguments.items():
            part = self.locations[name]
            if self.tool.inputSchema["properties"][name]["type"] == "integer":
                value = int(value)
            text = str(value).lower() if isinstance(value, bool) else str(value)
            if len(text) > 1024 or any(c in text for c in "\r\n\0"):
                raise SpecError("参数过长或包含控制字符")
            if part == "path":
                if self.port and not re.fullmatch(r"[a-zA-Z0-9_.-]+", text):
                    raise SpecError("本机 GET 路径参数仅接受字母、数字、点、短横线和下划线")
                path = path.replace("{" + name + "}", quote(text, safe=""))
            elif part == "query":
                query[name] = text
            else:
                headers[name] = text
        if self.port:
            _check_path(path)
        return path + ("?" + urlencode(query) if query else ""), headers

    def run(self, arguments):
        if self.port:
            raise SpecError("本机 GET 不能回退到固定示例")
        path, headers = self._request(arguments)
        return {"synthetic": True, "source": "本地 OpenAPI 固定示例，不代表真实查询结果",
                "request": {"method": "GET", "path": path, "headers": headers},
                "data": self.example}

    async def get(self, arguments):
        if not self.port or self.port != permitted_port():
            raise SpecError("本机测试端口未获许可")
        try:
            path, headers = self._request(arguments)
            if len(path) > 8192:
                raise SpecError("请求路径过长")
            raw = bytearray()
            async with asyncio.timeout(GET_TIMEOUT), httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=GET_TIMEOUT) as client:
                async with client.stream("GET", f"http://127.0.0.1:{self.port}{path}", headers={**headers, "Accept-Encoding": "identity"}) as reply:
                    media = reply.headers.get("content-type", "").partition(";")[0].strip().lower()
                    if reply.status_code != 200 or media != "application/json" or reply.headers.get("content-encoding", "identity") != "identity":
                        raise SpecError("仅接受未压缩的 200 JSON 响应")
                    async for block in reply.aiter_raw():
                        if len(raw) + len(block) > LIMIT:
                            raise SpecError("响应不能超过 128 KiB")
                        raw.extend(block)
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            _check(data)
            json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
            Draft202012Validator(self.tool.outputSchema["properties"]["data"]).validate(data)
        except SpecError:
            raise
        except (httpx.HTTPError, OSError, TypeError, ValueError, RecursionError, ValidationError, OverflowError):
            raise SpecError("本机 GET 失败，请检查连接、超时及 JSON 响应契约") from None
        return {"synthetic": True, "source": "本机 HTTP 测试数据，不代表真实行情", "data": data}


def _compile(route, entry, port):
    if not re.fullmatch(r"/[A-Za-z0-9_./{}-]{0,199}", route) or route.startswith("//"):
        raise SpecError("请提供本地相对接口路径")
    if set(entry) - {"get", "parameters", "description", "summary"} or "get" not in entry:
        raise SpecError("仅接受 GET 操作")
    operation = entry["get"]
    name = operation["operationId"]
    if not NAME.fullmatch(name) or name in ("__proto__", "constructor", "prototype") or operation.get("security") or "requestBody" in operation:
        raise SpecError("请填写有效 operationId，移除鉴权要求与请求体")
    fields, required, locations = {}, [], {}
    for param in entry.get("parameters", []) + operation.get("parameters", []):
        key, part = param["name"], param["in"]
        if key in ("__proto__", "prototype", "constructor") or not NAME.fullmatch(key) or key.lower() in {item.lower() for item in fields} or len(fields) >= 40:
            raise SpecError("最多 40 个参数，使用不重复的英文标识")
        if part not in ("path", "query", "header") or param["schema"]["type"] not in SCALARS:
            raise SpecError("只接受路径、查询和请求头标量参数")
        style = "form" if part == "query" else "simple"
        if ("content" in param or param.get("style", style) != style or param.get("allowReserved", False) is not False
                or type(param.get("explode", False)) is not bool):
            raise SpecError("请使用默认标量编码，查询参数为 form，路径与请求头为 simple")
        if port and part == "header" and key.lower() != "x-region":
            raise SpecError("本机 GET 只允许 X-Region 测试请求头")
        if type(param.get("required", False)) is not bool or part == "path" and not param.get("required"):
            raise SpecError("路径参数须为必填")
        if param.get("required"):
            required.append(key)
        locations[key] = part
        fields[key] = {**_schema(param["schema"]), "description": {"path": "路径", "query": "查询", "header": "请求头"}[part]}
    placeholders = re.findall(r"\{([^{}]+)\}", route)
    if set(placeholders) != {k for k, v in locations.items() if v == "path"} or route.count("{") != len(placeholders) or route.count("}") != len(placeholders):
        raise SpecError("路径占位符与参数定义不一致")
    content = operation["responses"]["200"]["content"]["application/json"]
    schema = _schema(content["schema"])
    inputs = {"type": "object", "properties": fields, "required": required, "additionalProperties": False}
    outputs = {"type": "object", "required": ["source", "synthetic", "request", "data"],
               "properties": {"source": {"type": "string"}, "synthetic": {"type": "boolean", "const": True},
                              "request": {"type": "object"}, "data": schema}}
    if port:
        _check_path(route)
        outputs["required"].remove("request")
        del outputs["properties"]["request"]
    for value in (inputs, outputs):
        Draft202012Validator.check_schema(value)
    if not port or "example" in content:
        Draft202012Validator(schema).validate(content["example"])
    description = f"本机 GET {route}，仅限测试数据" if port else f"本地模拟 GET {route}，仅返回固定测试数据"
    tool = types.Tool(name=name, description=description, inputSchema=inputs, outputSchema=outputs,
                      annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
    return Operation(tool, route, locations, content.get("example"), port)


def load(path, *, port=None):
    if port is not None and (not port or port != permitted_port()):
        raise SpecError("未许可此本机测试端口")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise SpecError("规范不能超过 128 KiB")
    try:
        text = raw.decode("utf-8-sig")
        doc = json.loads(text, object_pairs_hook=_unique) if path.suffix.lower() == ".json" else _yaml(text)
        _check(doc)
        json.dumps(doc, allow_nan=False, ensure_ascii=False).encode()
        if not re.fullmatch(r"3\.[01]\.\d+", doc["openapi"]) or doc.get("security"):
            raise SpecError("仅支持无需鉴权的 OpenAPI 3.0 或 3.1")
        if not 1 <= len(doc["paths"]) <= 20:
            raise SpecError("请提供 1 至 20 个 GET 接口")
        operations = {}
        for route, entry in doc["paths"].items():
            op = _compile(route, entry, port)
            if op.tool.name in operations:
                raise SpecError("operationId 重复")
            operations[op.tool.name] = op
    except SpecError:
        raise
    except (LookupError, TypeError, AttributeError, RecursionError, ValueError, yaml.YAMLError,
            SchemaError, ValidationError, OverflowError):
        raise SpecError("请检查 UTF-8 格式、接口参数、200 JSON 响应的 schema 及匹配的 example") from None
    # 旧模拟配置仍使用原始文件摘要。测试服务的预览和启动同时绑定目标与文件。
    return hashlib.sha256((f"GET:{port}\0".encode() if port else b"") + raw).hexdigest(), operations


async def serve(operations):
    server = Server("openapi-local-get" if any(op.port for op in operations.values()) else "openapi-local-mock")

    @server.list_tools()
    async def tools():
        return [op.tool for op in operations.values()]

    @server.call_tool()
    async def call(name, arguments):
        op = operations[name]
        return await op.get(arguments) if op.port else op.run(arguments)

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本地 OpenAPI 只读测试服务", allow_abbrev=False)
    parser.add_argument("--port", type=int)
    parser.add_argument("--file", type=Path, default=DEMO)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    digest, operations = load(args.file, port=args.port)
    if digest != args.sha256:
        parser.error("规范已变化，请重新导入并复核")
    asyncio.run(serve(operations))
