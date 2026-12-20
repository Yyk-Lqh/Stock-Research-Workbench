"""Text retrieval across libraries in one authorized workflow scope."""
import asyncio
import json
from itertools import zip_longest

from ..agent_service.contracts import ServiceError, utcnow
from ..private_knowledge.service import stock_codes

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


async def model_scope(engine, request, values, budget, spec, key, kind, config):
    """Recheck direct retrieval references before rendering any model message."""
    from .workflow_values import KNOWLEDGE_KINDS, reference_requirements, resolve

    sources = {node["id"] for node in spec.get("graph", {}).get("nodes", ())
               if node["data"]["type"] in KNOWLEDGE_KINDS}
    dedicated = config.get("context")
    if not sources and not dedicated:
        return values, None
    # A pause round-trips values through JSON, so identify aliases by their
    # producing node and port, never by object identity or by payload shape.
    references = {}
    if dedicated:
        references[dedicated.partition(".")[0]] = dedicated
    for ref, _ in reference_requirements({"type": kind, "config": config}, {}, key):
        if ref and ref in values:
            source, _, port = ref.partition(".")
            if source in sources and port in ("hits", "result"):
                references.setdefault(source, ref)
    scope, context = dict(values), None
    for source, ref in references.items():
        hits = resolve(values, ref, key)
        selected = await model_context(engine.knowledge, request["_knowledge_owner"], hits, budget, key, ref)
        if ref == dedicated:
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
