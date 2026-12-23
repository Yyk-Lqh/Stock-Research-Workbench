"""Run document-version retrieval benchmarks with synthetic data only, offline by default."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sqlite3
from datetime import datetime
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

from cryptography.fernet import Fernet

from stock_predict_mailer.agent_service.contracts import ServiceError
from stock_predict_mailer.control.memory import Memory
from stock_predict_mailer.control.store import Store
from stock_predict_mailer.control.workflow_knowledge import merge_hits
from stock_predict_mailer.private_knowledge.service import Knowledge

DATA = Path(__file__).resolve().parents[1] / "examples/knowledge-eval"
SUITES = ("financial", "general", "holdout", "ranking", "variants", "transfer")


def load_suite(name):
    if name in ("financial", "ranking", "variants", "transfer"):
        payload = json.loads((DATA / f"{name}-validation.json").read_text(encoding="utf-8"))
    else:
        root = DATA / "general-rag"
        path = root / ("holdout.json" if name == "holdout" else "cases.json")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if name == "general":
            payload["documents"] = {path.stem: {"text": path.read_text(encoding="utf-8")} for path in sorted((root / "documents").glob("*.txt"))}
        for document in payload["documents"].values():
            document["metadata"] = {"companies": document.get("companies", [])}
        for case in payload["cases"]:
            case["gold"] = case["expect"].get("logical", [])
            case["keywords"] = case["expect"].get("keywords", [])
        payload["as_of"] = "2026-01-01"
    ids = set()
    for case in payload["cases"]:
        if case["id"] in ids or not set(case["gold"]) <= payload["documents"].keys():
            raise ValueError(f"Invalid benchmark case {case['id']}")
        ids.add(case["id"])
    return payload


def suite_digest(suite):
    """Include document order, per-case filters and gold labels in the reproducibility record."""
    serialized = json.dumps(suite, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serialized.encode()).hexdigest()


def publish(folder, suite, ollama):
    # An isolated random key prevents a developer's environment or configured
    # credentials from selecting a real workspace or another person's library.
    store = Store(folder, Fernet.generate_key())
    kb = Knowledge(store, require_embeddings=ollama)
    owner = Memory(store).create_owner()["owner"]
    namespaces, versions = index_documents(kb, owner, suite)
    return kb, namespaces, versions


def index_documents(kb, owner, suite):
    """Use the same publication order, document versions and metadata in the generation replay."""
    namespaces, versions = {"default": owner}, {}
    for name, doc in suite["documents"].items():
        library = doc.get("library", "default")
        if library not in namespaces:
            lib = kb.create_library(owner, {"name": library})
            namespaces[library] = kb.library_owner(owner, lib["id"])
        scope = namespaces[library]
        metadata = doc.get("metadata", {})
        if "available_at" not in metadata:
            metadata = {"available_date": "2026-01-01", "document_date": "2026-01-01", **metadata}
        raw = doc["text"].encode()
        item = kb.upload(scope, doc.get("filename", name + ".txt"), raw, metadata, logical=doc.get("logical", name))
        version = item["id"]
        result = kb.process_one(target=(scope, version))
        if not result or result["status"] != "ready":
            raise RuntimeError(f"Index failed: {name}, {result and result['error']}")
        versions[version] = (name, library, hashlib.sha256(raw).hexdigest(), metadata)
    return namespaces, versions


def retrieve(kb, namespaces, case, options, *, failures=None):
    libraries = case.get("libraries", ["default"])
    start = perf_counter()
    batches, modes, relations = [], set(), []
    for library in libraries:
        response = kb.search(namespaces[library], case["query"], **options)
        modes.add(response["retrieval_mode"])
        if failures is not None and (code := response.get("diagnostics", {}).get("vector_error")):
            failures.add(code)
        relations.extend(response["relations"])
        batches.append([(library, item) for item in response["results"]])
    if len(batches) == 1:
        hits = [{**item, "library_id": library} for library, item in batches[0]]
    else:
        hits = merge_hits(batches, options["limit"], as_of=options["as_of"], cutoff_at=options.get("cutoff_at"))
    return hits, modes, relations, (perf_counter() - start) * 1000


def too_late(metadata, window):
    """Check fixture timestamps independently of the application's visibility helper."""
    if "available_at" in metadata:
        available = datetime.fromisoformat(metadata["available_at"])
        if "cutoff_at" in window:
            return available > datetime.fromisoformat(window["cutoff_at"])
        date = available.date().isoformat()
    else:
        date = metadata["available_date"]
    return date > window["as_of"] or (window.get("prior_day_only", False) and date == window["as_of"])


