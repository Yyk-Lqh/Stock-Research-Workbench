"""Static downstream review for bounded saved graphs. Never resolve or run a tool."""
import json
from collections import defaultdict

from ..agent_service.contracts import ServiceError
from . import workflow_paths
from . import workflow_values as values

_DRAFT_ERRORS = (ServiceError, KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError)


def _nodes(graph):
    return {item["id"]: {"type": "", "config": {}, **item["data"]} for item in graph["nodes"]}


def _signature(data):
    # JSON comparison distinguishes false and 0. Canvas labels and positions are cosmetic.
    return json.dumps([data["type"], data.get("enabled", True), data.get("failurePolicy", "stop"),
                       data.get("modelVersion"), data["config"]], sort_keys=True)


def _incoming(graph):
    result = defaultdict(list)
    for edge in graph["edges"]:
        result[edge["target"]].append((edge["source"], edge.get("output", "value"), edge.get("field"),
                                      edge.get("input", "value"), edge.get("condition", "always")))
    return result


def _references(key, data, edges, nodes):
    """Yield the effective variable and optional first selector of a mapped argument."""
    ports = {} if values.explicit_variable_source(data) else values.input_ports(data)
    bound = set()
    for edge in edges:
        port = edge.get("input", "value")
        if port != "value" and port in ports:
            bound.add(port)
            yield values.edge_reference(nodes[edge["source"]], edge), None
    config = data["config"]
    if data["type"] == "tool" and "arguments" in config:
        for item in config["arguments"].values():
            if "source" in item:
                yield item["source"], item["path"][0] if "path" in item else None
            for ref in values.VARIABLE.findall(item.get("template", "")):
                yield ref, None
    elif data["type"] == "tool" and "bindings" in config:
        for row in values.tool_bindings(config, key):
            yield row["source"], workflow_paths.parse(row["path"])[0] if "path" in row else None
    else:
        for ref, _ in values.reference_requirements(data, bound, key):
            yield ref, None


def _changes(tools, nodes):
    # Only names already released by the historical comparison may appear in the report.
    changes = defaultdict(dict)
    for row in tools:
        if row["status"] not in ("compared", "partial"):
            continue
        for key in row["nodes"]:
            data = nodes[key]
            if data["type"] != "tool" or data["config"].get("binding") != row["binding"]:
                continue
            for field in row["field_diff"]["changes"]:
                if field["side"] == "output" and field["before"] is not None:
                    changes[key][field["name"]] = "removed" if field["after"] is None else "changed"
    return changes


def _field_risks(data, references, changes):
    if not changes:
        return {}
    aliases = {item["name"]: item["path"][0] for item in data["config"].get("outputs", [])}
    fields, risk = set(), {}
    for symbol, selector in references:
        if symbol == "value" and selector is None:
            risk["whole"] = True
        name = selector if symbol == "value" else aliases.get(symbol)
        if name in changes:
            fields.add(name)
    if fields:
        risk["fields"] = [{"name": name, "change": changes[name]} for name in sorted(fields)]
    return risk


def _reachable(outgoing, seeds):
    pending, seen = list(seeds), set()
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            pending.extend(outgoing[key] - seen)
    return seen


def _link_kind(node, edge):
    if node.get("enabled", True):
        if node["type"] in ("branch", "classifier"):
            return node["type"]
        if values.human_routes(node):
            return "human"
        if values.error_branches(node):
            return "error"
    return "condition" if edge.get("condition", "always") != "always" else "plain"


def analyze(before, after, tools):
    from .workflow import PASS_THROUGH

    old, nodes = _nodes(before), _nodes(after)
    typed = values.dataflow(after)
    disabled = {key for key, node in nodes.items() if not node.get("enabled", True)}
    blocked = {key for key in disabled if typed or nodes[key]["type"] not in PASS_THROUGH}
    incomplete = bool(blocked)
    left, right = _incoming(before), _incoming(after)
    rewired = {key for key in nodes.keys() & old.keys() if left[key] != right[key]}
    roots = rewired | {key for key, data in nodes.items() if key not in old or
                       ((key not in disabled or old[key].get("enabled", True)) and
                        _signature(old[key]) != _signature(data))}

    outgoing, incoming, branches = defaultdict(set), defaultdict(list), set()
    # Indexes refer to the exact target revision, including parallel edges and invalid gaps.
    links = [None] * len(after["edges"])
    for index, edge in enumerate(after["edges"]):
        source, target = edge["source"], edge["target"]
        if source not in nodes or target not in nodes or source in blocked or target in blocked:
            incomplete = True
            continue
        outgoing[source].add(target)
        incoming[target].append(edge)
        try:
            links[index] = _link_kind(nodes[source], edge)
        except _DRAFT_ERRORS:
            incomplete = True
            links[index] = "unknown"
        if links[index] not in ("plain", "unknown"):
            branches.add(target)
    conditional = _reachable(outgoing, branches)
    downstream = {key: _reachable(outgoing, outgoing[key]) for key in nodes}
    if any(key in others for key, others in downstream.items()):
        incomplete = True

    changes = _changes(tools, nodes)
    targets = []
    for key, data in nodes.items():
        if key in disabled:
            continue
        refs = defaultdict(list)
        if typed:
            try:
                for ref, selector in _references(key, data, incoming[key], nodes):
                    if not isinstance(ref, str) or not values.REFERENCES.fullmatch(ref):
                        incomplete = True
                        continue
                    source, symbol = ref.split(".")
                    if key not in downstream.get(source, ()):
                        incomplete = True
                        continue
                    refs[source].append((symbol, selector))
            except _DRAFT_ERRORS:
                incomplete = True
        causes = []
        for source in sorted(roots):
            if source == key or key not in downstream[source]:
                continue
            relation = "indirect"
            if source in refs:
                relation = "reference"
            elif key in outgoing[source]:
                relation = "route" if typed else "state"
            cause = {"source": source, "relation": relation}
            if source in refs:
                try:
                    cause.update(_field_risks(nodes[source], refs[source], changes.get(source)))
                except _DRAFT_ERRORS:
                    incomplete = True
            causes.append(cause)
        if causes or key in rewired:
            targets.append({"node": key, "rewired": key in rewired, "conditional": key in conditional, "causes": causes})
    result = {"targets": targets, "incomplete": incomplete}
    if targets:
        result["links"] = links
    return result
