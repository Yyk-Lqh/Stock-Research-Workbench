"""Batched, revision-fenced publication. No model I/O holds a SQLite write lock."""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import timedelta
from time import monotonic

from ..agent_service.contracts import ServiceError, utcnow
from . import management
from .embedding import configuration, index_identity, local_endpoint
from .query import terms
from .retrieval import checked_vectors

BATCH = 16
# Historical versions are required for point-in-time queries. Pausing the current
# version excludes the entire timeline until the user explicitly resumes it.
SEARCHABLE_CHUNKS = """FROM chunks c JOIN documents d ON c.doc=d.id AND c.owner=d.owner
    WHERE d.owner=? AND d.status='ready' AND d.step='indexed' AND d.logical IN
    (SELECT logical FROM documents WHERE owner=? AND active=1 AND step='indexed')"""


def validate(vectors, length, dimension=None):
    if not isinstance(vectors, list) or len(vectors) != length:
        raise ServiceError("EMBEDDING_INVALID", "向量数量无效")
    for vector in vectors:
        try:
            if (not isinstance(vector, list) or not vector or any(type(n) not in (float, int) for n in vector)
                    or not math.isclose(math.hypot(*vector), 1., abs_tol=1e-5)):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise ServiceError("EMBEDDING_INVALID", "模型向量数值无效") from None
        if dimension is None:
            dimension = len(vector)
        if len(vector) != dimension:
            raise ServiceError("EMBEDDING_DIMENSION", "模型或批次间向量维度不一致")
    return dimension


def _close(con, owner, gid, status, code):
    changed = con.execute("""UPDATE generations SET status=?,error=?
        WHERE id=? AND owner=? AND status='building'""", (status, code, gid, owner)).rowcount
    if changed:
        con.execute("DELETE FROM vectors WHERE generation=?", (gid,))
        con.execute("UPDATE generation_jobs SET updated=? WHERE generation=?", (utcnow().isoformat(), gid))
    return changed


def recover(con, owner=None):
    # Max model timeout is two minutes. A live build updates after each batch.
    expired = (utcnow() - timedelta(minutes=10)).isoformat()
    stale = con.execute("""SELECT g.owner,g.id FROM generations g LEFT JOIN generation_jobs j ON j.generation=g.id
        WHERE g.status='building' AND (? IS NULL OR g.owner=?) AND (j.updated IS NULL OR j.updated<?)""",
                        (owner, owner, expired)).fetchall()
    for namespace, gid in stale:
        _close(con, namespace, gid, "failed", "INTERRUPTED")


def cancel(kb, owner, gid):
    kb.check_owner(owner)
    with kb.db() as con:
        con.execute("BEGIN IMMEDIATE")
        management.require_open(con, owner)
        if not _close(con, owner, gid, "cancelled", "CANCELLED"):
            raise ServiceError("INVALID_STATE", "只能取消本库正在构建的索引")
    return {"id": gid, "status": "cancelled"}


def _check(con, owner, revision, gid=None):
    management.require_open(con, owner)
    if gid and not con.execute("SELECT 1 FROM generations WHERE id=? AND owner=? AND status='building'", (gid, owner)).fetchone():
        raise ServiceError("CANCELLED", "构建已中止，原索引保留")
    if con.execute("SELECT revision FROM owners WHERE owner=?", (owner,)).fetchone()[0] != revision:
        raise ServiceError("INDEX_CHANGED", "资料或模型授权在处理期间改变，原索引保留，请重试", True)


def _insert(con, gid, rows, vectors):
    con.executemany("INSERT OR REPLACE INTO vectors VALUES (?,?,?)",
                    ((gid, row["id"], json.dumps(vector, allow_nan=False, separators=(",", ":")))
                     for row, vector in zip(rows, vectors, strict=True)))


def full_text_terms(chunk, metadata):
    """Use the same tokenization for initial publication, local verification and repair."""
    return " ".join(terms(" ".join((chunk.get("heading", ""), chunk["text"], metadata))))


def _repair_fts(con, owner):
    # A single pass in the publication transaction. The outer cursor scans
    # immutable chunks, not the FTS rows being corrected by the inner lookup.
    rows = con.execute("SELECT c.id,c.body,d.metadata,(SELECT terms FROM chunk_fts WHERE rowid=c.id) "
                       + SEARCHABLE_CHUNKS, (owner, owner))
    for cid, body, meta, indexed in rows:
        expected = full_text_terms(json.loads(body), meta)
        if indexed != expected:
            con.execute("INSERT OR REPLACE INTO chunk_fts(rowid,terms) VALUES (?,?)", (cid, expected))


