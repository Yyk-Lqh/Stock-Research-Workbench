"""Read-only dependency summaries. Never load remote code, probe endpoints or return graphs."""

import json
import re

from ..agent_service.analysis import identity
from ..agent_service.contracts import ServiceError, utcnow
from ..plugins import doctor
from ..plugins.contract import API_VERSION
from . import workflow_dependencies, workflow_tools, workflow_values

# Trigger registrations can pin a version older than the latest saved draft.
VERSIONS = """
WITH refs(flow, revision, origin) AS (
    SELECT id, revision, 'current' FROM workflow_definitions WHERE rowid IN (
        SELECT max(rowid) FROM workflow_definitions WHERE owner=:owner GROUP BY id)
    UNION ALL SELECT flow,revision,'schedule' FROM workflow_schedules WHERE owner=:owner AND next_at IS NOT NULL
    UNION ALL SELECT flow,revision,'webhook' FROM workflow_webhooks WHERE owner=:owner AND enabled=1
    UNION ALL SELECT flow,revision,'github' FROM workflow_integrations WHERE owner=:owner AND enabled=1
)
SELECT w.id,w.revision,group_concat(r.origin),json_extract(w.body,'$.name'),json_extract(w.body,'$.draft'),
       json_extract(w.body,'$.graph.nodes')
FROM workflow_definitions w JOIN refs r ON r.flow=w.id AND r.revision=w.revision
WHERE w.owner=:owner AND NOT EXISTS (SELECT 1 FROM workflow_deleted d WHERE d.owner=w.owner AND d.id=w.id)
GROUP BY w.rowid ORDER BY w.rowid DESC
"""


def _service_snapshot(store, sid, tool=None):
    profile = store.get("mcp", sid)
    settings = store.settings()
    roles = settings["agents"]
    granted = set(roles["main"]["tools"])
    tools = [{"name": name, "effect": profile["effects"].get(name, "unknown"), "main": f"{sid}:{name}" in granted}
             for name in profile["allowed_tools"] if tool is None or name == tool]

    contracts = {}
    with store.db() as con:
        discovery, reviews = workflow_tools._discovery(con, sid)
        for item in tools:
            name = item["name"]
            binding = f"{sid}:{name}"
            definition = workflow_tools._definition(profile, name, discovery, reviews)
            reason = definition["reason"]
            if not reason and not item["main"]:
                reason = "未分配给主 Agent"
            if not reason and not workflow_tools.TOOL_ID.fullmatch(binding):
                reason = "工具名称不符合工作流标识规则"
            contracts[name] = (definition["contract"], definition["reviewed"], reason)
            item.update(reviewed=definition["reviewed"], blocked=reason,
                        roles=[role for role, config in roles.items() if binding in config["tools"]])

    def uses_service(config):
        if tool:
            return f"{sid}:{tool}" in config["tools"]
        return any(binding.startswith(sid + ":") for binding in config["tools"])

    return {
        "id": sid,
        "name": profile["name"],
        "kind": "mcp",
        "enabled": profile["enabled"],
        "transport": profile["transport"],
        "timeout": profile["timeout_seconds"],
        "tools": tools,
        "roles": [role for role, config in roles.items() if uses_service(config)],
        **({} if tool else {"mail": settings["mail"]["mcp_server_id"] == sid}),
        "revision": identity(profile),
    }, contracts


def _compatibility(contracts, name, pins, sid):
    """Explain explicit bindings only. Do not expose the saved or current digests."""
    if name not in contracts:
        return {"status": "blocked", "message": "工具已移除或未授权"}
    current, reviewed, reason = contracts[name]
    if reason:
        return {"status": "blocked", "message": reason}
    expected = pins.get(f"{sid}:{name}") if isinstance(pins, dict) else None
    if not expected:
        return {"status": "unverified", "message": "未固定契约，需在画布校验"}
    if expected != current:
        return {"status": "changed", "message": "契约已变化，需重新绑定"}
    if not reviewed:
        return {"status": "unverified", "message": "无发现记录，调用时校验"}
    return {"status": "matched", "message": "已复核，契约一致"}


