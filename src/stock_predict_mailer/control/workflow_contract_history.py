"""Bounded, revision-scoped MCP field history. Never store raw discovery schemas."""
import json
import re

from ..agent_service.contracts import ServiceError
from . import analysis_tools, workflow_dependencies, workflow_paths, workflow_tools, workflow_values

MAX_BYTES = 32 * 1024
MAX_FIELDS = 20
_TYPES = {"null", "boolean", "integer", "number", "string", "array", "object"}
_PRIVATE = re.compile(r"token|secret|password|passwd|authorization|cookie|credential|apikey|privatekey|bearer|signature")


def _slot(owner, flow, revision):
    return "workflow-fields-v1:" + analysis_tools.signature([owner, flow, revision])


def _key(binding, pin):
    # A draft can supply arbitrary pins. Never reuse another binding's saved fields.
    return analysis_tools.signature([binding, pin])


def _outline(schema):
    shape = analysis_tools.schema_outline(schema)
    if shape is None:
        return None
    required = set(shape["required"])
    fields = {}
    limited = False
    for name in sorted(required | shape["fields"].keys(), key=lambda item: (item not in required, item)):
        if len(fields) == MAX_FIELDS:
            limited = True
            break
        if (not workflow_paths.allowed(name) or _PRIVATE.search(re.sub("[^a-z]", "", name.lower()))
                or re.search("[a-zA-Z0-9]{32}", name)):
            limited = True
            continue
        types = shape["fields"].get(name, [])
        fields[name] = {"types": sorted(_TYPES.intersection(types)), "required": name in required}
    return {"fields": fields, "limited": limited}


def _summary(definition):
    return {side: _outline(definition.get(side + "_schema")) for side in ("input", "output")}


def _pins(graph):
    typed = workflow_values.dataflow(graph)
    for node in graph["nodes"]:
        data = node["data"]
        pins = data.get("config", {}).get("contracts")
        if not isinstance(pins, dict):
            continue
        for kind, binding in workflow_dependencies.references(data, typed):
            pin = pins.get(binding)
            if kind == "mcp" and isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin):
                yield node["id"], binding, pin


def save(con, store, owner, flow, source_revision):
    """Called within the definition insert. Drafts may retain, but never invent, evidence."""
    pins = list(_pins(flow["graph"]))
    if not pins:
        return
    prior = analysis_tools._state(con, _slot(owner, flow["id"], source_revision), {}) if source_revision else {}
    profiles = {}
    result = {}
    size = 2
    for _, binding, pin in pins:
        key = _key(binding, pin)
        if key in result:
            continue
        summary = prior.get(key)
        if summary is None and not flow.get("draft"):
            sid, name = binding.split(":", 1)
            if sid not in profiles:
                profiles[sid] = (store.get("mcp", sid), *workflow_tools._discovery(con, sid))
            profile, discovery, reviews = profiles[sid]
            definition = workflow_tools._definition(profile, name, discovery, reviews)
            if definition["reviewed"] and definition["contract"] == pin:
                summary = _summary(definition)
        if summary is None:
            continue
        # Match the JSON encoding used by analysis_tools._save, including separators.
        entry = len(json.dumps({key: summary}, ensure_ascii=False).encode())
        if size + entry > MAX_BYTES:
            continue
        result[key] = summary
        size += entry
    if result:
        analysis_tools._save(con, _slot(owner, flow["id"], flow["revision"]), result)


def _diff(old, new):
    changes, partial = [], []
    for side in ("input", "output"):
        before, after = old[side], new[side]
        if before is None or after is None:
            partial.append(side)
            continue
        if before["limited"] or after["limited"]:
            partial.append(side)
        for name in sorted(before["fields"].keys() | after["fields"].keys()):
            left, right = before["fields"].get(name), after["fields"].get(name)
            # An omitted name in a partial summary is not proof of a schema change.
            if left == right or (left is None and before["limited"]) or (right is None and after["limited"]):
                continue
            changes.append({"side": side, "name": name, "before": left, "after": right})
    return {"changes": changes, "partial": partial}


def compare(store, owner, baseline, node, binding, pin, definition):
    if (not owner or not isinstance(baseline, dict) or set(baseline) != {"id", "revision"}
            or not all(isinstance(value, str) and re.fullmatch("[a-zA-Z0-9_-]{1,64}", value)
                       for value in baseline.values())):
        raise ServiceError("INVALID_INPUT", "请指定已保存的流程和版本")
    flow, revision = baseline["id"], baseline["revision"]
    with store.db() as con:
        row = con.execute("""SELECT body FROM workflow_definitions WHERE owner=? AND id=? AND revision=?
                          AND NOT EXISTS (SELECT 1 FROM workflow_deleted WHERE owner=? AND id=?)""",
                          (owner, flow, revision, owner, flow)).fetchone()
        if not row:
            raise ServiceError("NOT_FOUND", "流程或执行版本不存在")
        if (node, binding, pin) not in _pins(json.loads(row[0])["graph"]):
            return None
        old = analysis_tools._state(con, _slot(owner, flow, revision), {}).get(_key(binding, pin))
    return _diff(old, _summary(definition)) if old else None