def measure(kb, namespaces, versions, case, options, repeat):
    latencies = []
    failures = set()
    previous = None
    for attempt in range(repeat):
        hits, modes, relations, elapsed = retrieve(kb, namespaces, case, options, failures=failures)
        latencies.append(elapsed)
        key = [(item["library_id"], item["citation_id"]) for item in hits]
        if attempt and key != previous:
            raise RuntimeError(f"Unstable ranking for {case['id']}")
        previous = key
    window = {key: options[key] for key in ("as_of", "cutoff_at", "prior_day_only") if key in options}
    gold = set(case["gold"])
    gains, shown, relevant = [], [], set()
    leaks, verified, relevant_citations = 0, 0, 0
    for hit in hits:
        name, library, source_hash, metadata = versions[hit["document_id"]]
        shown.append(name)
        matched = name in gold and case.get("contains", "") in hit["text"]
        gains.append(int(matched and name not in relevant))
        if matched:
            relevant.add(name)
        leaks += int(too_late(metadata, window))
        try:
            kb.check_hit(namespaces[library], hit, **window)
        except ServiceError:
            continue
        if library == hit["library_id"] and library in case.get("libraries", ["default"]) and source_hash == hit["source_hash"]:
            verified += 1
            relevant_citations += int(matched)
    checks = all(any(word in item["text"] for item in hits) for word in case.get("keywords", []))
    checks &= not case.get("relation") or bool(relations)
    passed = (gold == relevant and checks) if gold else not hits
    result = {"id": case["id"], "shown": shown, "gold": sorted(gold),
              "passed": passed and not leaks and verified == len(hits) and "unavailable" not in modes,
              "vector_errors": sorted(failures),
              "modes": sorted(modes), "verified": verified, "relevant_citations": relevant_citations, "leaks": leaks,
              "elapsed_ms": [round(t, 3) for t in latencies]}
    if gold:
        ideal = sum(1 / math.log2(i + 2) for i in range(min(options["limit"], len(gold))))
        result.update(recall=len(relevant) / len(gold), precision=len(relevant) / options["limit"],
                      reciprocal_rank=1 / (1 + gains.index(1)) if relevant else 0.0,
                      ndcg=sum(gain / math.log2(i + 2) for i, gain in enumerate(gains)) / ideal)
    return result


def summary(results):
    positive = [r for r in results if r["gold"]]
    negative = [r for r in results if not r["gold"]]
    returned = sum(len(r["shown"]) for r in results)
    verified = sum(r["verified"] for r in results)
    relevant = sum(r["relevant_citations"] for r in results)
    times = sorted(t for r in results for t in r["elapsed_ms"])
    fp = sum(bool(r["shown"]) for r in negative)
    metrics = {label: round(mean(r[key] for r in positive), 4) if positive else None
               for label, key in (("recall_at_k", "recall"), ("precision_at_k", "precision"), ("mrr", "reciprocal_rank"), ("ndcg_at_k", "ndcg"))}
    return {"positive": len(positive), "negative": len(negative), "passed": sum(r["passed"] for r in results),
            "false_positives": fp, "false_positive_rate": round(fp / len(negative), 4) if negative else None,
            **metrics, "citations": returned, "verified_citations": verified, "relevant_citations": relevant,
            "citation_integrity": round(verified / returned, 4) if returned else None,
            "citation_relevance": round(relevant / returned, 4) if returned else None, "future_leaks": sum(r["leaks"] for r in results),
            "queries": len(times), "mean_ms": round(mean(times), 2), "p95_ms": round(times[math.ceil(len(times) * .95) - 1], 2),
            "vector_error_cases": sum(bool(item["vector_errors"]) for item in results),
            "effective_modes": sorted({mode for item in results for mode in item["modes"]})}


def benchmark(name, args):
    suite = load_suite(name)
    with TemporaryDirectory(prefix="kb-quality-") as folder:
        kb, namespaces, versions = publish(Path(folder), suite, args.ollama)
        config = kb.config(namespaces["default"])
        options = {"limit": args.limit, "as_of": suite["as_of"], "retrieval": args.retrieval}
        if args.rerank != "off":
            options["rerank"] = args.rerank
        results = [measure(kb, namespaces, versions, case, {**options, "preset": case.get("preset", "stock"), **case.get("kwargs", {})}, args.repeat)
                   for case in suite["cases"]]
        return {"documents": len(versions), "libraries": len(namespaces), "suite_sha256": suite_digest(suite),
                "model": config["active_model"], "config_version": config["version"] if config["active_model"] else None,
                "dimension": config["dimension"], "metrics": summary(results), "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=(*SUITES, "all"), default="financial")
    parser.add_argument("--ollama", action="store_true", help="Use local embeddinggemma:latest (127.0.0.1:11434).")
    parser.add_argument("--limit", type=int, choices=range(1, 21), default=3)
    parser.add_argument("--repeat", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--retrieval", choices=("auto", "lexical", "vector"), default="auto")
    parser.add_argument("--rerank", choices=("off", "local"), default="off")
    args = parser.parse_args()
    if args.retrieval == "vector" and not args.ollama:
        parser.error("--retrieval vector requires --ollama")
    names = SUITES if args.suite == "all" else [args.suite]
    reports = {name: benchmark(name, args) for name in names}
    print(json.dumps({"environment": {"system": platform.platform(), "python": platform.python_version(),
                                      "sqlite": sqlite3.sqlite_version}, "settings": vars(args), "suites": reports},
                     ensure_ascii=False, indent=2))
    if any(r["metrics"]["future_leaks"] or r["metrics"]["verified_citations"] != r["metrics"]["citations"]
           or args.ollama and r["metrics"]["vector_error_cases"] for r in reports.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
