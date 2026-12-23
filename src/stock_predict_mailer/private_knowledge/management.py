"""Library-level settings and lightweight operational state, separate from immutable evidence."""
from __future__ import annotations

from ..agent_service.contracts import ServiceError, utcnow
from .embedding import index_identity, local_endpoint
from .parsing import segment_options


def initialize(con):
    # Optional tables. No rewrite or backfill of a user's documents is required.
    con.executescript("""
        CREATE TABLE IF NOT EXISTS library_options (
            owner TEXT PRIMARY KEY, archived INTEGER NOT NULL DEFAULT 0, rules BLOB, updated TEXT);
        CREATE TABLE IF NOT EXISTS document_state (
            document TEXT PRIMARY KEY, byte_size INTEGER, updated TEXT, published TEXT,
            completed INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS generation_jobs (
            generation TEXT PRIMARY KEY, started TEXT NOT NULL, updated TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL);
    """)


def update_state(con, did, *, size=None, completed=None, total=None, published=False):
    now = utcnow().isoformat()
    con.execute("""INSERT INTO document_state(document,byte_size,updated,published,completed,total)
        VALUES(?,?,?,?,coalesce(?,0),coalesce(?,0))
        ON CONFLICT(document) DO UPDATE SET updated=excluded.updated,
            byte_size=coalesce(excluded.byte_size,byte_size),published=coalesce(excluded.published,published),
            completed=coalesce(?,completed),total=coalesce(?,total)""",
                (did, size, now, now if published else None, completed, total, completed, total))


def require_open(con, owner):
    # Also check in the write transaction, because the library may have been archived
    # after resolving the HTTP header. A deleted library cannot be silently recreated.
    row = con.execute("""SELECT coalesce(o.archived,0) FROM owners p LEFT JOIN library_options o
        ON o.owner=p.owner WHERE p.owner=?""", (owner,)).fetchone()
    if row is None or row[0]:
        raise ServiceError("NOT_FOUND", "知识库已归档、已删除或无权访问")


def touch_library(con, owner):
    con.execute("""INSERT INTO library_options(owner,updated) VALUES(?,?) ON CONFLICT(owner)
        DO UPDATE SET updated=excluded.updated""", (owner, utcnow().isoformat()))


def saved_rules(kb, owner, raw=None):
    kb.ensure(owner)
    if raw is None:
        with kb._read_view(owner) as con:
            row = con.execute("SELECT rules FROM library_options WHERE owner=?", (owner,)).fetchone()
            return kb.opened(row[0]) if row and row[0] else {"chunk_size": 1600, "segmentation": None}
    with kb.db() as con:
        if not isinstance(raw, dict) or set(raw) != {"chunk_size", "segmentation"}:
            raise ServiceError("INVALID_INPUT", "请提交分段长度和规则")
        size = raw["chunk_size"]
        value = {"chunk_size": size, "segmentation": segment_options(size, raw["segmentation"])}
        con.execute("BEGIN IMMEDIATE")
        require_open(con, owner)
        con.execute("""INSERT INTO library_options(owner,rules,updated) VALUES(?,?,?)
            ON CONFLICT(owner) DO UPDATE SET rules=excluded.rules,updated=excluded.updated""",
                    (owner, kb.seal(value), utcnow().isoformat()))
    return value


