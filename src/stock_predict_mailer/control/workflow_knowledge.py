"""Text retrieval across libraries in one authorized workflow scope."""
import asyncio
import json
from time import perf_counter

from ..agent_service.analysis import citation_tokens, identity
from ..agent_service.contracts import ServiceError, utcnow
from ..core import timestamp
from ..private_knowledge.service import stock_codes
from .knowledge_scope import FILTERS, RANKING, library_receipt, ranked_rows, validate_options, window
from .workflow_database import public_snapshot

KIND = "knowledge-retrieval-v2"
MAX_LIBRARIES = 10
MAX_HITS = 8
# Leave room for the prompt and request metadata in downstream model calls.
MAX_CONTEXT_BYTES = 8_000
MAX_EXCERPT_BYTES = 1_200
PRESETS = ("general", "stock")
CONFIG = {"libraries", "preset", "retrieval", "as_of", "cutoff_at", "metadata_mode", *FILTERS, *RANKING}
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


def merge_hits(batches, limit, *, as_of=None, cutoff_at=None, prior_day_only=False):
    """Interleave ranks because the scores of separate library indexes differ."""
    chosen = []
    size = 2  # JSON list brackets
    for library, item in ranked_rows(batches):
        hit = {field: item[field] for field in ("citation_id", "document_id", "source_hash", "filename",
                                               "location", "expired", "warnings")}
        hit["text"] = item["text"].encode()[:MAX_EXCERPT_BYTES].decode(errors="ignore")
        if item.get("heading"):
            hit["heading"] = item["heading"]
        hit["library_id"] = library
        hit["source_version"] = item["document_id"]
        if as_of:
            hit["as_of"] = as_of
        if cutoff_at:
            hit["cutoff_at"] = cutoff_at
        if prior_day_only:
            hit["prior_day_only"] = True
        hit["metadata"] = {field: item["metadata"][field] for field in (
            "document_date", "available_date", "valid_to", "published_at", "available_at", "fetched_at", "data_date", "row_timing",
            "revised_at", "report_type", "report_period", "revision_kind")
            if field in item["metadata"]}
        if item.get("revision_kind"):
            hit["metadata"]["revision_kind"] = item["revision_kind"]
        encoded = len(json.dumps(hit, ensure_ascii=False, allow_nan=False).encode()) + (2 if chosen else 0)
        if size + encoded > MAX_CONTEXT_BYTES:
            continue
        chosen.append(hit)
        size += encoded
        if len(chosen) == limit:
            return chosen
    return chosen


def _available_context(knowledge, owner, hits):
    selected = []
    for hit in hits:
        try:
            namespace = knowledge.library_owner(owner, hit.get("library_id", "default"))
            knowledge.check_hit(namespace, hit, as_of=hit.get("as_of") or utcnow().date().isoformat(),
                                cutoff_at=hit.get("cutoff_at"), prior_day_only=hit.get("prior_day_only", False),
                                excerpt_limit=MAX_EXCERPT_BYTES)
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
    references, derived, documents, tool_values = {}, set(), {}, set()
    if kind in ("analysis", "llm") and (dedicated := config.get("context")):
        references[dedicated.partition(".")[0]] = dedicated
    if not any(node["type"] in (*KNOWLEDGE_KINDS, "document") or node["config"].get("vision") for node in nodes.values()):
        return references, derived, documents, set(references), tool_values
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
    pending, visited, transfers, protected = [key], set(), {}, set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        if vision := nodes[name]["config"].get("vision"):
            ref = vision["source"]
            if ref in values:
                ids = values[ref] if isinstance(values[ref], list) else [values[ref]]
                documents[ref] = [{"id": did} for did in ids if isinstance(did, str)]
                protected.add(name)
        for ref in inputs(name):
            if not ref or ref not in values:
                continue
            source, _, port = ref.partition(".")
            if source not in nodes:
                continue
            transfers.setdefault(source, set()).add(name)
            if nodes[source]["type"] == "tool" and port == "value":
                tool_values.add(source)
            if nodes[source]["type"] in KNOWLEDGE_KINDS and port in ("hits", "result"):
                references.setdefault(source, ref)
                if name != key:
                    derived.add(source)
            elif nodes[source]["type"] == "document":
                origin = values.get(source + ".source")
                documents[source + ".source"] = origin if isinstance(origin, list) else [origin]
                protected.add(source)
            else:
                pending.append(source)
    # Track which rendered fields depend on private material, including aliases and templates.
    sensitive = set(references) | protected
    pending = list(sensitive)
    while pending:
        for target in transfers.get(pending.pop(), ()):
            if target not in sensitive:
                sensitive.add(target)
                pending.append(target)
    return references, derived, documents, sensitive, tool_values - sensitive


