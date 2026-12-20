"""Create ungranted MCP profiles from project-owned connection templates."""
import sys
from pathlib import Path

from ..agent_service.contracts import ServiceError
from .workflow_paths import outline

FINANCE_ARGS = ["-I", "-m", "mcp_server.finance_context"]


def _finance_file(value):
    from mcp_server.finance_context import load_data

    if not isinstance(value, str) or not value.strip() or len(value) > 2000 or any(ch in value for ch in "\r\n\x00"):
        raise ServiceError("INVALID_INPUT", "请填写本机 JSON 文件的绝对路径")
    path = Path(value.strip())
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or path.suffix.lower() != ".json":
        raise ServiceError("INVALID_INPUT", "请填写本机 JSON 文件的绝对路径")
    try:
        path = path.resolve(strict=True)
        if str(path).startswith(("\\\\", "//")) or not path.is_file():
            raise OSError()
        load_data(path)
    except (OSError, RuntimeError):
        raise ServiceError("FINANCE_SOURCE_FILE", "无法读取本机资料文件，请检查路径和读取权限") from None
    except ValueError:
        raise ServiceError("FINANCE_SOURCE_FORMAT", "资料文件格式无效，请按 JSON 模板检查字段、时间和数值，文件须在 1 MiB 内") from None
    return path


def create_local_finance(store, raw):
    source = raw.get("source")
    if source == "demo" and set(raw) == {"source"}:
        args = [*FINANCE_ARGS, "--demo"]
        name = "本地金融资料（示例）"
    elif source == "file" and set(raw) == {"source", "path"}:
        path = _finance_file(raw["path"])
        args = [*FINANCE_ARGS, "--data", str(path)]
        name = f"本地金融资料 · {path.stem}"[:100]
    else:
        raise ServiceError("INVALID_INPUT", "请选择合成示例或一个本机 JSON 文件")
    with store.lock:
        for profile in store.list("mcp"):
            if (profile["transport"] == "stdio" and profile["command"] == sys.executable and profile["args"] == args
                    and not profile["env_keys"]):
                return profile, False
        profile = store.put("mcp", {"name": name, "transport": "stdio", "command": sys.executable,
                                    "args": args, "timeout_seconds": 30})
        return profile, True


def open_api_mock(store, body):
    """先检查接口，确认相同文件指纹后再建立无授权的本地配置。"""
    from mcp_server.openapi_mock import DEMO, SpecError, load, permitted_port

    if not isinstance(body, dict) or set(body) - {"path", "sha256", "local_get"} or type(body.get("local_get", False)) is not bool:
        raise ServiceError("INVALID_INPUT", "请选择内置示例或本机 OpenAPI 文件")
    raw = body.get("path")
    path = DEMO
    args = ["-I", "-m", "mcp_server.openapi_mock"]
    port = None
    if body.get("local_get"):
        port = permitted_port()
        if not port:
            raise ServiceError("PERMISSION_DENIED", "未许可本机测试端口，请在启动控制台前设置 STOCK_PREDICT_MAILER_OPENAPI_TEST_PORT")
        args.extend(["--port", str(port)])
    try:
        if "path" in body:
            if not isinstance(raw, str) or not 1 <= len(raw) <= 2000 or any(c in raw for c in "\r\n\0"):
                raise ServiceError("INVALID_INPUT", "请填写本机规范文件的绝对路径")
            path = Path(raw)
            if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or path.suffix.lower() not in (".json", ".yaml", ".yml"):
                raise ServiceError("INVALID_INPUT", "请选择本机 JSON 或 YAML 规范文件")
            path = path.resolve(strict=True)
            if str(path).startswith(("\\\\", "//")) or not path.is_file() or path.suffix.lower() not in (".json", ".yaml", ".yml"):
                raise OSError()
            args.extend(["--file", str(path)])
        digest, operations = load(path, port=port)
    except (OSError, RuntimeError):
        raise ServiceError("OPENAPI_FILE", "无法读取本机 OpenAPI 文件，请检查路径与权限") from None
    except SpecError as error:
        raise ServiceError("OPENAPI_SCHEMA", str(error)) from None

    if "sha256" not in body:
        return {**({"port": port} if port else {}), "sha256": digest, "operations": [
            {"name": name, "path": op.route, "parameters": op.locations, "required": op.tool.inputSchema["required"],
             "input_types": {key: field["type"] for key, field in op.tool.inputSchema["properties"].items()},
             "output_paths": outline({"properties": {"data": op.tool.outputSchema["properties"]["data"]}})}
            for name, op in operations.items()
        ]}
    if body["sha256"] != digest:
        raise ServiceError("CONFIG_CONFLICT", "规范文件或目标已变化，请重新预览")
    args.extend(["--sha256", digest])
    with store.lock:
        for profile in store.list("mcp"):
            if (profile["transport"] == "stdio" and profile["command"] == sys.executable and profile["args"] == args
                    and not profile["env_keys"]):
                return {"profile": profile, "created": False}
        label = "内置示例" if path == DEMO else path.stem[:55]
        mode = f"本机 GET {port}" if port else "模拟"
        profile = store.put("mcp", {"name": f"OpenAPI {mode} · {label} · {digest[:8]}", "transport": "stdio",
                                    "command": sys.executable, "args": args, "timeout_seconds": 30})
        return {"profile": profile, "created": True}