def library_action(kb, parent, library, action):
    """Only an empty, custom library can be removed. Archiving revokes access until restored."""
    kb.ensure(parent)
    if library in ("", "default") or action not in ("archive", "restore", "delete"):
        raise ServiceError("INVALID_INPUT", "仅可归档、恢复或删除自建知识库")
    with kb.db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT namespace FROM libraries WHERE parent=? AND id=?", (parent, library)).fetchone()
        if not row:
            raise ServiceError("NOT_FOUND", "知识库不存在或无权访问")
        owner = row[0]
        if (con.execute("SELECT 1 FROM documents WHERE owner=? AND status IN ('pending','processing')", (owner,)).fetchone()
                or con.execute("SELECT 1 FROM generations WHERE owner=? AND status='building'", (owner,)).fetchone()):
            raise ServiceError("INVALID_STATE", "请先完成或取消该库的入库和索引任务")
        if action == "delete":
            if con.execute("SELECT 1 FROM documents WHERE owner=?", (owner,)).fetchone():
                raise ServiceError("INVALID_STATE", "只能删除没有任何文档版本的空库。有资料时请使用归档。")
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_previews'").fetchone():
                con.execute("DELETE FROM source_previews WHERE owner=? AND library=?", (parent, library))
            for table in ("vectors", "generation_jobs"):
                con.execute(f"DELETE FROM {table} WHERE generation IN (SELECT id FROM generations WHERE owner=?)", (owner,))
            for table in ("generations", "recall_history", "library_options", "owners"):
                con.execute(f"DELETE FROM {table} WHERE owner=?", (owner,))
            con.execute("DELETE FROM libraries WHERE parent=? AND id=?", (parent, library))
            return {"id": library, "deleted": True}
        archived = action == "archive"
        con.execute("""INSERT INTO library_options(owner,archived,updated) VALUES(?,?,?)
                ON CONFLICT(owner) DO UPDATE SET archived=excluded.archived,updated=excluded.updated""",
                    (owner, int(archived), utcnow().isoformat()))
        con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
    return {"id": library, "archived": archived}


def library_cards(kb, parent, profile, *, include_archived):
    """A single read snapshot. Never load parsed text, original files or vectors for the directory."""
    kb.ensure(parent)
    with kb.db() as con:
        con.execute("BEGIN")
        rows = con.execute("""WITH scopes(id,owner,pos) AS (
            SELECT 'default',?,NULL UNION ALL SELECT id,namespace,rowid FROM libraries WHERE parent=?
        ), counts AS (
            SELECT d.owner, count(*) total, sum(d.status='review') review, sum(d.status='failed') failed,
                sum(d.status IN ('processing','pending')) waiting,
                sum(d.active=1 AND d.step='indexed') active_count, sum(d.step='disabled') disabled,
                max(coalesce(t.updated,d.uploaded)) recent,
                sum(CASE WHEN d.active=1 AND d.step='indexed' THEN
                    (SELECT count(*) FROM chunks c WHERE c.doc=d.id) ELSE 0 END) chunks
            FROM documents d LEFT JOIN document_state t ON t.document=d.id
            WHERE d.owner IN (SELECT owner FROM scopes) GROUP BY d.owner
        )
        SELECT s.id, p.profile, p.config, o.updated, o.archived, c.*, g.config active_config,g.dimension,
            EXISTS(SELECT 1 FROM generations WHERE owner=s.owner AND status='building') building,
            (SELECT error FROM generations WHERE owner=s.owner ORDER BY rowid DESC LIMIT 1) index_error
        FROM scopes s JOIN owners p ON p.owner=s.owner LEFT JOIN library_options o ON o.owner=s.owner
        LEFT JOIN counts c ON c.owner=s.owner LEFT JOIN generations g ON g.owner=s.owner AND g.status='active'
        WHERE ? OR coalesce(o.archived,0)=0 ORDER BY s.pos IS NOT NULL,s.pos DESC""",
                           (parent, parent, int(include_archived))).fetchall()
    result = []
    for row in rows:
        cfg = kb._embedding_config(row["config"])
        active = kb.opened(row["active_config"]) if row["active_config"] else None
        if row["building"]:
            state = "building"
        elif active and row["dimension"]:
            state = ("ready" if index_identity(active) == index_identity(cfg) and active["allow_external"] == cfg["allow_external"]
                     else "config_changed")
        else:
            state = "disabled" if cfg["provider"] == "none" else "unbuilt"
        result.append({**profile, **(kb.opened(row["profile"]) if row["profile"] else {}), "id": row["id"],
                       **{key: row[key] or 0 for key in ("total", "review", "waiting", "failed", "active_count", "chunks", "disabled")},
                       "archived": bool(row["archived"]), "updated": max(row["recent"] or "", row["updated"] or "") or None,
                       "index_state": state, "index_error": row["index_error"], "dimension": row["dimension"],
                       "embedding_external": cfg["provider"] != "none" and not local_endpoint(cfg),
                       "allow_external": cfg["allow_external"],
                       "embedding_model": cfg["model"], "active_model": active["model"] if active else None})
    return result
