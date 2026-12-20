"""Text retrieval across libraries in one authorized workflow scope."""
import asyncio
import json
from itertools import zip_longest

from ..agent_service.analysis import identity
from ..agent_service.contracts import ServiceError, utcnow
from ..private_knowledge.service import stock_codes
from .workflow_database import public_snapshot

KIND = "knowledge-retrieval-v2"
MAX_LIBRARIES = 10
MAX_HITS = 8
# Leave room for the prompt and request metadata in downstream model calls.
MAX_CONTEXT_BYTES = 8_000
MAX_EXCERPT_BYTES = 1_200
FILTERS = ("start_date", "stock_code", "entity")
PRESETS = ("general", "stock")
CONFIG = {"libraries", "preset", "retrieval", "as_of", "score_threshold", "metadata_mode", *FILTERS}
CITATION_FIELDS = ("citation_id", "filename", "document_id", "source_hash", "source_version", "library_id")
_PREVIEW_FIELDS = (*CITATION_FIELDS, "location", "as_of", "cutoff_at", "expired")


def receipt_preview(value):
    """Keep references for an authenticated source lookup. Never cache a retrieved passage in a trace."""
    if isinstance(value, dict):
        if "citation_id" in value and "text" in value:
            if "document_id" in value or "source_hash" in value:
                return {name: value[name] for name in _PREVIEW_FIELDS if name in value}
            # A mapped hit may contain only the reference and passage. Keep
            # unrelated business fields, but omit the passage in this preview.
            return {name: receipt_preview(item) for name, item in value.items() if name != "text"}
        return {name: receipt_preview(item) for name, item in value.items()}
    if isinstance(value, list):
        return [receipt_preview(item) for item in value]
    # Old previews could truncate a JSON list in the middle of a hit. Treat nested
    # serialized copies from a template the same way, without mutating the old record.
    if isinstance(value, str) and '"citation_id"' in value and ('"text"' in value or value.endswith("…")):
        return "（检索摘要已隐藏，请通过引用查看当前可用来源）"
    return value


def public_event(event):
    if not isinstance(event, dict) or not ("input_summary" in event or "summary" in event):
        return event
    return {name: receipt_preview(item) if name in ("input_summary", "summary") else item
            for name, item in event.items()}


def public_task(task):
    """Filter local locations and old debug receipts without rewriting the frozen task."""
    def safe_part(part):
        data = part.get("data") if isinstance(part, dict) else None
        if isinstance(data, dict) and data.get("workflow_debug") and "summary" in data:
            return {**part, "data": {**data, "summary": receipt_preview(data["summary"])}}
        return part

    task = public_snapshot(task)
    if not task.get("artifacts"):
        return task
    return {**task, "artifacts": [
        {**artifact, "parts": [safe_part(part) for part in artifact["parts"]]}
        if isinstance(artifact, dict) and isinstance(artifact.get("parts"), list) else artifact
        for artifact in task["artifacts"]
    ]}


def library_field(kind, config):
    return "library" if kind == "knowledge" and "libraries" not in config else "libraries"


def library_ids(field, config):
    return [config.get("library", "default")] if field == "library" else config.get("libraries")


def filters_for(config, query):
    mode = config.get("metadata_mode", "manual")
    if mode == "disabled":
        return {}
    if mode == "automatic":
        codes = stock_codes(query) if isinstance(query, str) else []
        return {"stock_code": codes[0]} if len(codes) == 1 else {}
    return {field: config[field] for field in FILTERS if field in config}


def merge_hits(batches, limit, *, as_of=None, cutoff_at=None):
    """Interleave ranks because the scores of separate library indexes differ."""
    chosen, counted = [], set()
    size = 2  # JSON list brackets
    for row in zip_longest(*batches):
        for match in row:
            if match is None:
                continue
            library, item = match
            identity = item["source_hash"], item["citation_id"].rsplit(":", 1)[-1], item["text"]
            if identity in counted:
                continue
            hit = {field: item[field] for field in ("citation_id", "document_id", "source_hash", "filename",
                                                   "location", "expired", "warnings")}
            hit["text"] = item["text"].encode()[:MAX_EXCERPT_BYTES].decode(errors="ignore")
            hit["library_id"] = library
            hit["source_version"] = item["document_id"]
            if as_of:
                hit["as_of"] = as_of
            if cutoff_at:
                hit["cutoff_at"] = cutoff_at
            hit["metadata"] = {field: item["metadata"][field] for field in (
                "document_date", "available_date", "valid_to", "published_at", "available_at", "fetched_at", "data_date", "row_timing")
                if field in item["metadata"]}
            encoded = len(json.dumps(hit, ensure_ascii=False, allow_nan=False).encode()) + (2 if chosen else 0)
            if size + encoded > MAX_CONTEXT_BYTES:
                continue
            chosen.append(hit)
            counted.add(identity)
            size += encoded
            if len(chosen) == limit:
                return chosen
    return chosen


