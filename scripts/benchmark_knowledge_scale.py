#!/usr/bin/env python3
"""Measure SQLite, parsing and retrieval overhead with synthetic, isolated row data.

Run once in each revision with --baseline and without. The fixed vector adapter tests
storage and exhaustive scan cost only. Use benchmark_knowledge_quality.py for relevance.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import tempfile
import tracemalloc
import zipfile
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from check_knowledge_upgrade import BASELINE, ROOT, before_imports, isolated_master_keys


def corpus(number, rows):
    lines = ["company,metric,value,unit,observation"]
    for index in range(rows):
        lines.append(f"演练企业{number:03},经营现金流净额,{9000+index},万元,Report{number:03}Row{index:04} 已核对")
    return ("\n".join(lines) + "\n").encode()


def sample(action, rounds):
    action()
    times = []
    for _ in range(rounds):
        start = perf_counter()
        action()
        times.append((perf_counter() - start) * 1000)
    return {"mean_ms": round(statistics.mean(times), 2),
            "p95_ms": round(sorted(times)[math.ceil(rounds * .95) - 1], 2)}


def run(folder, args):
    from stock_predict_mailer.control.memory import Memory
    from stock_predict_mailer.control.store import Store
    from stock_predict_mailer.private_knowledge.embedding import LOCAL_EMBEDDING
    from stock_predict_mailer.private_knowledge.service import Knowledge

    store = Store(folder / "synthetic")
    owner = Memory(store).create_owner()["owner"]
    kb = Knowledge(store)
    batches = []
    vector = [1., *([0.] * (args.dimension - 1))]

    def embed(cfg, texts):
        batches.append(len(texts))
        return [vector] * len(texts)

    digest = hashlib.sha256()
    start = perf_counter()
    for i in range(args.documents):
        data = corpus(i, args.rows)
        digest.update(data)
        kb.upload(owner, f"report{i:03}.csv", data, {"available_date": "2025-03-01", "topics": [f"class{i % 8}"]})
        result = kb.process_one()
        if result["status"] != "ready":
            raise RuntimeError("The synthetic document did not publish: " + str(result.get("error")))
    publish_ms = (perf_counter() - start) * 1000
    kb.config(owner, LOCAL_EMBEDDING)
    kb.adapter.embed = embed
    start = perf_counter()
    rebuilt = kb.rebuild(owner)
    rebuild_ms = (perf_counter() - start) * 1000
    if rebuilt["dimension"] != args.dimension:
        raise AssertionError(rebuilt["dimension"])
    with kb.db() as con:
        chunks = con.execute("SELECT count(*) FROM chunks").fetchone()[0]
        if chunks != args.rows * args.documents or con.execute("SELECT count(*) FROM vectors").fetchone()[0] != chunks:
            raise AssertionError(f"Incomplete row or index count: {chunks}")
    report = {"source": BASELINE if args.baseline else "working-tree", "corpus_sha256": digest.hexdigest(),
              "python": platform.python_version(), "system": platform.system(), "configuration": vars(args),
              "chunks": chunks, "adapter": "synthetic unit vectors, no model", "publish_ms": round(publish_ms, 2),
              "rebuild_ms": round(rebuild_ms, 2), "index_calls": len(batches), "largest_batch": max(batches)}

    target = f"Report{args.documents - 1:03}Row{args.rows - 1:04}"

    def recall(mode, filtered=False):
        result = kb.search(owner, target, limit=3, preset="general", retrieval=mode, as_of="2025-04-01",
                           **({"topic": f"class{(args.documents - 1) % 8}"} if filtered else {}))
        if not any(target in hit["text"] for hit in result["results"]):
            raise AssertionError("Exact synthetic row missing")
        if mode == "auto" and result["retrieval_mode"] != "hybrid":
            raise AssertionError("Vector execution unexpectedly degraded")

    report["first_page"] = sample(lambda: kb.catalog(owner, limit=20), args.rounds)
    report["lexical"] = sample(lambda: recall("lexical"), args.rounds)
    report["hybrid"] = sample(lambda: recall("auto"), args.rounds)
    report["hybrid_topic_filter"] = sample(lambda: recall("auto", True), args.rounds)
    gc.collect()
    tracemalloc.start()
    recall("auto")
    report["hybrid_python_peak_mib"] = round(tracemalloc.get_traced_memory()[1] / 1048576, 2)
    tracemalloc.stop()
    print(json.dumps(report, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="Read the frozen main revision via git archive")
    parser.add_argument("--documents", type=int, default=32)
    parser.add_argument("--rows", type=int, default=96)
    parser.add_argument("--dimension", type=int, default=128)
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    if (not 1 <= args.documents <= 500 or not 1 <= args.rows <= 1000 or not 1 <= args.dimension <= 4096 or
            not 1 <= args.rounds <= 100 or args.documents * args.rows * args.dimension > 20_000_000):
        parser.error("Use 1–500 documents, 1–1000 rows, dimension 1–4096, 1–100 rounds and ≤20M vector entries.")
    with tempfile.TemporaryDirectory(prefix="knowledge-scale-") as tmp:
        folder = Path(tmp)
        source = ROOT
        if args.baseline:
            archive = folder / "base.zip"
            subprocess.run(["git", "archive", "--format=zip", f"--output={archive}", BASELINE, "src"], cwd=ROOT, check=True)
            with zipfile.ZipFile(archive) as code:
                code.extractall(folder / "base")
            source = folder / "base"
        before_imports(source / "src")
        isolated = isolated_master_keys()
        with patch.dict(os.environ, isolated), patch("socket.socket.connect", side_effect=AssertionError("Offline only")):
            run(folder, args)


if __name__ == "__main__":
    main()