def private_ref(scope, ref):
    return (isinstance(scope, _ModelScope) and isinstance(ref, str)
            and (ref in scope.documents or ref.partition(".")[0] in scope.sensitive))


def available_document(doc):
    # Vision-only images have no search index and never set the active-index flag.
    return doc["status"] == "ready" and (doc["step"] == "attachment" or doc["step"] == "indexed" and doc["active"])


def _changed(key, ref):
    from .workflow_values import error

    error(key, f"知识来源 {ref} 已失效，无法安全发送已生成的内容，请重新检索", "FORBIDDEN", field=ref)


class _ModelScope(dict):
    """Keep the send check local to this render, outside the serializable variables."""

    def __init__(self, values, knowledge, owner, key, documents, sensitive, tool_values):
        super().__init__(values)
        self.knowledge, self.owner, self.key = knowledge, owner, key
        self.documents, self.sensitive = documents, sensitive
        self.tool_values = tool_values
        self.checked = {}

    def verify_documents(self):
        for ref, documents in self.documents.items():
            for origin in documents:
                if not isinstance(origin, dict) or not isinstance(origin.get("id"), str):
                    _changed(self.key, ref)
                try:
                    current = self.knowledge.document(self.owner, origin["id"])
                except ServiceError:
                    _changed(self.key, ref)
                if not available_document(current) or any(current.get(k) != v for k, v in origin.items()):
                    _changed(self.key, ref)

    def check(self):
        if self.documents:
            self.verify_documents()
        for ref, hits in self.checked.items():
            if len(_available_context(self.knowledge, self.owner, hits)) != len(hits):
                _changed(self.key, ref)

    async def __call__(self):
        await asyncio.to_thread(self.check)


def send_options(scope):
    return {"before_send": scope} if isinstance(scope, _ModelScope) and (scope.checked or scope.documents) else {}


async def check_response(scope, value):
    """Explicit document citations in a reply must name an excerpt actually available to the node."""
    if not isinstance(scope, _ModelScope):
        return
    from .workflow_values import error

    await scope()
    allowed = {hit["citation_id"] for hits in scope.checked.values() for hit in hits}
    if citation_tokens(json.dumps(value, ensure_ascii=False)) - allowed:
        error(scope.key, "模型回答的知识引用超出本次可核对的资料范围", "FORBIDDEN", field="context")


def _check_destination(graph, key, kind, config, scope):
    """Keep private references separate from the settings that can trigger external effects."""
    from . import workflow_session
    from .workflow_values import KNOWLEDGE_KINDS, edge_reference, error

    field = None
    if kind in ("tool", "http", *KNOWLEDGE_KINDS):
        field = "source"
    elif kind == "delivery" and private_ref(scope, config.get("recipient", "")):
        field = "recipient"
    elif kind == "assign" and any(workflow_session.conversation_assignment(row) for row in workflow_session.assignments(config)):
        field = "scope"
    elif kind == "analysis":
        if private_ref(scope, config.get("allowed_tools", "")):
            field = "allowed_tools"
        if config.get("tools"):
            nodes = {item["id"]: item["data"] for item in graph["nodes"]}
            bound = [edge_reference(nodes[edge["source"]], edge) for edge in graph["edges"]
                     if edge["target"] == key and edge.get("input") == "source"]
            if any(private_ref(scope, ref) for ref in (bound or [config.get("source", "")])):
                field = "source"
    if field:
        error(key, "知识资料不能提供外发参数、控制调用或写入跨轮变量。请单独绑定用户输入。", "FORBIDDEN", field=field)


def memory_sources(scope):
    """Keep only identities of currently checked excerpts in the encrypted turn."""
    if not isinstance(scope, _ModelScope):
        return set()
    # cutoff_at is generated afresh for a live search. The exact excerpt,
    # owner, document version, metadata and as-of date must still match.
    passages = {identity([scope.owner, {name: value for name, value in hit.items() if name != "cutoff_at"}])
                for hits in scope.checked.values() for hit in hits}
    return passages | {identity([scope.owner, doc]) for documents in scope.documents.values() for doc in documents}


