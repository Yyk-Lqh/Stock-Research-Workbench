"""Declared variables and staged writes for one workflow conversation turn."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..agent_service.contracts import ServiceError


def declarations(config, key):
    from . import workflow_values as values

    raw = config.get("session_variables", [])
    if not isinstance(raw, list) or any(not isinstance(item, dict) or set(item) != {"name", "type", "default"} for item in raw):
        values.error(key, "会话变量需要名称、类型和默认值", field="session_variables")
    try:
        declared = values.fields({"fields": [{**item, "required": True} for item in raw]}, key)
    except ServiceError as exc:
        values.error(key, exc.message.removeprefix(key + " · "), field="session_variables")
    names = {"value", "message", *(item["name"] for item in config["fields"])}
    if any(item["name"] in names for item in declared):
        values.error(key, "会话变量名不能与入口字段或保留端口重名", field="session_variables")
    if declared and {"schedule", "webhook", "integration"} & config.keys():
        values.error(key, "会话变量需要手动入口", field="session_variables")
    return {item["name"]: item for item in declared}


def conversation_assignment(config):
    return config.get("scope") == "conversation"


def assignments(config):
    return config.get("assignments", (config,))


def reference_specs(config, bound):
    """Only a first-row value without an explicit source can come from the port."""
    for index, row in enumerate(assignments(config)):
        if row.get("operation", "overwrite") not in ("overwrite", "append"):
            continue
        ref = row.get("source")
        if index == 0 and "source" in bound and ("assignments" not in config or ref in (None, "")):
            continue
        target = f"assignments.{index}.source" if "assignments" in config else "source"
        yield ref if isinstance(ref, str) else None, row["value_type"], target


@dataclass
class Turn:
    declared: dict
    initial: dict
    revision: int | None
    protected: set
    changes: dict = field(default_factory=dict)

    def mask(self, value, node=None):
        return {name: "（会话变量）" if (name if node is None else node + "." + name) in self.protected else item
                for name, item in value.items()}

    def assign(self, node, config, value):
        name = config["name"]
        operation = config.get("operation", "overwrite")
        self.changes[name] = {"node": node, "operation": operation, "type": config["value_type"], "value": value}

    def snapshot(self):
        return {"initial": self.initial, "revision": self.revision, "changes": self.changes}


def file_ids(fields, data):
    ids = set()
    for spec in fields:
        value = data.get(spec["name"])
        if spec["type"] == "file" and value:
            ids.add(value)
        elif spec["type"] == "file_list" and value:
            ids.update(value)
    return ids


def mask_files(value, identifiers):
    """Replace actual file handles, preserving unrelated codes, filenames and source evidence."""
    if not identifiers:
        return value
    if isinstance(value, str):
        for identifier in identifiers:
            value = value.replace(identifier, "（文件引用）")
    elif isinstance(value, dict):
        return {mask_files(name, identifiers): mask_files(item, identifiers) for name, item in value.items()}
    elif isinstance(value, list):
        return [mask_files(item, identifiers) for item in value]
    return value


@dataclass
class _Previews:
    nodes: dict
    session: Turn | None
    files: set = field(default_factory=set)
    file_sources: set = field(default_factory=set)
    private: set = field(default_factory=set)

    def mask(self, values, node=None):
        preview = self.session.mask(values, node) if self.session else values
        if self.private:
            from .workflow_knowledge import receipt_preview
            from .workflow_values import KNOWLEDGE_KINDS

            preview = dict(preview)
            for field, value in preview.items():
                ref = node + "." + field if node else field
                if ref in self.private:
                    origin = self.nodes[ref.partition(".")[0]]
                    preview[field] = (receipt_preview(value) if origin["type"] in KNOWLEDGE_KINDS
                                      else "（知识资料内容已隐藏，请在授权结果中查看）")
        return mask_files(preview, self.files)

    def _track(self, key, active, scope, output):
        from . import workflow_values as values

        node = self.nodes[key]
        kind, config = node["type"], node["config"]
        for name, value in output.items():
            if key + "." + name in self.file_sources:
                if values.matches_type(value, "file"):
                    self.files.add(value)
                elif values.matches_type(value, "file_list"):
                    self.files.update(value)
        if kind == "input":
            self.files.update(file_ids(config["fields"], output))
            return
        if kind == "document":
            self.files.update(output.get("files", ()))
            if output.get("file"):
                self.files.add(output["file"])
            self.private.update((key + ".text", key + ".value"))
        if kind in values.KNOWLEDGE_KINDS:
            self.private.update((key + ".hits", key + ".result"))
        if kind == "branch":
            return
        # Validated answers have their own replay contract. Mask raw inputs and
        # transformations, retaining the verified reply and its named outputs.
        if self.private and not values.uses_model(kind, config):
            self._derive(key, active, scope, output, self.private)
        if self.session:
            self._derive(key, active, scope, output, self.session.protected)

    def _derive(self, key, active, scope, output, protected):
        from . import workflow_values as values

        node = self.nodes[key]
        kind, config = node["type"], node["config"]
        sensitive = protected.intersection(scope)
        if not sensitive:
            return
        ports = {} if values.explicit_variable_source(node) else values.input_ports(node)
        links = [link for link in active if link.get("input") in ports]
        bound = {link["input"] for link in links}
        wired = any(values.edge_reference(self.nodes[e["source"]], e) in sensitive for e in links)
        if kind == "assign":
            for index, row in enumerate(assignments(config)):
                hidden = wired if index == 0 and "source" in bound else row.get("source") in sensitive
                if hidden:
                    protected.add(key + "." + row["name"])
            return
        if kind == "aggregate" and config.get("mode") == "groups":
            for group in config["groups"]:
                if sensitive.intersection(group["sources"]):
                    protected.update((key + "." + group["name"], key + ".value"))
            return
        if wired or any(ref in sensitive for ref, _ in values.reference_requirements(node, bound, key)):
            # Labels and action IDs are static. Rendered descriptions and prompts can echo inputs.
            names = {"classifier": ("class_name",), "human": ("__rendered_content",)}.get(kind, output)
            protected.update(key + "." + name for name in names)

    def output(self, key, active, scope, output):
        self._track(key, active, scope, output)
        return self.mask(output, key)


def previews(spec, session, resume=None):
    """Rebuild protection from executed steps, including pauses created before this tracker."""
    from . import workflow_values as values

    graph = spec["graph"]
    nodes = {node["id"]: node["data"] for node in graph["nodes"]}
    preview = _Previews(nodes, session)
    # Legacy graphs feed file handles through text or ordinary list variables.
    for key, node in nodes.items():
        if node["type"] not in ("document", "list") or values.input_ports(node)["source"]["type"] not in values.FILE_TYPES:
            continue
        links = [e for e in graph["edges"] if e["target"] == key and e.get("input") == "source"]
        if links and not values.explicit_variable_source(node):
            preview.file_sources.update(values.edge_reference(nodes[e["source"]], e) for e in links)
        else:
            preview.file_sources.add(node["config"]["source"])
    if resume:
        runner = resume["runner"]
        scopes = runner["scopes"]
        for key in spec["order"][:runner["index"]]:
            if key not in scopes:
                continue
            active = [e for e in graph["edges"] if e["target"] == key and e["source"] in scopes
                      and values.matches_exit(e, nodes, runner["selected"])]
            output = {ref.partition(".")[2]: v for ref, v in scopes[key].items() if ref.startswith(key + ".")}
            preview._track(key, active, scopes[key], output)
    return preview


def _restore(workflow, entry, declared, protected, persisted, runner):
    """Reconstruct only writes already performed in this frozen run. Never re-execute nodes."""
    from .workflow_values import check_value, equal

    try:
        snapshot = runner["session_variables"]
        revision, initial = snapshot["revision"], snapshot["initial"]
        if (not isinstance(initial, dict) or initial.keys() != declared.keys()
                or persisted and (type(revision) is not int or revision < 0)
                or not persisted and revision is not None):
            raise ValueError
        scopes = runner["scopes"]
        for name, spec in declared.items():
            check_value(spec, initial[name], entry, "WORKFLOW_CHECKPOINT_INVALID")
            if not equal(initial[name], scopes[entry][entry + "." + name]):
                raise ValueError
        nodes = {node["id"]: node["data"] for node in workflow["graph"]["nodes"]}
        turn = Turn(declared, initial, revision, protected)
        for key in workflow["order"][:runner["index"]]:
            if key not in scopes or nodes[key]["type"] != "assign":
                continue
            for row in assignments(nodes[key]["config"]):
                if conversation_assignment(row):
                    name = row["name"]
                    value = scopes[key][key + "." + name]
                    check_value(declared[name], value, key, "WORKFLOW_CHECKPOINT_INVALID")
                    turn.assign(key, row, value)
        if not equal(turn.changes, snapshot["changes"]):
            raise ValueError
        return turn
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError, ServiceError):
        raise ServiceError("WORKFLOW_CHECKPOINT_INVALID", "会话变量检查点与本轮赋值不一致，已停止恢复") from None


def open_turn(memory, workflow, request, resume):
    nodes = workflow["graph"]["nodes"]
    entry = next(node for node in nodes if node["data"]["type"] == "input")
    declared = declarations(entry["data"]["config"], entry["id"])
    if not declared:
        return None
    protected = {entry["id"] + "." + name for name in declared}
    for node in nodes:
        config = node["data"]["config"]
        if node["data"]["type"] == "assign":
            protected.update(node["id"] + "." + row["name"] for row in assignments(config) if conversation_assignment(row))
    ref, cid = workflow.get("flow"), request.get("conversation_id")
    persisted = (ref and cid and not workflow.get("debug") and ref.get("entry") != "canvas" and not ref.get("trigger"))
    if resume:
        return _restore(workflow, entry["id"], declared, protected, persisted, resume["runner"])
    revision, stored = memory.read_workflow_variables(request["_owner"], cid, ref["id"]) if persisted else (None, {})
    initial = {}
    for name, item in declared.items():
        previous = stored.get(name)
        initial[name] = previous["value"] if previous and previous["type"] == item["type"] else item["default"]
    return Turn(declared, initial, revision, protected)