def library_receipt(library, profile, response):
    warnings = list(dict.fromkeys(response.get("warnings", ())))
    return {"id": library, "name": profile["name"], "retrieval": response.get("retrieval_mode"),
            "candidates": len(response.get("results", ())), "warnings": [value[:200] for value in warnings[:4]]}


def _available_context(knowledge, owner, hits):
    selected = []
    for hit in hits:
        try:
            namespace = knowledge.library_owner(owner, hit.get("library_id", "default"))
            knowledge.check_hit(namespace, hit, as_of=hit.get("as_of") or utcnow().date().isoformat(),
                                cutoff_at=hit.get("cutoff_at"), excerpt_limit=MAX_EXCERPT_BYTES)
            selected.append(hit)
        except ServiceError as exc:
            if exc.code not in ("NOT_FOUND", "FORBIDDEN"):
                raise
    return selected


async def model_context(knowledge, owner, hits, budget, key, reference):
    selected = await asyncio.to_thread(_available_context, knowledge, owner, hits) if hits else []
    budget.check()
    budget.progress.emit("model_context", step=key, source=reference, discarded=len(hits) - len(selected),
                         citations=[{**{field: hit[field] for field in CITATION_FIELDS if field in hit},
                                     "source_version": hit.get("source_version") or hit["document_id"]} for hit in selected])
    return selected


def _model_sources(graph, key, kind, config, values):
    """Follow variable bindings only. An ordering edge alone carries no data."""
    from .workflow_values import (
        KNOWLEDGE_KINDS,
        edge_reference,
        explicit_variable_source,
        input_ports,
        reference_requirements,
    )

    nodes = {node["id"]: node["data"] for node in graph.get("nodes", ())}
    references, derived = {}, set()
    if dedicated := config.get("context"):
        references[dedicated.partition(".")[0]] = dedicated
    if not any(node["type"] in KNOWLEDGE_KINDS for node in nodes.values()):
        return references, derived
    nodes[key] = {"type": kind, "config": config}
    bindings = {}
    for edge in graph.get("edges", ()):
        if port := edge.get("input"):
            bindings.setdefault(edge["target"], []).append((port, edge))

    def inputs(name):
        node = nodes[name]
        ports = {} if explicit_variable_source(node) else input_ports(node)
        bound = set()
        for port, edge in bindings.get(name, ()):
            if port in ports:
                bound.add(port)
                yield edge_reference(nodes[edge["source"]], edge)
        yield from (ref for ref, _ in reference_requirements(node, bound, name))

    # A pause round-trips values through JSON, so identify aliases by their
    # producing node and port, never by object identity or by payload shape.
    pending, visited = [key], set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        for ref in inputs(name):
            if not ref or ref not in values:
                continue
            source, _, port = ref.partition(".")
            if source not in nodes:
                continue
            if nodes[source]["type"] in KNOWLEDGE_KINDS and port in ("hits", "result"):
                references.setdefault(source, ref)
                if name != key:
                    derived.add(source)
            else:
                pending.append(source)
    return references, derived


def _changed(key, ref):
    from .workflow_values import error

    error(key, f"知识来源 {ref} 已失效，无法安全发送已生成的内容，请重新检索", "FORBIDDEN", field=ref)


class _ModelScope(dict):
    """Keep the send check local to this render, outside the serializable variables."""

    def __init__(self, values, knowledge, owner, key):
        super().__init__(values)
        self.knowledge, self.owner, self.key = knowledge, owner, key
        self.checked = {}

    async def before_send(self):
        for ref, hits in self.checked.items():
            if len(await asyncio.to_thread(_available_context, self.knowledge, self.owner, hits)) != len(hits):
                _changed(self.key, ref)