def plugin_details(store, pid):
    result = doctor.check(store.root)
    plugin = next((row for row in result["plugins"] if row["id"] == pid), None)
    if not plugin:
        raise ServiceError("NOT_FOUND", "插件已移除，请刷新目录")
    details = {
        key: plugin[key]
        for key in ("id", "kind", "label", "capabilities", "requires", "available", "problems", "github_url", "manifest_sha256", "module_digest")
        if key in plugin
    }
    details["api_version"] = API_VERSION
    if plugin["kind"] == "market_source":
        details["in_chain"] = pid in result["source_chain"]
        details["primary_candles"] = pid == result["candles_from"]
        details["chain_ok"] = result["ok"]
    return details


def matches(resource, data, typed):
    if data.get("enabled", True) is False:
        return []
    pid, kind = resource["id"], resource["kind"]
    node_type = data.get("type")
    if kind == "mcp":
        if node_type == "delivery" and resource["mail"]:
            return ["邮件配置"]
        if node_type == "retrieval" and not data.get("config", {}).get("binding") and "main" in resource["roles"]:
            return ["按主 Agent 授权动态选择"]
    links = []
    for source, name in workflow_dependencies.references(data, typed):
        if source == "mcp" and kind == "mcp" and name.startswith(pid + ":"):
            links.append(name.split(":", 1)[1])
        elif kind == source + "_renderer" and name == pid:
            links.append("指定渲染器" if "renderer" in data.get("config", {}) else "默认渲染器")
        elif source == "market" and kind == "market_source" and resource["in_chain"] and "candles" in resource["capabilities"]:
            links.append("日线候选来源")
    return links


def inspect(store, owner, category, pid, query=None):
    tool = None
    if query:
        if (category != "mcp" or set(query) != {"tool"} or len(query["tool"]) != 1
                or not re.fullmatch(r"[\w.-]{1,128}", query["tool"][0])):
            raise ServiceError("INVALID_INPUT", "请指定单个有效的 MCP 工具名称")
        tool = query["tool"][0]
    if category == "mcp":
        resource, contracts = _service_snapshot(store, pid, tool)
    elif category == "plugin":
        resource = plugin_details(store, pid)
    else:
        raise ServiceError("NOT_FOUND", "未知的资源类型")
    flows = []
    if resource["kind"] in ("mcp", "chart_renderer", "report_renderer", "market_source"):
        with store.db() as con:
            for fid, rev, origins, name, draft, raw in con.execute(VERSIONS, {"owner": owner}):
                nodes = json.loads(raw or "[]")
                typed = workflow_values.dataflow({"nodes": nodes})
                hits = []
                for node in nodes:
                    data = node["data"]
                    if tool:
                        refs = workflow_dependencies.references(data, typed)
                        links = [tool] if ("mcp", f"{pid}:{tool}") in refs else []
                    else:
                        links = matches(resource, data, typed)
                    if links:
                        hit = {"id": node["id"], "label": data.get("label") or node["id"], "uses": links}
                        if category == "mcp" and data.get("type") in ("analysis", "tool", "retrieval"):
                            config = data.get("config", {})
                            if data.get("type") != "retrieval" or config.get("binding"):
                                hit["compatibility"] = {name: _compatibility(contracts, name, config.get("contracts"), pid)
                                                        for name in links}
                        if tool:
                            hit["reference"] = "agent" if data.get("type") == "analysis" else "direct"
                        hits.append(hit)
                if hits:
                    flows.append({"id": fid, "name": name, "revision": rev, "origins": origins.split(","), "draft": bool(draft), "nodes": hits})
    return {"resource": resource, "flows": flows, "checked_at": utcnow().isoformat()}


def reviewed_change(store, sid, change, *, delete=False):
    """Re-read under the store lock. Never overwrite concurrent edits from a cached card."""
    required = {"expected_revision"} if delete else {"enabled", "expected_revision"}
    if set(change) != required or (not delete and type(change["enabled"]) is not bool):
        raise ServiceError("INVALID_INPUT", "服务状态无效")
    with store.lock:
        profile = store.get("mcp", sid)
        if change["expected_revision"] != identity(profile):
            raise ServiceError("CONFIG_CONFLICT", "服务配置已有变化，请重新检查后再确认")
        if delete:
            store.delete("mcp", sid)
            return {"status": "deleted"}
        return store.put("mcp", {**profile, "enabled": change["enabled"]}, sid)