def model_history(memory, history_scope, key, limit, scope, budget):
    audit = {}
    history = memory.llm_history(*history_scope, key, limit, sources=memory_sources(scope), audit=audit)
    budget.progress.emit("model_memory", step=key, turns=len(history) // 2, **audit)
    return history


async def model_scope(engine, request, values, budget, spec, key, kind, config, *, model=True):
    """Recheck retrieval references before rendering any model message."""
    from .workflow_values import resolve

    references, derived, documents, sensitive, tool_values = _model_sources(spec.get("graph", {}), key, kind, config, values)
    if not references and not documents:
        return values, None
    scope = _ModelScope(values, engine.knowledge, request["_knowledge_owner"], key, documents, sensitive, tool_values)
    _check_destination(spec.get("graph", {}), key, kind, config, scope)
    if documents:
        await asyncio.to_thread(scope.verify_documents)
    context = None
    for source, ref in references.items():
        hits = resolve(values, ref, key)
        if model:
            selected = await model_context(engine.knowledge, request["_knowledge_owner"], hits, budget, key, ref)
        else:
            selected = await asyncio.to_thread(_available_context, engine.knowledge, request["_knowledge_owner"], hits)
        if source in derived and len(selected) != len(hits):
            # A template or calculation may have copied an excerpt. We cannot
            # safely regenerate or remove it from an arbitrary transformed value.
            _changed(key, ref)
        if selected:
            scope.checked[ref] = selected
        dedicated = ref == config.get("context")
        if dedicated:
            context = selected
        for port in ("hits", "result"):
            name = f"{source}.{port}"
            if name in scope:
                # Downstream outputs and citations must follow the same filtered snapshot as the model.
                values[name] = selected
                scope[name] = "[See the separately supplied knowledge excerpts.]" if dedicated else selected
    return scope, context


def emit_search(budget, key, as_of, filters, searched, hits, config, **details):
    budget.progress.emit("knowledge_search", step=key, as_of=as_of, filters=filters, libraries=searched,
                         preset=config.get("preset", "stock"),
                         status="unavailable" if details.get("failure") or all(item["retrieval"] == "unavailable" for item in searched)
                         else "matched" if hits else "no_hits",
                         **{name: config[name] for name in RANKING if name != "score_threshold" and name in config},
                         limit=config["limit"], score_threshold=config.get("score_threshold"),
                         citations=[{name: hit[name] for name in ("library_id", "citation_id", "filename",
                                                                 "source_version", "source_hash") if name in hit}
                                    for hit in hits], **details)


def prediction_ceiling(spec, values):
    """The input scope contains only active ancestors, including the immutable training receipt."""
    cutoffs = [timestamp(values[ref]["cutoff"]) for item in spec.get("graph", {}).get("nodes", ())
               if item["data"]["type"] == "trained_prediction" and (ref := item["id"] + ".source") in values]
    return min(cutoffs, default=None)


async def retrieve(knowledge, libraries, source, config, as_of, budget, key, *, legacy_output=False, prediction_at=None):
    start = perf_counter()
    batches, searched = [], []
    filters = filters_for(config, source)
    limit = config["limit"]
    ranking = {field: config[field] for field in RANKING if field in config}
    if prediction_at is None:
        times = window(config if "cutoff_at" in config else {**config, "as_of": as_of}, utcnow())
    else:
        times = window(config, min(utcnow(), prediction_at), prediction=True, prior_day_only=True)
    as_of, cutoff_at = times["as_of"], times.get("cutoff_at")
    prepared = []
    for library, namespace in libraries.items():
        budget.check()
        try:
            profile = await asyncio.to_thread(knowledge.profile, namespace)
            retrieval = config.get("retrieval", "inherit")
            if retrieval == "inherit":
                retrieval = profile["retrieval"]
            validate_options(limit=limit, retrieval=retrieval, **ranking)
            prepared.append((library, namespace, profile, retrieval))
        except ServiceError as exc:
            emit_search(budget, key, as_of, filters, searched, (), config,
                        failure={"library_id": library, "code": exc.code})
            raise
    for library, namespace, profile, retrieval in prepared:
        budget.check()
        try:
            match = await asyncio.to_thread(knowledge.search, namespace, source, limit=limit,
                                            retrieval=retrieval, preset=config.get("preset", "stock"),
                                            **times, **ranking, **filters)
        except ServiceError as exc:
            emit_search(budget, key, as_of, filters, searched, (), config,
                        failure={"library_id": library, "code": exc.code})
            raise
        budget.check()
        batches.append([(library, item) for item in match["results"]])
        searched.append(library_receipt(library, profile, match))
    if legacy_output:
        fields = ("citation_id", "filename", "logical", "text", "document_id", "source_hash", "location", "metadata")
        hits = [{**{field: item[field] for field in fields if field in item},
                 **({"heading": item["heading"]} if item.get("heading") else {}),
                 "library_id": library, "source_version": item["document_id"], "as_of": as_of,
                 **({"cutoff_at": cutoff_at} if cutoff_at else {}),
                 **({"prior_day_only": True} if times.get("prior_day_only") else {})}
                for library, item in batches[0]]
    else:
        hits = merge_hits(batches, limit, **times)
    emit_search(budget, key, as_of, filters, searched, hits, config, cutoff_at=cutoff_at,
                elapsed_ms=round((perf_counter() - start) * 1000, 3))
    return {"result": hits, "hits": hits}
