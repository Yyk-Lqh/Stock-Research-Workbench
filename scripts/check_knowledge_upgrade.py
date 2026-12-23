#!/usr/bin/env python3
"""Rehearse a synthetic knowledge upgrade and encrypted round trip from the reviewed main commit."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "ff71b8ea3cd1dbfb39c6a7cf6cbb393bd53b6554"
RAW = b"BorealReceipt: revenue was 42 units."
META = {"document_date": "2024-12-31", "available_date": "2025-03-15", "topics": ["demo"]}
BACKUP_ENV = "KNOWLEDGE_UPGRADE_TEST_KEY"


def before_imports(source: Path):
    # Keep both the current checkout and an editable installation out of
    # the historical subprocess. A changed/missing reference must fail.
    sys.path.insert(0, str(source))
    import stock_predict_mailer

    assert Path(stock_predict_mailer.__file__).resolve().is_relative_to(source.resolve())


def isolated_master_keys():
    """Mask both keys after selecting the current or archived source tree."""
    from stock_predict_mailer.naming import LEGACY_ENV_PREFIX, env_key

    return {env_key("MASTER_KEY"): "", f"{LEGACY_ENV_PREFIX}_MASTER_KEY": ""}


def seed(app: Path):
    from stock_predict_mailer.control.memory import Memory
    from stock_predict_mailer.control.store import Store
    from stock_predict_mailer.private_knowledge.embedding import LOCAL_EMBEDDING
    from stock_predict_mailer.private_knowledge.service import Knowledge

    store = Store(app)
    memory = Memory(store)
    owner = memory.create_owner()["owner"]
    kb = Knowledge(store)
    key = kb.create_library(owner, {"name": "Synthetic archive"})["id"]
    scope = kb.library_owner(owner, key)
    did = kb.upload(scope, "sample.txt", RAW, META)["id"]
    assert kb.process_one()["status"] == "ready"
    result = kb.recall(scope, query="BorealReceipt", preset="general", retrieval="lexical")
    citation = result["results"][0]["citation_id"]
    kb.config(scope, LOCAL_EMBEDDING)
    with patch.object(kb.adapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]):
        generation = kb.rebuild(scope)["id"]
    with kb.db() as con:
        assert not con.execute("SELECT 1 FROM sqlite_schema WHERE name='library_options'").fetchone()
    return {"owner": owner, "library": key, "version": did, "citation": citation, "generation": generation}


def files(folder):
    return {str(entry.relative_to(folder)): hashlib.sha256(entry.read_bytes()).digest()
            for entry in folder.rglob("*") if entry.is_file()}


def audit(app, ids, *, updated):
    from stock_predict_mailer.control.memory import Memory
    from stock_predict_mailer.control.store import Store
    from stock_predict_mailer.private_knowledge.service import Knowledge

    store = Store(app)
    Memory(store)
    kb = Knowledge(store)
    owner = ids["owner"]
    scope = kb.library_owner(owner, ids["library"])
    assert kb.profile(scope)["name"] == "Synthetic archive"
    assert kb.original(scope, ids["version"])[1] == RAW
    assert "42 units" in json.dumps(kb.citation(scope, ids["citation"]))
    assert kb.recall_history(scope, 1)["items"][0]["filters"]["query"] == "BorealReceipt"
    old = kb.search(scope, "BorealReceipt", retrieval="lexical", as_of="2025-03-16")
    assert old["results"][0]["citation_id"] == ids["citation"]
    state = kb.verify_index(scope)
    assert state["ok"] and state["id"] == ids["generation"] and state["vectors"] == (2 if updated else 1), state
    if updated:
        assert kb.import_rules(scope)["chunk_size"] == 800
        assert kb.document(scope, ids["new"])["enabled"]
        assert kb.original(scope, ids["new"])[1] == RAW
        assert "43 units" in kb.document(scope, ids["new"], True)["chunks"][0]["text"]
    with kb.db() as con:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    return kb, scope


def verify(folder, ids):
    from stock_predict_mailer.agent_service.config import load
    from stock_predict_mailer.operations import backup, schema_planning

    app = folder / "app"
    crawler = folder / "crawler"
    crawler.mkdir()
    config = folder / "test.toml"
    config.write_text('workspace="app"\n[mail]\ntransport="file"\nsender="qa@example.invalid"\n', encoding="utf-8")
    cfg = load(config)
    legacy_files = files(app)
    plan = schema_planning.plan(cfg, crawler_workspace=crawler)
    assert plan["ready"] and plan["source_writes"] == 0
    rehearsal = schema_planning.plan(cfg, crawler_workspace=crawler, rehearse=True, expected_plan=plan["plan_id"])
    assert rehearsal["source_writes"] == 0 and all(item["target_verified"] for item in rehearsal["rehearsal"])
    assert legacy_files == files(app)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    def snapshot(name):
        archive, target = folder / (name + ".spmbak"), folder / name
        before = backup.plan(cfg, config, crawler_workspace=crawler, port=port)
        assert before["ready"], before["blockers"]
        state = files(app)
        receipt = backup.create(cfg, config, archive, before["plan_id"],
                                crawler_workspace=crawler, port=port, key_env=BACKUP_ENV)
        assert receipt["encrypted"] and RAW not in archive.read_bytes()
        assert backup.verify(archive, key_env=BACKUP_ENV)["archive_sha256"] == receipt["archive_sha256"]
        assert backup.restore(archive, target, key_env=BACKUP_ENV)["services_started"] == 0
        after = files(app)
        # Backup acquires the application's normal file locks. Only newly
        # created lock files may appear, all existing hashes must match.
        assert state.items() <= after.items()
        added = {Path(k).as_posix() for k in after.keys() - state.keys()}
        assert added <= {"pipeline.lock", "private-knowledge/pipeline.lock",
                         ".runtime/console/pipeline.lock", ".runtime/console/launch/pipeline.lock",
                         ".runtime/knowledge_worker/pipeline.lock", ".runtime/knowledge_worker/launch/pipeline.lock"}, added
        return target / "app"

    old_copy = snapshot("rollback")
    kb, scope = audit(app, ids, updated=False)
    assert schema_planning.plan(cfg, crawler_workspace=crawler)["state"] == "current"
    kb.import_rules(scope, {"chunk_size": 800, "segmentation": {"mode": "general", "overlap": 40}})
    revision = kb.revise(scope, ids["version"], {"action": "edit", "index": 0, "text": "BorealReceipt: revenue was 43 units."})
    with patch.object(kb.adapter, "embed", side_effect=lambda cfg, texts: [[1., 0.] for _ in texts]):
        assert kb.process_one()["status"] == "ready"
    ids["new"] = revision["id"]
    audit(app, ids, updated=True)
    audit(snapshot("recovered"), ids, updated=True)
    with closing(sqlite3.connect(old_copy / "private-knowledge" / "knowledge.sqlite3")) as con:
        assert not con.execute("SELECT 1 FROM sqlite_schema WHERE name='document_state'").fetchone()
        assert con.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
    return old_copy


def historical(path, mode, data):
    command = [sys.executable, "-I", "-X", "utf8", __file__, mode, str(path)]
    result = subprocess.run(command, input=json.dumps(data).encode(), capture_output=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace"))
    return json.loads(result.stdout)


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so the migration assertions stay enabled.")
    if len(sys.argv) == 3 and sys.argv[1] in ("seed", "rollback"):
        folder = Path(sys.argv[2]).resolve()
        if not sys.flags.isolated or not folder.name.startswith("knowledge-upgrade-"):
            raise RuntimeError("Use the isolated temporary rehearsal, never an existing database.")
        before_imports(folder / "base" / "src")
        if sys.argv[1] == "seed":
            app = folder / "app"
            app.mkdir()
            result = seed(app)
        else:
            from stock_predict_mailer.control.memory import Memory
            from stock_predict_mailer.control.store import Store
            from stock_predict_mailer.private_knowledge.service import Knowledge

            previous = json.load(sys.stdin.buffer)
            store = Store(folder / "rollback" / "app")
            Memory(store)
            kb = Knowledge(store)
            scope = kb.library_owner(previous["owner"], previous["library"])
            assert kb.original(scope, previous["version"])[1] == RAW
            assert "42 units" in json.dumps(kb.citation(scope, previous["citation"]))
            result = {"rollback": True}
        sys.stdout.buffer.write(json.dumps(result).encode())
        return
    if len(sys.argv) != 1:
        raise SystemExit("Run check_knowledge_upgrade.py without arguments")
    before_imports(ROOT / "src")
    isolated = {**isolated_master_keys(), BACKUP_ENV: Fernet.generate_key().decode()}
    with tempfile.TemporaryDirectory(prefix="knowledge-upgrade-") as tmp, patch.dict(os.environ, isolated):
        folder = Path(tmp).resolve()
        archive = folder / "baseline.zip"
        subprocess.run(["git", "archive", "--format=zip", f"--output={archive}", BASELINE, "src"],
                       cwd=ROOT, check=True)
        with zipfile.ZipFile(archive) as code:
            code.extractall(folder / "base")
        ids = historical(folder, "seed", {})
        with patch("socket.socket.connect", side_effect=AssertionError("No external services in upgrade rehearsal")):
            verify(folder, ids)
        assert historical(folder, "rollback", ids) == {"rollback": True}
        print(json.dumps({"baseline": BASELINE, "source_writes_in_rehearsal": 0, "encrypted_restore_points": 2,
                          "versions": 2, "preserved": ["original", "history", "document", "citation", "index"],
                          "embedding": "deterministic stub", "rollback_on_baseline": True, "integrity": "ok"}))


if __name__ == "__main__":
    main()