def _build_vectors(kb, owner, revision, gid, cfg, count):
    if not count:
        return (validate(kb.adapter.embed(cfg, ["维度测试"]), 1) if cfg["provider"] != "none" else None), 0
    dimension, cursor, done = None, 0, 0
    buffered, saved = [], None
    with kb.db() as con:
        # Scope IDs once. An ordered LIMIT over the document join for every
        # model request otherwise sorts the remaining corpus once per batch.
        con.execute("BEGIN")
        _check(con, owner, revision, gid)
        con.execute("CREATE TEMP TABLE rebuild_ids(id INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO rebuild_ids SELECT c.id " + SEARCHABLE_CHUNKS, (owner, owner))
        con.commit()
        while done < count:
            con.execute("BEGIN")
            _check(con, owner, revision, gid)
            rows = con.execute("""SELECT c.id,c.body FROM rebuild_ids r CROSS JOIN chunks c ON c.id=r.id
                WHERE r.id>? AND c.owner=? ORDER BY r.id LIMIT ?""", (cursor, owner, BATCH)).fetchall()
            con.commit()  # No read or write lock across a model call.
            if not rows:
                raise ServiceError("INDEX_CHANGED", "待处理分段发生改变，请重试", True)
            vectors = kb.adapter.embed(cfg, [json.loads(row["body"])["text"] for row in rows])
            if cfg["provider"] == "none" and not vectors and not done:
                # Local adapters may provide vectors even without a configured service.
                break
            dimension = validate(vectors, len(rows), dimension)
            cursor, done = rows[-1]["id"], done + len(rows)
            # Publish progress after the first batch and at least every second
            # between calls. Group fast local batches into bounded disk writes.
            buffered.extend((row["id"], vector) for row, vector in zip(rows, vectors, strict=True))
            if (done < count and len(buffered) < 128 and len(buffered) * dimension < 262144
                    and saved is not None and monotonic() - saved < 1.):
                continue
            con.execute("BEGIN IMMEDIATE")
            _check(con, owner, revision, gid)
            con.executemany("INSERT INTO vectors VALUES (?,?,?)",
                            ((gid, cid, json.dumps(vec, allow_nan=False, separators=(",", ":"))) for cid, vec in buffered))
            con.execute("UPDATE generation_jobs SET completed=?,updated=? WHERE generation=?",
                        (done, utcnow().isoformat(), gid))
            con.commit()
            buffered.clear()
            saved = monotonic()
    return dimension, done

def rebuild(kb, owner, *, local_only):
    kb.ensure(owner)
    gid = uuid.uuid4().hex
    with kb.db() as con:
        con.execute("BEGIN IMMEDIATE")
        management.require_open(con, owner)
        recover(con, owner)
        if con.execute("SELECT 1 FROM generations WHERE owner=? AND status='building'", (owner,)).fetchone():
            raise ServiceError("INDEX_BUSY", "本库正在重建索引，请查看任务进度或先取消", True)
        revision, blob = con.execute("SELECT revision,config FROM owners WHERE owner=?", (owner,)).fetchone()
        cfg = kb._embedding_config(blob)
        if local_only and not local_endpoint(cfg):
            raise ServiceError("EMBEDDING_REBUILD_REQUIRED", "请确认外发授权并手动重建索引", True)
        count = con.execute("SELECT COUNT(*) " + SEARCHABLE_CHUNKS, (owner, owner)).fetchone()[0]
        now = utcnow().isoformat()
        snapshot = {k: v for k, v in cfg.items() if k != "api_key"}
        con.execute("INSERT INTO generations VALUES (?,?,?,NULL,'building',NULL)", (gid, owner, kb.seal(snapshot)))
        con.execute("INSERT INTO generation_jobs VALUES (?,?,?,0,?)", (gid, now, now, count))
    try:
        configuration(cfg)
        dimension, done = _build_vectors(kb, owner, revision, gid, cfg, count)
        with kb.db() as con:
            con.execute("BEGIN IMMEDIATE")
            _check(con, owner, revision, gid)
            expected = count if dimension else 0
            if done != expected or con.execute("SELECT COUNT(*) FROM vectors WHERE generation=?", (gid,)).fetchone()[0] != expected:
                raise ServiceError("EMBEDDING_INVALID", "分段和向量数量不一致，原索引保留")
            _repair_fts(con, owner)
            con.execute("UPDATE generations SET status='retired' WHERE owner=? AND status='active'", (owner,))
            con.execute("UPDATE generations SET status='active',dimension=? WHERE id=?", (dimension, gid))
            con.execute("UPDATE generation_jobs SET completed=total,updated=? WHERE generation=?", (utcnow().isoformat(), gid))
            con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
    except BaseException as exc:
        with kb.db() as con:
            _close(con, owner, gid, "failed", exc.code if isinstance(exc, ServiceError) else "EMBEDDING_FAILED")
        raise
    return {"id": gid, "status": "active", "dimension": dimension, "chunks": count, "model": cfg["model"], "version": cfg["version"]}


