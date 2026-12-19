"""Official MCP SDK sessions, discovery and deny-by-default execution."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import timedelta
from functools import lru_cache

import httpx
from jsonschema import Draft202012Validator, ValidationError
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from referencing.exceptions import Unresolvable

from ..agent_service.contracts import ServiceError, decode

# SDK diagnostics can contain raw provider messages. Export sanitized codes only.
_sdk_log = logging.getLogger("mcp")
_sdk_log.addHandler(logging.NullHandler())
_sdk_log.propagate = False


def bounded(value):
    try:
        raw = json.dumps(value, allow_nan=False, ensure_ascii=False)
        if len(raw.encode()) > 1024 * 1024:
            raise ValueError()
    except (ValueError, TypeError, RecursionError):
        raise ServiceError("INVALID_TOOL_DATA", "外部数据不是有限 JSON 或超过 1 MiB") from None
    return value


def unique_tools(tools):
    if len({tool["name"] for tool in tools}) != len(tools):
        raise ServiceError("INVALID_TOOL_SCHEMA", "同一 MCP 服务返回重名工具，请修正服务后重新发现")
    return tools


def _check_read(profile, current, *, tool=None, uri=None):
    if (not current or not current["enabled"] or current.get("analysis_revision") != profile.get("analysis_revision")
            or tool is not None and (tool not in current["allowed_tools"] or current["effects"].get(tool) != "read")
            or uri is not None and uri not in current["allowed_resources"]):
        raise ServiceError("PERMISSION_DENIED", "调用期间服务连接或读取授权已变化，已停止使用该结果")


def _reviewed_read(store, profile, name, *, expected=..., live=...):
    """Check a direct read against the review in force before connecting.

    Legacy services without discovery retain whitelist-only reads. Never let a
    delayed live response revoke a newer review made while it was in flight.
    """
    from . import analysis_tools

    sid = profile["id"]
    with store.db() as con:
        # Read grants and the contract in the same snapshot. No connection is
        # held over session setup, tool execution or a caller's callback.
        con.execute("BEGIN")
        if expected is not ...:
            row = con.execute("SELECT body FROM profiles WHERE kind='mcp' AND id=?", (sid,)).fetchone()
            _check_read(profile, json.loads(row[0]) if row else None, tool=name)
        discovery = analysis_tools._state(con, "analysis-tool-discovery:" + sid, {})
        if not discovery and expected in (..., None):
            return None
        reviews = analysis_tools._state(con, "analysis-tool-review:" + sid, {})
        contract = reviews.get(name)
        if (discovery.get("revision") != profile.get("analysis_revision", "") or discovery.get("error")
                or not contract or discovery.get("tools", {}).get(name, {}).get("contract") != contract):
            raise ServiceError("PERMISSION_DENIED", "请重新测试与发现并复核此只读工具")
        if expected is not ... and contract != expected:
            raise ServiceError("TOOL_CONTRACT_CHANGED", "调用期间工具契约已更新，请重新核对")
        if live is ... or live is not None and analysis_tools._contract(live) == contract:
            return contract
        analysis_tools.invalidate_review(con, sid, name, discovery, reviews, removed=live is None)
    if live is None:
        raise ServiceError("TOOL_NOT_FOUND", "服务已移除此工具，请重新测试与发现")
    raise ServiceError("TOOL_CONTRACT_CHANGED", "工具用途或参数已变更，请重新测试与发现并复核")


_SENSITIVE = re.compile(r"(?i)(?:password|secret|api[_-]?key|token|authorization|cookie|private[_-]?key|bearer\s+)")


def public_schema(schema):
    """Project schema metadata for the editor/model. Always validate against the original."""
    def project(value, sensitive=False):
        if isinstance(value, list):
            return [project(child, sensitive) for child in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            if key in ("properties", "$defs", "patternProperties", "definitions") and isinstance(item, dict):
                result[key] = {k: project(v, sensitive or bool(_SENSITIVE.search(k))) for k, v in item.items()}
            elif key in ("examples", "example", "$comment") or key.startswith("x-"):
                continue
            elif key in ("default", "enum", "const", "description", "title") and (sensitive or _SENSITIVE.search(json.dumps(item))):
                continue
            else:
                result[key] = project(item, sensitive)
        return result
    return project(schema)


def _compile_schema(raw):
    schema = json.loads(raw)

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("$ref", "$dynamicRef") and (not isinstance(item, str) or not item.startswith("#")):
                    raise ServiceError("INVALID_TOOL_SCHEMA", "不接受会触发外部取数的 Schema 引用")
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    try:
        walk(schema)
    except RecursionError:
        raise ServiceError("INVALID_TOOL_SCHEMA", "工具 Schema 嵌套过深") from None
    try:
        Draft202012Validator.check_schema(schema)
        return Draft202012Validator(schema)
    except Exception:
        raise ServiceError("INVALID_TOOL_SCHEMA", "工具 Schema 不合法") from None


# Immutable serialized keys isolate mutations. Do not retain very large schemas.
_cached_validator = lru_cache(maxsize=64)(_compile_schema)


def _validator(schema):
    raw = json.dumps(bounded(schema), ensure_ascii=False)
    return (_cached_validator if len(raw) <= 16384 else _compile_schema)(raw)


def schema_check(schema):
    _validator(schema)


def validate_data(schema, data):
    try:
        _validator(schema).validate(bounded(data))
    except (ValidationError, TypeError, ValueError, RecursionError, LookupError, Unresolvable):
        raise ServiceError("INVALID_TOOL_DATA", "工具输入或返回数据不符合 Schema") from None


def exception_code(exc):
    # SDK task groups wrap transport failures. Never expose provider messages.
    children = getattr(exc, "exceptions", ())
    if children:
        codes = [exception_code(e) for e in children]
        return "AUTH_FAILED" if "AUTH_FAILED" in codes else "CALL_TIMEOUT" if "CALL_TIMEOUT" in codes else "MCP_UNAVAILABLE"
    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None) in (401, 403):
        return "AUTH_FAILED"
    return "CALL_TIMEOUT" if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower() else "MCP_UNAVAILABLE"


def service_error(exc):
    if isinstance(exc, ServiceError):
        return exc
    for child in getattr(exc, "exceptions", ()):
        result = service_error(child)
        if result:
            return result
    return None


class MCPLayer:
    def __init__(self, store):
        self.store = store

    @asynccontextmanager
    async def session(self, sid, expected_endpoint=None):
        from ..mail_core.bindings import endpoint_snapshot
        with self.store.lock:
            profile = self.store.get("mcp", sid)
            secrets = self.store.secret("mcp", sid)
            if expected_endpoint is not None and endpoint_snapshot(self.store, sid) != expected_endpoint:
                raise ServiceError("MAIL_ENDPOINT_CHANGED", "MCP 实际会话端点与冻结绑定不同")
        if not profile["enabled"]:
            raise ServiceError("SERVICE_DISABLED", "MCP 服务已停用")
        try:
            async with asyncio.timeout(profile["timeout_seconds"]), AsyncExitStack() as stack:
                if profile["transport"] == "stdio":
                    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "COMSPEC", "PATHEXT", "USERPROFILE") if k in os.environ}
                    env.update(secrets.get("env", {}))
                    if "mcp_server.openapi_mock" in profile["args"] and "--port" in profile["args"]:
                        from mcp_server.openapi_mock import permitted_port

                        port = permitted_port()
                        index = profile["args"].index("--port")
                        if not port or profile["args"][index + 1:index + 2] != [str(port)] or secrets:
                            raise ServiceError("PERMISSION_DENIED", "本机 GET 测试端口未获许可，请检查控制台设置")
                        env["STOCK_PREDICT_MAILER_OPENAPI_TEST_PORT"] = str(port)
                    errlog = stack.enter_context(open(os.devnull, "w"))
                    streams = await stack.enter_async_context(stdio_client(
                        StdioServerParameters(command=profile["command"], args=profile["args"], env=env), errlog=errlog))
                else:
                    headers = {"Authorization": "Bearer " + secrets["auth_token"]} if secrets.get("auth_token") else {}
                    http = await stack.enter_async_context(httpx.AsyncClient(headers=headers, timeout=profile["timeout_seconds"],
                                                                            follow_redirects=False, trust_env=False))
                    streams = await stack.enter_async_context(streamable_http_client(profile["url"], http_client=http))
                client = await stack.enter_async_context(ClientSession(streams[0], streams[1],
                                                                     read_timeout_seconds=timedelta(seconds=profile["timeout_seconds"])))
                info = await client.initialize()
                yield client, info, profile
        except ServiceError:
            raise
        except Exception as exc:
            nested = service_error(exc)
            if nested:
                raise nested from None
            code = exception_code(exc)
            raise ServiceError(code, {"AUTH_FAILED": "MCP 认证失败", "CALL_TIMEOUT": "MCP 调用超时"}.get(code, "MCP 连接或调用失败"), code != "AUTH_FAILED") from None

    async def pages(self, method):
        cursor, result = None, []
        for _ in range(10):
            page = await method(cursor=cursor)
            data = page.model_dump(mode="json", by_alias=True)
            result.extend(data.get("tools", data.get("resources", [])))
            cursor = data.get("nextCursor")
            if not cursor:
                return result
        raise ServiceError("MCP_LIMIT", "发现结果超过 10 页上限")

    async def discover(self, sid):
        async with self.session(sid) as (client, info, _):
            tools = await self.pages(client.list_tools) if info.capabilities.tools else []
            resources = await self.pages(client.list_resources) if info.capabilities.resources else []
            for tool in unique_tools(tools):
                schema_check(tool["inputSchema"])
                if tool.get("outputSchema"):
                    schema_check(tool["outputSchema"])
            return bounded({"status": "ok", "tools": tools, "resources": resources,
                            "protocol_version": info.protocolVersion, "server": info.serverInfo.model_dump(mode="json")})

    async def call(self, sid, name, arguments, *, effect="read", role_tools=None, expected_endpoint=None, before_call=None,
                   check_contract=None):
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise ServiceError("INVALID_TOOL_DATA", "请选择工具并提交 JSON 参数对象")
        profile = self.store.get("mcp", sid)
        if name not in profile["allowed_tools"] or profile["effects"].get(name, "deny") != effect:
            raise ServiceError("PERMISSION_DENIED", "工具未授权或副作用类型不匹配")
        if role_tools is not None and sid + ":" + name not in role_tools:
            raise ServiceError("PERMISSION_DENIED", "此 Agent 未获该工具权限")
        if effect == "email":
            policy = self.store.settings()["mail"]
            if policy["transport"] != "mcp" or policy["mcp_server_id"] != sid or policy["mcp_tool"] != name:
                raise ServiceError("PERMISSION_DENIED", "不在邮件授权服务范围内")
            if arguments.get("recipient") not in policy["recipient_allowlist"]:
                raise ServiceError("PERMISSION_DENIED", "收件人未授权")
        direct_read = effect == "read" and check_contract is None
        expected = _reviewed_read(self.store, profile, name) if direct_read else None
        async with self.session(sid, expected_endpoint) as (client, _, _):
            tools = unique_tools(await self.pages(client.list_tools))
            tool = next((t for t in tools if t["name"] == name), None)
            if check_contract is not None:
                check_contract(tool)
            elif direct_read:
                _reviewed_read(self.store, profile, name, expected=expected, live=tool)
            if tool is None:
                raise ServiceError("TOOL_NOT_FOUND", "服务未提供此工具")
            validate_data(tool["inputSchema"], arguments)
            if effect == "email":
                from ..mail_core.bindings import endpoint_snapshot
                current = self.store.get("mcp", sid)
                policy = self.store.settings()["mail"]
                if (not current["enabled"] or name not in current["allowed_tools"] or current["effects"].get(name) != "email"
                        or policy["transport"] != "mcp" or policy["mcp_server_id"] != sid or policy["mcp_tool"] != name
                        or arguments.get("recipient") not in policy["recipient_allowlist"]):
                    raise ServiceError("PERMISSION_DENIED", "工具发现期间邮件授权已撤销")
                if expected_endpoint is not None and endpoint_snapshot(self.store, sid) != expected_endpoint:
                    raise ServiceError("MAIL_ENDPOINT_CHANGED", "工具发现期间 MCP 端点变化")
            elif not direct_read:
                _check_read(profile, self.store.get("mcp", sid), tool=name)
            if before_call is not None:
                before_call()
            if direct_read:
                _reviewed_read(self.store, profile, name, expected=expected)
            elif effect == "read" and before_call is not None:
                _check_read(profile, self.store.get("mcp", sid), tool=name)
            response = await client.call_tool(name, arguments)
            if response.isError:
                raise ServiceError("TOOL_FAILED", "外部工具执行失败")
            result = response.structuredContent
            if result is None and len(response.content) == 1 and response.content[0].type == "text":
                result = decode(response.content[0].text.encode())
            if not isinstance(result, dict):
                raise ServiceError("INVALID_TOOL_DATA", "工具须提供结构化内容或单个 JSON text 对象")
            if tool.get("outputSchema"):
                validate_data(tool["outputSchema"], result)
            bounded(result)
        # Include session cleanup in the untrusted interval. Writes have their
        # own durable receipt and must not be retried after a late revocation.
        if direct_read:
            _reviewed_read(self.store, profile, name, expected=expected)
        elif effect == "read":
            _check_read(profile, self.store.get("mcp", sid), tool=name)
        return result

    async def read(self, sid, uri):
        profile = self.store.get("mcp", sid)
        if uri not in profile["allowed_resources"]:
            raise ServiceError("PERMISSION_DENIED", "资源 URI 未授权")
        async with self.session(sid) as (client, _, _):
            _check_read(profile, self.store.get("mcp", sid), uri=uri)
            result = await client.read_resource(uri)
            data = bounded(result.model_dump(mode="json", by_alias=True))
        _check_read(profile, self.store.get("mcp", sid), uri=uri)
        if not isinstance(data, dict) or not isinstance(data.get("contents"), list):
            raise ServiceError("INVALID_TOOL_DATA", "资源结果缺少内容列表")
        if any(not isinstance(item, dict) or item.get("uri") != uri for item in data["contents"]):
            raise ServiceError("PERMISSION_DENIED", "资源结果与本次获准读取的 URI 不一致")
        return data
