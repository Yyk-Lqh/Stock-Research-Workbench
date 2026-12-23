"""Replay the 22 synthetic transfer questions with local Ollama. No downloads or real workspace."""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.fernet import Fernet

from stock_predict_mailer.agent_service.contracts import ServiceError, utcnow
from stock_predict_mailer.control import model_catalog, ollama_models
from stock_predict_mailer.control.knowledge_rag import generate_answer
from stock_predict_mailer.control.knowledge_scope import verify_hits, window
from stock_predict_mailer.control.orchestrator import Orchestrator
from stock_predict_mailer.control.store import Store

if __package__:
    from . import benchmark_knowledge_quality as bench
else:
    import benchmark_knowledge_quality as bench

GENERATOR = "qwen2.5:1.5b"
EMBEDDING = "embeddinggemma:latest"


def observation(case, found, rag, versions):
    """Measure source provenance separately from the human judgment of an answer."""
    if rag.get("simulated"):
        raise RuntimeError(f"{case['id']}: simulated answer")
    mapping = {hit["citation_id"]: versions[hit["document_id"]][0] for hit in found["results"]}
    if len(mapping) != len(found["results"]):
        raise RuntimeError(f"{case['id']}: repeated citation")
    sections = []
    for section in rag["sections"]:
        ids = section["citation_ids"]
        if not ids or not set(ids).issubset(mapping):
            raise RuntimeError(f"{case['id']}: unknown citation")
        sections.append({"text": section["text"], "sources": [mapping[key] for key in ids]})
    if (rag["status"] not in {"answered", "failed", "insufficient"} or (rag["status"] == "answered") != bool(sections)
            or not mapping and rag["status"] != "insufficient"):
        raise RuntimeError(f"{case['id']}: inconsistent answer status")
    return {"id": case["id"], "question": case["query"], "as_of": found["as_of"], "gold": case["gold"],
            "retrieved": list(mapping.values()), "status": rag["status"], "code": rag.get("code"),
            "reason": rag.get("reason"), "sections": sections}


async def replay(folder, port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid loopback port")
    url = f"http://127.0.0.1:{port}"
    suite = bench.load_suite("transfer")
    store = Store(folder, Fernet.generate_key())
    engine = Orchestrator(store, require_embeddings=True)
    owner = engine.memory.local_knowledge_owner()
    model = (await ollama_models.install(store, {"base_url": url, "models": [{"model": GENERATOR}]}))["models"][0]
    # The temporary profile uses a fixed decoding temperature and allows for CPU cold starts.
    model = store.put("models", {**model, "parameters": {**model["parameters"], "temperature": 0},
                                 "timeout_seconds": 45}, model["id"])
    result = await engine.models.test(model["id"], store.settings())
    receipt = model_catalog.save_receipt(store, model, result=result)
    if "knowledge_answer" not in receipt["capabilities"]:
        raise RuntimeError("Ollama failed the knowledge answer diagnostic. Check the local model and try warming it first.")

    kb = engine.knowledge
    kb.config(owner, {"provider": "ollama", "model": EMBEDDING, "base_url": url,
                      "version": "1", "allow_external": False, "timeout_seconds": 90})
    scopes, versions = bench.index_documents(kb, owner, suite)
    index = kb.verify_index(owner)
    if (len(scopes) != 1 or not index["ok"] or index["dimension"] != 768
            or not index["chunks"] == index["vectors"] == index["fts"] == len(suite["documents"])):
        raise RuntimeError("Unexpected transfer index")
    rows = []
    for case in suite["cases"]:
        cutoff = window({"as_of": case.get("kwargs", {}).get("as_of", suite["as_of"])}, utcnow())
        found = kb.search(owner, case["query"], preset=case["preset"], limit=3, retrieval="auto", rerank="off", **cutoff)
        if found["diagnostics"].get("vector_error"):
            raise RuntimeError(f"{case['id']}: query embedding failed")
        rag = await generate_answer(engine, found, case["query"], model["id"], owner=owner,
                                    model_revision=model["config_revision"])
        verify_hits(kb, owner, found)
        rows.append(observation(case, found, rag, versions))
    return {"suite_sha256": bench.suite_digest(suite), "model": GENERATOR, "embedding": EMBEDDING,
            "timeout_seconds": model["timeout_seconds"], "temperature": model["parameters"]["temperature"],
            "dimension": index["dimension"], "counts": dict(Counter(row["status"] for row in rows)),
            "no_hits": sum(not row["retrieved"] for row in rows),
            "evidence_checks": dict(Counter(row["reason"] for row in rows if row["reason"])),
            "answered_without_gold": [row["id"] for row in rows if row["sections"] and not row["gold"]],
            "citations_checked": sum(len(part["sources"]) for row in rows for part in row["sections"]),
            "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama", action="store_true", required=True, help="Send only the synthetic suite and diagnostics to loopback Ollama.")
    parser.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid loopback port")
    try:
        with TemporaryDirectory(prefix="synthetic-kb-answers-") as folder:
            report = asyncio.run(replay(Path(folder), args.port))
    except ServiceError as exc:
        raise SystemExit(f"Ollama test could not complete ({exc.code})") from None
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["counts"].get("failed"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