def prepare_resume(kb, owner, ids):
    """Fill only missing vectors while a timeline is still invisible, then fence the atomic enable."""
    with kb.db() as con:
        con.execute("BEGIN")
        management.require_open(con, owner)
        revision, blob = con.execute("SELECT revision,config FROM owners WHERE owner=?", (owner,)).fetchone()
        for did in ids:
            row = kb._row(con, owner, did)
            if not row["active"] or row["status"] != "ready" or row["step"] != "disabled":
                raise ServiceError("INVALID_STATE", "请选择已停用的当前文档版本")
            kb._require_company_label_slot(con, owner, row["logical"])
        active = con.execute("SELECT * FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()
    if not active or not active["dimension"]:
        if kb.require_embeddings:
            raise ServiceError("EMBEDDING_REBUILD_REQUIRED", "请先按当前配置重建索引")
        return revision
    cfg = kb._authorize_generation(kb.opened(active["config"]), kb._embedding_config(blob), require_current=True)
    cursor = 0
    while True:
        with kb.db() as con:
            con.execute("BEGIN")
            _check(con, owner, revision)
            rows = con.execute("""SELECT c.id,c.body FROM chunks c JOIN documents d ON d.id=c.doc AND d.owner=c.owner
                WHERE d.owner=? AND d.status='ready' AND d.step IN ('disabled','indexed') AND d.logical IN
                (SELECT logical FROM documents WHERE owner=? AND id IN (SELECT value FROM json_each(?)))
                AND NOT EXISTS (SELECT 1 FROM vectors WHERE generation=? AND chunk=c.id)
                AND c.id>? ORDER BY c.id LIMIT ?""", (owner, owner, json.dumps(ids), active["id"], cursor, BATCH)).fetchall()
        if not rows:
            return revision
        vectors = kb.adapter.embed(cfg, [json.loads(row["body"])["text"] for row in rows])
        validate(vectors, len(rows), active["dimension"])
        with kb.db() as con:
            con.execute("BEGIN IMMEDIATE")
            _check(con, owner, revision)
            _insert(con, active["id"], rows, vectors)
        cursor = rows[-1]["id"]


def verify(kb, owner):
    kb.ensure(owner)
    total = fts = valid = 0
    with kb.db() as con:
        con.execute("BEGIN")
        management.require_open(con, owner)
        current = kb._embedding_config(con.execute("SELECT config FROM owners WHERE owner=?", (owner,)).fetchone()[0])
        active = con.execute("SELECT id,dimension,config FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()
        gid, dimension, blob = active if active else (None, None, None)
        saved = kb.opened(blob) if blob else None
        compatible = (current["provider"] == "none" if not saved else
                      index_identity(saved) == index_identity(current)
                      and (current["provider"] == "none" or local_endpoint(current) or current["allow_external"]))
        for cid, body, meta, text, raw in con.execute("""SELECT c.id,c.body,d.metadata,
                (SELECT terms FROM chunk_fts WHERE rowid=c.id),
                (SELECT vector FROM vectors WHERE generation=? AND chunk=c.id) """ + SEARCHABLE_CHUNKS, (gid, owner, owner)):
            total += 1
            fts += int(text == full_text_terms(json.loads(body), meta))
            if dimension:
                try:
                    checked_vectors([(cid, raw)], {cid}, dimension)
                except ServiceError:
                    continue
                valid += 1
    ok = compatible and total == fts and (valid == total if dimension else current["provider"] == "none")
    return {"id": gid, "dimension": dimension, "chunks": total, "fts": fts, "vectors": valid,
            "compatible": compatible, "ok": ok}


def history(kb, owner):
    kb.ensure(owner)
    with kb.db() as con:
        con.execute("BEGIN")
        management.require_open(con, owner)
        rows = con.execute("""SELECT g.id,g.status,g.dimension,g.error,g.config,j.started,j.updated,j.completed,j.total
            FROM generations g LEFT JOIN generation_jobs j ON j.generation=g.id WHERE g.owner=? ORDER BY g.rowid DESC""",
                           (owner,)).fetchall()
    result = []
    for row in rows:
        cfg = kb.opened(row["config"])
        visible = {k: v for k, v in cfg.items() if k != "api_key"}
        fingerprint = hashlib.sha256(json.dumps(visible, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
        result.append({**{k: row[k] for k in row.keys() if k != "config"}, "model": cfg["model"],
                       "version": cfg["version"], "fingerprint": fingerprint.hexdigest()})
    return result