def send_options(scope):
    return {"before_send": scope.before_send} if isinstance(scope, _ModelScope) and scope.checked else {}


def memory_sources(scope):
    """Keep only identities of currently checked excerpts in the encrypted turn."""
    if not isinstance(scope, _ModelScope):
        return set()
    # cutoff_at is generated afresh for a live search. The exact excerpt,
    # owner, document version, metadata and as-of date must still match.
    return {identity([scope.owner, {name: value for name, value in hit.items() if name != "cutoff_at"}])
            for hits in scope.checked.values() for hit in hits}


def model_history(memory, history_scope, key, limit, scope, budget):
    audit = {}
    history = memory.llm_history(*history_scope, key, limit, sources=memory_sources(scope), audit=audit)
    budget.progress.emit("model_memory", step=key, turns=len(history) // 2, **audit)
    return history


async def model_scope(engine, request, values, budget, spec, key, kind, config):
    """Recheck retrieval references before rendering any model message."""
    from .workflow_values import resolve

    references, derived = _model_sources(spec.get("graph", {}), key, kind, config, values)
    if not references:
        return values, None
    scope = _ModelScope(values, engine.knowledge, request["_knowledge_owner"], key)
    context = None
    for source, ref in references.items():
        hits = resolve(values, ref, key)
        selected = await model_context(engine.knowledge, request["_knowledge_owner"], hits, budget, key, ref)
        if source in derived and len(selected) != len(hits):
            # A template or calculation may have copied an excerpt. We cannot
            # safely regenerate or remove it from an arbitrary transformed value.
            _changed(key, ref)
        if selected:
            scope.checked[ref] = selected
        if ref == config.get("context"):
            context = selected
            selected = "[See the separately supplied knowledge excerpts.]"
        for port in ("hits", "result"):
            name = f"{source}.{port}"
            if name in scope:
                scope[name] = selected
    return scope, context


def emit_search(budget, key, as_of, filters, searched, hits, config, **details):
    budget.progress.emit("knowledge_search", step=key, as_of=as_of, filters=filters, libraries=searched,
                         preset=config.get("preset", "stock"),
                         status="unavailable" if details.get("failure") else "matched" if hits else "no_hits",
                         limit=config["limit"], score_threshold=config.get("score_threshold"),
                         citations=[{name: hit[name] for name in ("library_id", "citation_id", "filename",
                                                                 "source_version", "source_hash") if name in hit}
                                    for hit in hits], **details)


async def retrieve(knowledge, libraries, source, config, as_of, budget, key, *, legacy_output=False):
    batches, searched = [], []
    filters = filters_for(config, source)
    limit = config["limit"]
    threshold = config.get("score_threshold", 0)
    now = utcnow()
    cutoff_at = now.isoformat() if "as_of" not in config and as_of == now.date().isoformat() else None
    for library, namespace in libraries.items():
        budget.check()
        try:
            profile = await asyncio.to_thread(knowledge.profile, namespace)
            retrieval = config.get("retrieval", "inherit")
            if retrieval == "inherit":
                retrieval = profile["retrieval"]
            match = await asyncio.to_thread(knowledge.search, namespace, source, limit=limit,
                                            retrieval=retrieval, as_of=as_of, preset=config.get("preset", "stock"),
                                            cutoff_at=cutoff_at, **filters)
        except ServiceError as exc:
            emit_search(budget, key, as_of, filters, searched, (), config,
                        failure={"library_id": library, "code": exc.code})
            raise
        budget.check()
        # Three reciprocal-rank signals each contribute at most 1/61.
        batches.append([(library, item) for item in match["results"] if item["score"] * 61 / 3 >= threshold])
        searched.append(library_receipt(library, profile, match))
    if legacy_output:
        fields = ("citation_id", "filename", "logical", "text", "document_id", "source_hash", "location", "metadata")
        hits = [{**{field: item[field] for field in fields if field in item},
                 "library_id": library, "source_version": item["document_id"], "as_of": as_of,
                 **({"cutoff_at": cutoff_at} if cutoff_at else {})}
                for library, item in batches[0]]
    else:
        hits = merge_hits(batches, limit, as_of=as_of, cutoff_at=cutoff_at)
    emit_search(budget, key, as_of, filters, searched, hits, config)
    return {"result": hits, "hits": hits}
