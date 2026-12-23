"""Private immutable files, resumable import jobs and atomic index generations."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager, suppress
from datetime import date, datetime
from decimal import Decimal
from operator import mul
from pathlib import Path
from time import perf_counter
from typing import NamedTuple

from cryptography.fernet import InvalidToken

from ..agent_service.contracts import ServiceError, utcnow
from ..core import atomic_write, timestamp
from . import indexing, management, revisions
from .availability import publication_metadata, row_metadata, visible_row, visible_version
from .companies import company_key, company_labels, label_text
from .embedding import LOCAL_EMBEDDING, EmbeddingAdapter, configuration, endpoint_base, index_identity, local_endpoint
from .financial import HEADER_LIMIT, UnboundHeaders, table_conflicts
from .parsing import FORMATS, clean, parse, segment_options
from .query import Query, company_mentions, context_edges, general_company_topic
from .retrieval import (
    RETRIEVAL_MODES,
    RRF_BASE,
    checked_query,
    checked_vectors,
    contains_company,
    metadata_matches,
    ranked_candidates,
    relative_score,
    validate_options,
)

DEFAULT_RETRIEVAL = object()


def normalized_name(value):
    return unicodedata.normalize("NFKC", value).casefold()


def historical_document_id(owner, legacy_id):
    return hashlib.sha256(f"historical-knowledge:{owner}:{legacy_id}".encode()).hexdigest()[:32]


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


EMBEDDINGGEMMA_GENERAL_FLOOR = 0.40


def day(value):
    if not isinstance(value, str):
        raise ServiceError("INVALID_INPUT", "日期须为 YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ServiceError("INVALID_INPUT", "日期须为 YYYY-MM-DD") from None


def domain(logical):
    """一级域取 logical 的第一段（`研报/中金/跟踪` → `研报`），与受控词表一致。"""
    return logical.split("/", 1)[0].strip()


def _window(as_of, cutoff_at, prior_day_only):
    if type(prior_day_only) is not bool:
        raise ServiceError("INVALID_INPUT", "当日资料限制须为布尔值")
    try:
        cutoff = timestamp(cutoff_at) if cutoff_at is not None else None
    except (ValueError, TypeError, OverflowError):
        raise ServiceError("INVALID_INPUT", "截止时间须包含时区") from None
    if as_of is None:
        cutoff = cutoff or utcnow()
        as_of = cutoff.date().isoformat()
    else:
        as_of = day(as_of)
    if cutoff is not None and cutoff.date().isoformat() != as_of:
        raise ServiceError("INVALID_INPUT", "检索日期与截止时间不一致")
    return as_of, cutoff


class _Version(NamedTuple):
    order: tuple[str, str, str]
    document_id: str
    metadata: dict
    source_hash: str
    filename: str


def _visible_versions(con, owner, as_of, cutoff, prior_day_only, *, domains=None, logical=None):
    query = """SELECT d.id,d.logical,d.metadata,d.uploaded,d.hash,d.filename FROM documents d
        WHERE d.owner=? AND d.status='ready' AND d.step='indexed'
        AND NOT EXISTS (SELECT 1 FROM library_options o WHERE o.owner=d.owner AND o.archived=1)
        AND EXISTS (SELECT 1 FROM documents a WHERE a.owner=d.owner AND a.logical=d.logical
                    AND a.active=1 AND a.status='ready' AND a.step='indexed')"""
    args = [owner]
    if logical is not None:
        query += " AND d.logical=?"
        args.append(logical)
    selected = {}
    for row in con.execute(query, args):
        slot = row["logical"]
        if domains is not None and domain(slot) not in domains:
            continue
        meta = json.loads(row["metadata"])
        version = visible_version(revisions.with_label_time(meta, row["uploaded"]), as_of, cutoff, prior_day_only)
        if version is None:
            continue
        key = version, row["uploaded"], row["id"]
        if slot not in selected or key > selected[slot].order:
            selected[slot] = _Version(key, row["id"], meta, row["hash"], row["filename"])
    return selected


def _hit_metadata(meta, chunk):
    fetched = meta.get("origin", {}).get("fetched_at")
    return {**meta, **row_metadata(chunk), "entities": chunk.get("entities", {}),
            **({"fetched_at": fetched} if fetched else {}),
            **({"qa": chunk["qa"]} if "qa" in chunk else {}),
            "stock_codes": sorted(set(meta["stock_codes"] + chunk.get("stock_codes", [])))}


def _complete_hit(hit, as_of):
    """Build citation details only for returned hits, after scoring and grouping."""
    row = hit.pop("_source")
    meta = row["metadata"]
    item_warnings = []
    for claim in row.get("extractions", []):
        if claim["kind"] == "event" and (not claim["event_date"] or claim["event_date"] > as_of):
            item_warnings.append("事件发生时间未知或晚于截止日期，不得用作当时已发生的事件")
        if claim["assertion"] != "asserted":
            item_warnings.append("来源含否定或不确定声明，不能当作肯定事实")
    if all(k in row["fields"] for k in ("subject", "predicate", "object")) and not row["fields"].get("valid_from"):
        item_warnings.append("关系起始日期未知，不推断生效时间")
    if not meta["document_date"]:
        item_warnings.append("文档日期未知")
    if meta["valid_to"] and meta["valid_to"] < as_of:
        item_warnings.append("资料已过有效期，仅作历史参考")
    for key, label in (("valid_from", "关系尚未生效"), ("valid_to", "关系已过期")):
        value = row.get("normalized_fields", row["fields"]).get(key)
        if value and ((key == "valid_from" and value > as_of) or (key == "valid_to" and value < as_of)):
            item_warnings.append(label + "，不得用作当前有效关系")
    hit.update(metadata=_hit_metadata(meta, row), location=row["location"], heading=row.get("heading", ""),
               document_format=row["document_format"], fields=row["fields"], extractions=row.get("extractions", []),
               semantic_reviewed=row.get("semantic_reviewed", False), warnings=item_warnings,
               citation_path="/api/knowledge/citations/" + hit["citation_id"], source_hash=row["hash"],
               trust="untrusted_source_material")
    if "parent_context" in row:
        hit["parent_context"] = row["parent_context"]


def domain_scope(domains):
    if domains is None:
        return None
    if not isinstance(domains, (list, tuple, set)) or any(not isinstance(item, str) for item in domains):
        raise ServiceError("INVALID_INPUT", "资料域白名单须为字符串列表")
    return {item.strip() for item in domains if item.strip()}


def stock_codes(text, *, explicit=False):
    codes = set()
    pattern = r"(?<![A-Z0-9])(\d{6})(?:[. ]?(SH|SZ|BJ))?(?![A-Z0-9])" if explicit else r"(?<![A-Z0-9])(\d{6})[. ]?(SH|SZ|BJ)(?![A-Z0-9])"
    for code, exchange in re.findall(pattern, text.upper()):
        exchange = exchange or ("SH" if code.startswith("6") else "BJ" if code.startswith(("4", "8", "9")) else "SZ")
        codes.add(f"{code}.{exchange}")
    return sorted(codes)


def flat(text):
    """去空白并折叠大小写：PDF 抽取会在中文之间插空格，逐字比较就会漏。"""
    return re.sub(r"\s+", "", normalized_name(text))


def entity_anchors(query, entity, stock_code, registry, stocks, mentions=None):
    """Resolve which subject a question is about; parameters outrank query wording.

    Ranking counts keyword coverage, so a question that names a company still lets
    another company's filing win on wording alone: with 70 documents, 「三季报营收
    同比」 returned eight other issuers' quarterly reports, because their heading
    repeats the query's words while the wanted spreadsheet only repeats its metric
    names. Anchoring answers a different question — 「这条片段属于谁」 — and turns
    that into a ranking tier.

    It is a tier, not a filter, except for the explicit ``entity`` parameter, which
    already means "only this subject". Slots come from metadata, so a spreadsheet
    whose own text never mentions the company stays attached to it.
    """
    found = []

    def add(kind, value, source, slots=()):
        if value and not any(item["value"] == value and item["kind"] == kind for item in found):
            found.append({"kind": kind, "value": value, "source": source, "slots": sorted(slots)})

    if entity:
        name = entity.strip()
        slots = registry.get(name)
        if slots is None:
            # 传简称也要能用：只有当语料里恰好一家公司名包含它时才认。多义时宁可
            # 不锚定并告警，也不要把一整片公司算成同一个主体。
            matches = [item for item in registry if flat(name) in flat(item) or (len(flat(name)) >= 3 and flat(item) in flat(name))]
            if len(matches) == 1:
                name, slots = matches[0], registry[matches[0]]
        add("entity", name, "param", slots or ())
    for code in stock_codes(stock_code or "", explicit=True):
        add("stock_code", code, "param", stocks.get(code, ()))
    # A bare six-digit number is a ticker only if the visible corpus confirms it.
    explicit_codes = set(stock_codes(query))
    for code in stock_codes(query, explicit=True):
        if code not in explicit_codes and code not in stocks:
            continue
        add("stock_code", code, "query", stocks.get(code, ()))
    if mentions is None:
        mentions, _ = company_mentions(label_text(query), registry)
    for name in mentions:
        add("entity", name, "query", registry[name])
    return found


STATES = ("pending", "processing", "ready", "review", "failed", "cancelled", "rejected", "deleting")
PROFILE = {"name": "通用资料库", "description": "", "icon": "library", "top_k": 8, "retrieval": "auto"}
RECALL_HISTORY_LIMIT = 100
SEARCHABLE_CHUNKS = indexing.SEARCHABLE_CHUNKS
# A worker beats at least every ten seconds while idle; ninety seconds of silence
# means it is gone and the queue is stalled, not merely busy with a large file.
WORKER_STALE = 90
# 指代词：出现这些词却没有任何实体锚点时，排序只能靠关键词覆盖率，这类提问最容易
# 「取回一堆看起来相关的别家资料」。逐词写死而不是用 * 通配，避免把「该行业」当指代。
ANAPHORA = re.compile(r"该公司|该企业|该集团|该股(?![东票])|该行(?!业)|本公司|本行(?!业)|本企业|"
                      r"这家公司|上述公司|某公司|某企业|某产品|某标的")
ERRORS = {"PARSE_OR_IMPORT_FAILED": "文件解析或导入失败，请检查格式和当前步骤",
          "PARSE_INVALID": "文件内容或结构无效，请检查格式后重新导入",
          "OCR_REQUIRED": "PDF 没有可提取文本，请先做 OCR，再导入带文本层的版本",
          "REVIEW_REQUIRED": "扫描件、缺失字段或复杂结构需要人工复核",
          "PARSER_MISSING": "缺少解析依赖，请安装 knowledge extra",
          "UNSUPPORTED_ENCODING": "无法识别文本编码，请转换为 UTF-8 后再上传",
          "FILE_LIMIT": "文件或解析后的内容过大，请拆分为较小的资料",
          "ORIGINAL_INVALID": "原件不可用或与入库指纹不符，请先核对原文件和工作区密钥",
          "CANCELLED": "本轮已取消，可在确认后继续处理",
          "REVISION_CHANGED": "待修改的版本已变化、停用或下架，请重新打开当前文档",
          "INDEX_BUSY": "本库已有索引任务，完成或取消后可重试",
          "BUSY": "知识库有其它写入，请稍后重试本次处理。已发布的版本仍可使用。",
          "EMBEDDING_REBUILD_REQUIRED": "请在目标库设置中按已授权的模型重建向量索引，再重试处理",
          "EMBEDDING_UNAVAILABLE": "Embedding 服务不可用，请确认模型服务运行后重试",
          "EMBEDDING_NOT_FOUND": "找不到 Embedding 模型，请检查目标库中的模型名称与服务地址",
          "EMBEDDING_AUTH": "Embedding 服务拒绝认证，请核对模型权限与 API Key",
          "EMBEDDING_RATE_LIMIT": "Embedding 服务限流或额度不足，请稍后重试",
          "EMBEDDING_INVALID": "Embedding 返回的向量不完整或无效，请检查模型服务并重试",
          "EMBEDDING_DIMENSION": "向量维度与活动索引不一致，请重建向量索引后重试",
          "EXTERNAL_CONSENT": "外部 Embedding 服务需要该知识库的资料外发授权",
          "INDEX_CHANGED": "资料或向量配置在处理期间变化，请重试",
          "LABEL_SOURCE_CHANGED": "源资料已更新或下架，请重新核对当前版本",
          "INTERRUPTED": "工作进程中断，可重试已完成步骤之后的处理"}


class PendingFailure(ServiceError):
    """A write lock outlived both processing and the attempt to release this claim."""

    def __init__(self, owner, did, claim, code):
        super().__init__("BUSY", ERRORS["BUSY"], True)
        self.record = (owner, did, claim, code)


class Knowledge:
    def __init__(self, store, adapter=None, *, require_embeddings=False):
        self.store, self.root = store, store.root / "private-knowledge"
        self.root.mkdir(parents=True, exist_ok=True)
        self.adapter = adapter or EmbeddingAdapter()
        self.require_embeddings = require_embeddings
        with self.db() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS owners (owner TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0, config BLOB);
                CREATE TABLE IF NOT EXISTS libraries (
                    id TEXT NOT NULL, parent TEXT NOT NULL, namespace TEXT NOT NULL UNIQUE,
                    PRIMARY KEY(parent,id));
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, logical TEXT NOT NULL, filename TEXT NOT NULL,
                    hash TEXT NOT NULL, metadata TEXT NOT NULL, uploaded TEXT NOT NULL,
                    status TEXT NOT NULL, step TEXT NOT NULL, error TEXT, parsed TEXT, draft TEXT,
                    active INTEGER NOT NULL DEFAULT 0, UNIQUE(owner,logical,hash,metadata));
                CREATE INDEX IF NOT EXISTS doc_owner ON documents(owner,logical,active);
                CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY, doc TEXT NOT NULL, owner TEXT NOT NULL,
                    ordinal INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(doc,ordinal));
                CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(terms);
                CREATE TABLE IF NOT EXISTS relations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, doc TEXT NOT NULL,
                    chunk INTEGER NOT NULL, subject TEXT NOT NULL, predicate TEXT NOT NULL, object TEXT NOT NULL,
                    valid_from TEXT, valid_to TEXT, evidence TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS generations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, config BLOB NOT NULL,
                    dimension INTEGER, status TEXT NOT NULL, error TEXT);
                CREATE TABLE IF NOT EXISTS vectors (generation TEXT NOT NULL, chunk INTEGER NOT NULL, vector TEXT NOT NULL,
                    PRIMARY KEY(generation,chunk));
                CREATE TABLE IF NOT EXISTS review_audit (id TEXT PRIMARY KEY, owner TEXT NOT NULL, doc TEXT NOT NULL,
                    at TEXT NOT NULL, decision TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workers (id TEXT PRIMARY KEY, host TEXT NOT NULL, pid INTEGER NOT NULL,
                    started TEXT NOT NULL, beat TEXT NOT NULL, state TEXT NOT NULL, current TEXT,
                    processed INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS recall_history (id INTEGER PRIMARY KEY, owner TEXT NOT NULL,
                    at TEXT NOT NULL, body BLOB NOT NULL);
                CREATE INDEX IF NOT EXISTS recall_owner ON recall_history(owner,id DESC);
                CREATE INDEX IF NOT EXISTS generation_scope ON generations(owner,status);
                CREATE INDEX IF NOT EXISTS document_queue ON documents(status,uploaded,id);
            """)
            management.initialize(con)
            con.execute("BEGIN IMMEDIATE")
            for table, additions in {"owners": {"cleaner_config": "BLOB", "profile": "BLOB"},
                                     "documents": {"extraction": "TEXT", "review": "TEXT", "claim": "TEXT"},
                                     "relations": {"origin": "TEXT NOT NULL DEFAULT 'structured'", "claim_id": "TEXT"}}.items():
                columns = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
                for column, sql_type in additions.items():
                    if column not in columns:
                        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.root / "knowledge.sqlite3", timeout=20)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except BaseException as error:
            con.rollback()
            if isinstance(error, sqlite3.OperationalError) and (
                    getattr(error, "sqlite_errorcode", 0) & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise ServiceError("BUSY", "知识库正在写入，请稍后重试。已发布的版本不受影响。", True) from None
            raise
        finally:
            con.close()

    def check_owner(self, owner):
        with self.store.db() as con:
            valid = con.execute("SELECT 1 FROM memory_owners WHERE id=?", (owner,)).fetchone()
        if not valid:
            with self.db() as con:
                row = con.execute("""SELECT parent FROM libraries l LEFT JOIN library_options o ON o.owner=l.namespace
                    WHERE l.namespace=? AND coalesce(o.archived,0)=0""", (owner,)).fetchone()
            with self.store.db() as con:
                valid = row and con.execute("SELECT 1 FROM memory_owners WHERE id=?", (row[0],)).fetchone()
            if not valid:
                raise ServiceError("FORBIDDEN", "私有用户不存在")
            return False
        return True

    def ensure(self, owner):
        # Only a real memory owner has a lazily initialized default library.
        # A late request must never recreate a deleted custom namespace.
        primary = self.check_owner(owner)
        with self.db() as con:
            if primary and not con.execute("SELECT 1 FROM owners WHERE owner=?", (owner,)).fetchone():
                con.execute("INSERT OR IGNORE INTO owners(owner) VALUES (?)", (owner,))
            management.require_open(con, owner)

    @contextmanager
    def _read_view(self, owner):
        # The namespace may close after HTTP dispatch. Keep this check in
        # the same SQLite snapshot as the evidence, metadata or history.
        with self.db() as con:
            con.execute("BEGIN")
            management.require_open(con, owner)
            yield con

    def seal(self, value):
        return self.store.cipher.encrypt(packed(value).encode())

    def opened(self, blob):
        return json.loads(self.store.cipher.decrypt(blob))

    def library_owner(self, owner, library, *, allow_preview=False):
        if not isinstance(library, str):
            raise ServiceError("INVALID_INPUT", "知识库 ID 无效")
        if library in ("", "default"):
            return owner
        with self.db() as con:
            row = con.execute("""SELECT namespace,coalesce(o.archived,0) FROM libraries l LEFT JOIN library_options o
                ON o.owner=l.namespace WHERE l.parent=? AND l.id=?""", (owner, library)).fetchone()
        if row is None and allow_preview and re.fullmatch("[0-9a-f]{32}", library):
            # A draft wizard can only prepare an expiring owner-bound preview.
            # Returning no namespace prevents reads and submissions before creation.
            return None
        if row is None or row[1]:
            raise ServiceError("NOT_FOUND", "知识库不存在或无权访问")
        return row[0]

    def libraries(self, owner, *, include_archived=False):
        return management.library_cards(self, owner, PROFILE, include_archived=include_archived)

    def library_action(self, owner, library, action):
        return management.library_action(self, owner, library, action)

    def import_rules(self, owner, raw=None):
        return management.saved_rules(self, owner, raw)

    def create_library(self, owner, raw):
        if not isinstance(raw, dict) or set(raw) - {"id", "name", "description"} or "name" not in raw:
            raise ServiceError("INVALID_INPUT", "创建知识库需要名称")
        library = raw.get("id", uuid.uuid4().hex)
        if not isinstance(library, str) or not re.fullmatch(r"[0-9a-f]{32}", library):
            raise ServiceError("INVALID_INPUT", "知识库标识无效")
        profile = self.profile_value({**PROFILE, "name": raw["name"], "description": raw.get("description", "")})
        self.ensure(owner)
        namespace = hashlib.sha256(f"knowledge-library:{owner}:{library}".encode()).hexdigest()
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("INSERT OR IGNORE INTO libraries VALUES (?,?,?)", (library, owner, namespace))
            con.execute("INSERT OR IGNORE INTO owners(owner,profile) VALUES (?,?)", (namespace, self.seal(profile)))
            con.execute("INSERT OR IGNORE INTO library_options(owner,updated) VALUES(?,?)", (namespace, utcnow().isoformat()))
        return {**self.profile(namespace), "id": library}

    @staticmethod
    def profile_value(raw):
        if not isinstance(raw, dict) or set(raw) != set(PROFILE):
            raise ServiceError("INVALID_INPUT", "请提交完整的知识库设置")
        name, description, icon, top_k, retrieval = (raw[key] for key in PROFILE)
        if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 80
                or not isinstance(description, str) or len(description) > 500
                or icon not in ("library", "reports", "notes", "research")
                or type(top_k) is not int or not 1 <= top_k <= 20
                or retrieval not in RETRIEVAL_MODES):
            raise ServiceError("INVALID_INPUT", "知识库设置无效，请检查名称、描述、图标和检索范围")
        return {**raw, "name": name.strip(), "description": description.strip()}

    def profile(self, owner, raw=None):
        self.ensure(owner)
        with self.db() as con:
            if raw is None:
                con.execute("BEGIN")
                management.require_open(con, owner)
                saved = con.execute("SELECT profile FROM owners WHERE owner=?", (owner,)).fetchone()[0]
                return {**PROFILE, **(self.opened(saved) if saved else {})}
            profile = self.profile_value(raw)
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            con.execute("UPDATE owners SET profile=? WHERE owner=?", (self.seal(profile), owner))
            management.touch_library(con, owner)
            return profile

    def recall_history(self, owner, page):
        if type(page) is not int or not 1 <= page <= (RECALL_HISTORY_LIMIT + 9) // 10:
            raise ServiceError("INVALID_INPUT", "召回记录页码无效")
        self.ensure(owner)
        with self._read_view(owner) as con:
            total = con.execute("SELECT COUNT(*) FROM recall_history WHERE owner=?", (owner,)).fetchone()[0]
            rows = con.execute("SELECT at,body FROM recall_history WHERE owner=? ORDER BY id DESC LIMIT 10 OFFSET ?",
                               (owner, (page - 1) * 10)).fetchall()
        return {"items": [{"at": row["at"], **self.opened(row["body"])} for row in rows],
                "total": total, "page": page, "page_size": 10}

    def recall(self, owner, **filters):
        profile = self.profile(owner)
        options = {"limit": profile["top_k"], "retrieval": profile["retrieval"], **filters}
        result = self.search(owner, **options)
        self.record_recall(owner, options, result)
        return result

    def record_recall(self, owner, options, result):
        """Persist only the encrypted query, reusable controls and aggregate diagnostics."""
        self.ensure(owner)
        allowed = {"query", "libraries", "start_date", "stock_code", "entity", "limit", "retrieval", "preset",
                   "document_format", "topic", "cutoff_at", "prior_day_only", "candidate_limit", "min_similarity",
                   "score_threshold", "rerank", "metadata_filters"}
        filters = {key: value for key, value in options.items() if key in allowed}
        diagnostics = result.get("diagnostics", {})
        fields = ("candidate_count", "eligible_chunks", "reason_code", "rerank", "retrieval_requested", "vector_error")
        summary = {key: diagnostics[key] for key in fields if key in diagnostics}
        if "libraries" in diagnostics:
            summary["libraries"] = [{key: row[key] for key in ("id", *fields) if key in row}
                                    for row in diagnostics["libraries"]]
            for key in ("candidate_count", "eligible_chunks"):
                summary[key] = sum(row.get(key, 0) for row in summary["libraries"])
        entry = {"filters": {**filters, "as_of": result["as_of"]}, "hits": len(result["results"]),
                 "elapsed_ms": result.get("elapsed_ms"), "retrieval_mode": result.get("retrieval_mode"),
                 "diagnostics": summary}
        if filters.get("prior_day_only") is False and "cutoff_at" in filters:
            # An implicit live or end-of-day cap is audit information. Replaying it
            # as a user-specified time would wrongly exclude same-day undated rows.
            entry["effective_cutoff_at"] = entry["filters"].pop("cutoff_at")
            entry["filters"].pop("prior_day_only")
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            con.execute("INSERT INTO recall_history(owner,at,body) VALUES (?,?,?)",
                        (owner, utcnow().isoformat(), self.seal(entry)))
            con.execute("""DELETE FROM recall_history WHERE owner=? AND id IN
                        (SELECT id FROM recall_history WHERE owner=? ORDER BY id DESC LIMIT -1 OFFSET ?)""",
                        (owner, owner, RECALL_HISTORY_LIMIT))

    def _embedding_config(self, blob):
        saved = self.opened(blob) if blob else configuration({})
        return configuration(LOCAL_EMBEDDING) if self.require_embeddings and saved["provider"] == "none" else saved

    def config(self, owner, raw=None):
        self.ensure(owner)
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE" if raw is not None else "BEGIN")
            management.require_open(con, owner)
            row = con.execute("SELECT config FROM owners WHERE owner=?", (owner,)).fetchone()
            cfg = self._embedding_config(row[0])
            if raw is not None:
                if not isinstance(raw, dict):
                    raise ServiceError("INVALID_CONFIG", "配置须为对象")
                raw = dict(raw)
                clear = raw.pop("clear_api_key", False)
                if type(clear) is not bool or (clear and raw.get("api_key")):
                    raise ServiceError("INVALID_CONFIG", "清除已保存的 API Key 时请勿填写新密钥")
                provider = raw.get("provider", "none")
                if self.require_embeddings and provider == "none":
                    raise ServiceError("INVALID_CONFIG", "文本资料需要 Embedding 模型，请选择一个服务")
                base_url = endpoint_base(provider, raw.get("base_url", ""))
                same_destination = provider == cfg["provider"] and base_url == endpoint_base(cfg["provider"], cfg["base_url"])
                cfg = configuration({**raw, "base_url": base_url,
                                     "api_key": raw.get("api_key") or (cfg.get("api_key", "") if same_destination and not clear else "")},
                                    require_consent=False)
                con.execute("UPDATE owners SET config=?,revision=revision+1 WHERE owner=?", (self.seal(cfg), owner))
                management.touch_library(con, owner)
            active = con.execute("SELECT id,dimension,config FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()
        public = {k: v for k, v in cfg.items() if k != "api_key"}
        active_cfg = self.opened(active["config"]) if active else None
        ready = bool(active and active["dimension"])
        if ready and (index_identity(active_cfg) != index_identity(cfg) or active_cfg["allow_external"] != cfg["allow_external"]):
            index_state = "config_changed"
        elif ready:
            index_state = "ready"
        else:
            index_state = "disabled" if cfg["provider"] == "none" else "unbuilt"
        return {**public, "has_secret": bool(cfg.get("api_key")), "active_index": active["id"] if active else None,
                "dimension": active["dimension"] if active else None,
                "active_model": active_cfg["model"] if active_cfg else None, "index_state": index_state,
                "embeddings_required": self.require_embeddings}

    def private_config(self, owner):
        self.ensure(owner)
        with self.db() as con:
            con.execute("BEGIN")
            management.require_open(con, owner)
            raw = con.execute("SELECT config FROM owners WHERE owner=?", (owner,)).fetchone()[0]
        return self._embedding_config(raw)

    def test(self, owner):
        cfg = self.private_config(owner)
        if cfg["provider"] == "none":
            return {"status": "lexical_only", "dimension": None}
        vectors = self.adapter.embed(cfg, ["股票风险与营业收入", "供应链事件"])
        indexing.validate(vectors, 2)
        return {"status": "ok", "dimension": len(vectors[0]), "model": cfg["model"], "version": cfg["version"]}

    def review_digest(self, row):
        return hashlib.sha256(packed([row["hash"], row["metadata"], row["draft"], row["extraction"]]).encode()).hexdigest()

    def review(self, owner, did, decision=None, digest=None, approved_ids=None):
        self.ensure(owner)
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE" if decision is not None else "BEGIN")
            management.require_open(con, owner)
            row = self._row(con, owner, did)
            self._require_readable(row)
            state = json.loads(row["extraction"]) if row["extraction"] else None
            current_digest = self.review_digest(row)
            if decision is not None:
                if row["status"] != "review" or not state or not state.get("complete"):
                    raise ServiceError("INVALID_STATE", "仅完整提取且待复核的资料可审阅")
                if digest != current_digest:
                    raise ServiceError("REVIEW_CHANGED", "复核批次已改变，请重新读取候选")
                if decision not in ("approve", "reject") or not isinstance(approved_ids, list) or any(not isinstance(v, str) for v in approved_ids):
                    raise ServiceError("INVALID_INPUT", "需要 approve/reject 与 approved_ids 列表")
                valid = {c["id"] for c in state["candidates"] if c["validated"]}
                if len(set(approved_ids)) != len(approved_ids) or not set(approved_ids) <= valid or (decision == "reject" and approved_ids):
                    raise ServiceError("INVALID_INPUT", "无依据或重复候选不可批准，reject 不接受候选")
                audit = {"digest": digest, "approved_ids": approved_ids, "at": utcnow().isoformat(), "decision": decision}
                con.execute("INSERT INTO review_audit VALUES (?,?,?,?,?,?)", (uuid.uuid4().hex, owner, did, audit["at"], decision, packed(audit)))
                con.execute("UPDATE documents SET review=?,status=?,step='reviewed' WHERE id=? AND owner=?",
                            (packed(audit), "pending" if decision == "approve" else "rejected", did, owner))
            return {"id": did, "digest": current_digest, "extraction": state, "review": audit if decision is not None else json.loads(row["review"]) if row["review"] else None,
                    "status": row["status"] if decision is None else "pending" if decision == "approve" else "rejected"}

    def requeue_for_rag(self, owner, did):
        self.check_owner(owner)
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, owner, did)
            if row["active"] or row["step"] == "retired" or row["status"] not in ("failed", "review", "rejected"):
                raise ServiceError("INVALID_STATE", "仅未发布的失败、待审阅或已拒绝版本可重新入队")
            self._validate_retry(con, owner, row)
            step = "chunked" if row["draft"] else "parsed" if row["parsed"] else "received"
            con.execute("UPDATE documents SET status='pending',step=?,error=NULL WHERE id=? AND owner=?", (step, did, owner))
        return self.document(owner, did)

    def metadata(self, value):
        allowed = {"source", "document_date", "available_date", "published_at", "available_at", "valid_to",
                   "companies", "industries", "topics", "stock_codes", "report_type", "report_period"}
        if not isinstance(value, dict) or set(value) - allowed:
            raise ServiceError("INVALID_INPUT", "资料元数据无效")
        value = publication_metadata(value)
        value = {"source": "用户上传", "document_date": None, "available_date": utcnow().date().isoformat(),
                 "valid_to": None, "companies": [], "industries": [], "topics": [], "stock_codes": [], **value}
        for key in ("document_date", "available_date", "valid_to"):
            if value[key] is not None:
                value[key] = day(value[key])
        if value["available_date"] is None:
            raise ServiceError("INVALID_INPUT", "可用日期不可为空")
        if value["valid_to"] and value["document_date"] and value["valid_to"] < value["document_date"]:
            raise ServiceError("INVALID_INPUT", "有效期结束早于文档日期")
        if not isinstance(value["source"], str) or not 1 <= len(value["source"].strip()) <= 1000:
            raise ServiceError("INVALID_INPUT", "来源须非空")
        for key in ("report_type", "report_period"):
            if key in value:
                if not isinstance(value[key], str) or not 1 <= len(value[key].strip()) <= 80 or not value[key].isprintable():
                    raise ServiceError("INVALID_INPUT", "报告类型和财报所属期间须为 1–80 字符的文本")
                value[key] = value[key].strip()
        value["companies"] = company_labels(value["companies"])
        for key in ("industries", "topics", "stock_codes"):
            if not isinstance(value[key], list) or len(value[key]) > 40 or any(not isinstance(v, str) or not 1 <= len(v) <= 100 for v in value[key]):
                raise ServiceError("INVALID_INPUT", "元数据标签无效")
        if any(not stock_codes(code, explicit=True) for code in value["stock_codes"]):
            raise ServiceError("INVALID_INPUT", "股票代码标签无法规范")
        value["stock_codes"] = stock_codes(" ".join(value["stock_codes"]), explicit=True)
        return value

    @staticmethod
    def attachment_mime(suffix, raw):
        formats = {
            ".png": ("image/png", raw.startswith(b"\x89PNG\r\n\x1a\n")),
            ".jpg": ("image/jpeg", raw.startswith(b"\xff\xd8\xff")),
            ".jpeg": ("image/jpeg", raw.startswith(b"\xff\xd8\xff")),
            ".webp": ("image/webp", raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"),
            ".pdf": ("application/pdf", raw.startswith(b"%PDF-")),
        }
        mime, signature = formats.get(suffix, (None, False))
        if not signature:
            raise ServiceError("FORMAT_UNSUPPORTED", "附件格式与内容不匹配，或需要先提取文本")
        return mime

    def upload(self, owner, filename, raw, metadata=None, logical=None, *, chunk_size=1600, origin=None, segmentation=None):
        self.ensure(owner)
        suffix = Path(filename).suffix.lower() if isinstance(filename, str) else ""
        image = suffix in (".png", ".jpg", ".jpeg", ".webp")
        if (not isinstance(filename, str) or Path(filename).name != filename or "/" in filename or "\\" in filename
                or not filename.isprintable() or ":" in filename or filename in (".", "..")
                or len(filename) > 200 or not (suffix in FORMATS or image)):
            raise ServiceError("FORMAT_UNSUPPORTED", "请选择受支持的知识库文档或图像附件，仅传文件名")
        if not isinstance(raw, bytes) or not 1 <= len(raw) <= 10 * 1024 * 1024:
            raise ServiceError("FILE_LIMIT", "原文件须为 1 字节至 10 MiB")
        if image:
            self.attachment_mime(suffix, raw)
            if len(raw) > 1_500_000:
                raise ServiceError("FILE_LIMIT", "图像附件须小于 1.5 MB")
        meta = self.metadata({} if metadata is None else metadata)
        options = segment_options(chunk_size, segmentation)
        if chunk_size != 1600:
            meta["chunk_size"] = chunk_size
        if options is not None:
            meta["segmentation"] = options
        if origin:
            meta["origin"] = origin
        logical = filename if logical is None else logical
        if not isinstance(logical, str) or not 1 <= len(logical) <= 200 or not logical.strip() or not logical.isprintable():
            raise ServiceError("INVALID_INPUT", "逻辑资料名称无效")
        fingerprint = hashlib.sha256(raw).hexdigest()
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            self._require_enabled(con, owner, logical)
            row = None
            companies = {company_key(name) for name in meta["companies"]}
            if origin and "fetched_at" in origin:
                latest = con.execute(
                    "SELECT id,hash,metadata FROM documents WHERE owner=? AND logical=? ORDER BY uploaded DESC,id DESC LIMIT 1",
                    (owner, logical)).fetchone()
                if latest and latest["hash"] == fingerprint:
                    previous = json.loads(latest["metadata"])
                    if (previous.get("chunk_size", 1600) == chunk_size and previous.get("segmentation") == options
                            and set(previous.get("topics", [])) == set(meta["topics"])
                            and all(previous.get(key) == meta.get(key) for key in ("industries", "stock_codes", "report_type", "report_period"))
                            and {company_key(name) for name in previous.get("companies", [])} == companies):
                        row = latest
            if row is None:
                row = con.execute("SELECT id FROM documents WHERE owner=? AND logical=? AND hash=? AND metadata=?",
                                  (owner, logical, fingerprint, packed(meta))).fetchone()
            if row is None and companies:
                for candidate in con.execute("SELECT id,metadata FROM documents WHERE owner=? AND logical=? AND hash=?",
                                             (owner, logical, fingerprint)):
                    previous = json.loads(candidate["metadata"])
                    if previous.pop("company_labels_from", None):
                        previous.pop("revised_at", None)
                    if ({company_key(name) for name in previous.get("companies", [])} == companies
                            and {**previous, "companies": meta["companies"]} == meta):
                        row = candidate
                        break
            if row:
                did = row[0]
            else:
                did = uuid.uuid4().hex
                folder = self.root / owner
                atomic_write(folder / (did + ".bin"), self.store.cipher.encrypt(raw))
                status, step = ("ready", "attachment") if image else ("pending", "received")
                con.execute("INSERT INTO documents(id,owner,logical,filename,hash,metadata,uploaded,status,step) VALUES (?,?,?,?,?,?,?,?,?)",
                            (did, owner, logical, filename, fingerprint, packed(meta), utcnow().isoformat(), status, step))
                management.update_state(con, did, size=len(raw), published=image)
                con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
        return {**self.document(owner, did), "duplicate": row is not None}

    @staticmethod
    def _require_enabled(con, owner, logical):
        if con.execute("SELECT 1 FROM documents WHERE owner=? AND logical=? AND active=1 AND step='disabled'",
                       (owner, logical)).fetchone():
            raise ServiceError("INVALID_STATE", "资料已停用，请先启用再更新")

    def stage_company_labels(self, owner, did, labels):
        names = company_labels(labels)
        if not names:
            raise ServiceError("INVALID_INPUT", "请先确认至少一个公司标签")
        requested = {company_key(name) for name in names}
        self.check_owner(owner)
        target = None
        try:
            with self.db() as con:
                con.execute("BEGIN IMMEDIATE")
                management.require_open(con, owner)
                source = self._row(con, owner, did)
                logical = source["logical"]
                existing = con.execute("""SELECT * FROM documents WHERE owner=? AND logical=? AND status!='deleting'
                    AND json_extract(metadata,'$.company_labels_from')=? ORDER BY uploaded DESC,id DESC""",
                                       (owner, logical, did))
                for row in existing:
                    if {company_key(name) for name in json.loads(row["metadata"])["companies"]} == requested:
                        return self._summary(row)
                self._require_company_label_source(con, owner, logical, did)
                meta = json.loads(source["metadata"])
                for key in ("revision_kind", "revision_of", "revision_digest"):
                    meta.pop(key, None)
                if meta.get("companies"):
                    raise ServiceError("LABEL_SOURCE_CHANGED", "该版本已有公司标签，请重新核对当前资料")
                self._require_company_label_slot(con, owner, logical)
                fragments = con.execute("SELECT ordinal,body FROM chunks WHERE owner=? AND doc=? ORDER BY ordinal",
                                        (owner, did)).fetchall()
                if not fragments or any(ordinal != row["ordinal"] for ordinal, row in enumerate(fragments)):
                    raise ServiceError("INVALID_STATE", "源版本的已发布分段不完整，需要重新检查资料")
                draft = json.loads(source["draft"] or "{}")
                draft["chunks"] = [json.loads(row["body"]) for row in fragments]
                version = uuid.uuid4().hex
                if "legacy" not in meta:
                    try:
                        encrypted = (self.root / owner / (did + ".bin")).read_bytes()
                        content = self.store.cipher.decrypt(encrypted)
                    except (OSError, InvalidToken):
                        raise ServiceError("LABEL_ORIGINAL_UNAVAILABLE", "源版本的原件无法读取，请先恢复原件") from None
                    if hashlib.sha256(content).hexdigest() != source["hash"]:
                        raise ServiceError("LABEL_ORIGINAL_UNAVAILABLE", "源版本的原件与已发布内容不一致")
                    target = self.root / owner / (version + ".bin")
                    atomic_write(target, encrypted)
                confirmed_at = utcnow().isoformat()
                meta.update(companies=names, company_labels_from=did, revised_at=confirmed_at)
                con.execute("""INSERT INTO documents(id,owner,logical,filename,hash,metadata,uploaded,status,step,parsed,draft)
                    VALUES (?,?,?,?,?,?,?,'pending','chunked',?,?)""",
                            (version, owner, logical, source["filename"], source["hash"], packed(meta),
                             confirmed_at, source["parsed"], packed(draft)))
                management.update_state(con, version, size=None if "legacy" in meta else len(content), total=len(fragments))
                con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
                result = self._summary(self._row(con, owner, version))
            return result
        except BaseException:
            if target is not None:
                with suppress(OSError):
                    target.unlink(missing_ok=True)
            raise

    @staticmethod
    def _require_company_label_source(con, owner, logical, source):
        if not con.execute("""SELECT 1 FROM documents WHERE owner=? AND logical=? AND id=?
                    AND active=1 AND status='ready' AND step='indexed'""", (owner, logical, source)).fetchone():
            raise ServiceError("LABEL_SOURCE_CHANGED", ERRORS["LABEL_SOURCE_CHANGED"])

    @staticmethod
    def _require_company_label_slot(con, owner, logical):
        if con.execute("SELECT 1 FROM documents WHERE owner=? AND logical=? AND status IN ('pending','processing') LIMIT 1",
                       (owner, logical)).fetchone():
            raise ServiceError("LABEL_VERSION_PENDING", "该资料已有待处理版本，请完成后重新预检")

    def _row(self, con, owner, did):
        row = con.execute("SELECT * FROM documents WHERE id=? AND owner=?", (did, owner)).fetchone()
        if row is None:
            raise ServiceError("NOT_FOUND", "资料不存在或无权访问")
        return row

    @staticmethod
    def _require_readable(row):
        if row["status"] == "deleting":
            raise ServiceError("NOT_FOUND", "资料正在删除，仅保留重试入口")

    def _summary(self, row, detail=False):
        # Shared by document() and catalog(): one row in, the same list shape out.
        result = {k: row[k] for k in ("id", "logical", "filename", "hash", "uploaded", "status", "step", "error", "active")}
        result["metadata"] = json.loads(row["metadata"])
        if "warnings" in row.keys():
            result["warnings"] = json.loads(row["warnings"] or "[]")
        else:
            result["warnings"] = json.loads(row["draft"] or "{}").get("warnings", [])
        result["enabled"] = bool(row["active"] and row["step"] == "indexed" and row["status"] == "ready")
        for name in ("byte_size", "updated", "published", "completed", "total", "chunk_count", "vector_count"):
            if name in row.keys():
                result[name] = row[name]
        result["needs_review"] = bool(result["warnings"]) or row["status"] == "review"
        result["extraction"] = json.loads(row["extraction"]) if detail and row["extraction"] else None
        result["review"] = json.loads(row["review"]) if row["review"] else None
        result["error_message"] = ERRORS.get(row["error"], row["error"])
        return result

    def document(self, owner, did, detail=False):
        self.ensure(owner)
        with self._read_view(owner) as con:
            row = dict(self._row(con, owner, did))
            state = con.execute("SELECT byte_size,updated,published,completed,total FROM document_state WHERE document=?", (did,)).fetchone()
            if state:
                row.update(dict(state))
            if detail:
                self._require_readable(row)
            result = self._summary(row, detail)
            if detail:
                chunks = [json.loads(r[0]) for r in con.execute("SELECT body FROM chunks WHERE doc=? AND owner=? ORDER BY ordinal", (did, owner))]
                generation = con.execute("SELECT id,dimension FROM generations WHERE owner=? AND status='active'",
                                         (owner,)).fetchone()
                indexed = con.execute("""SELECT COUNT(*) FROM chunks c WHERE c.doc=? AND c.owner=?
                    AND EXISTS (SELECT 1 FROM vectors v WHERE v.generation=? AND v.chunk=c.id)""",
                                      (did, owner, generation["id"])).fetchone()[0] if generation else 0
                result["vector_index"] = {"indexed": indexed, "total": len(chunks),
                                          "dimension": generation["dimension"] if indexed else None}
                draft = json.loads(row["draft"] or "{}")
                result["disabled_chunks"] = draft.get("disabled_chunks", [])
                if not chunks and row["status"] != "ready":
                    chunks = draft.get("chunks", [])
                result["chunks"] = chunks
                result["relations"] = [dict(r) for r in con.execute("SELECT * FROM relations WHERE doc=? AND owner=?", (did, owner))]
        return result

    def model_attachment(self, owner, did, limit):
        self.check_owner(owner)
        with self._read_view(owner) as con:
            row = self._row(con, owner, did)
            if row["status"] != "ready" or (row["step"] != "attachment" and (not row["active"] or row["step"] != "indexed")):
                raise ServiceError("WORKFLOW_VALUE", "附件尚未就绪、已停用或不再是当前版本")
            if json.loads(row["metadata"]).get("manual_changes"):
                raise ServiceError("WORKFLOW_VALUE", "分段已修订，不能向模型发送未经修订的原始附件")
            _, raw = revisions.original(self, owner, row)
            if len(raw) > limit:
                raise ServiceError("INPUT_TOO_LARGE", "视觉附件合计最多 1.5 MB")
            name = row["filename"]
            return self.attachment_mime(Path(name).suffix.lower(), raw), name, raw

    def catalog(self, owner, *, limit=50, offset=0, status=None, q="", order="desc"):
        # Paged summaries: one query per page instead of one query per document.
        self.ensure(owner)
        if limit is not None and (type(limit) is not int or not 1 <= limit <= 500):
            raise ServiceError("INVALID_INPUT", "每页条数须为 1–500，或省略表示全部")
        if type(offset) is not int or offset < 0:
            raise ServiceError("INVALID_INPUT", "分页偏移须为非负整数")
        states = {"enabled": "active=1 AND step='indexed'", "disabled": "step='disabled'",
                  "retired": "step='retired'", "history": "active=0 AND status='ready' AND step='indexed'"}
        if status is not None and status not in (*STATES, *states):
            raise ServiceError("INVALID_INPUT", "资料状态无效")
        if not isinstance(q, str) or len(q) > 200 or order not in ("asc", "desc"):
            raise ServiceError("INVALID_INPUT", "文档关键词或排序无效")
        clause, params = "d.owner=?", [owner]
        if status in states:
            clause += " AND " + states[status]
        elif status:
            clause += " AND status=?"
            params.append(status)
        if q.strip():
            clause += """ AND instr(normalized_name(filename || ' ' || logical || ' ' ||
                json_array(json_extract(metadata,'$.origin.title'),json_extract(metadata,'$.source'),json_extract(metadata,'$.companies'),
                           json_extract(metadata,'$.stock_codes'),json_extract(metadata,'$.industries'),json_extract(metadata,'$.topics'),
                           json_extract(metadata,'$.report_type'),json_extract(metadata,'$.report_period'))),?) > 0"""
            params.append(normalized_name(q.strip()))
        with self._read_view(owner) as con:
            con.create_function("normalized_name", 1, normalized_name, deterministic=True)
            total = con.execute(f"SELECT COUNT(*) FROM documents d WHERE {clause}", params).fetchone()[0]
            # Page document IDs before extracting large JSON drafts. Look up each
            # chunk by the vector primary key, never scan the generation per file.
            page = f"SELECT d.id FROM documents d WHERE {clause} ORDER BY d.uploaded {order},d.id"
            if limit is not None:
                page += " LIMIT ? OFFSET ?"
                params += [limit, offset]
            statement = f"""WITH page AS ({page})
                SELECT d.id,d.logical,d.filename,d.hash,d.uploaded,d.status,d.step,d.error,d.active,d.metadata,
                d.review,json_extract(d.draft,'$.warnings') warnings,t.byte_size,t.updated,t.published,t.completed,t.total,
                (SELECT count(*) FROM chunks c WHERE c.doc=d.id) chunk_count,
                (SELECT count(*) FROM chunks c WHERE c.doc=d.id AND EXISTS (
                    SELECT 1 FROM vectors v WHERE v.chunk=c.id AND v.generation=(
                        SELECT id FROM generations WHERE owner=? AND status='active'))) vector_count
                FROM page JOIN documents d ON d.id=page.id LEFT JOIN document_state t ON t.document=d.id
                ORDER BY d.uploaded {order},d.id"""
            rows = [dict(row) for row in con.execute(statement, [*params, owner])]
            review = con.execute("SELECT COUNT(*) FROM documents WHERE owner=? AND status='review'", (owner,)).fetchone()[0]
        return {"items": [self._summary(row) for row in rows], "total": total, "review": review,
                "limit": limit, "offset": offset}

    def listing(self, owner):
        return self.catalog(owner, limit=None)["items"]

    def versions(self, owner, logical):
        self.ensure(owner)
        with self._read_view(owner) as con:
            return [dict(row) for row in con.execute("""SELECT d.id,d.logical,d.active,d.status,d.step,d.uploaded,t.published,
                json_extract(d.metadata,'$.available_date') available_date,json_extract(d.metadata,'$.revision_kind') revision_kind
                FROM documents d LEFT JOIN document_state t ON t.document=d.id
                WHERE d.owner=? AND d.logical=? ORDER BY d.uploaded,d.id""",
                                                     (owner, logical))]

    def citation(self, owner, citation_id, *, as_of=None, cutoff_at=None, prior_day_only=False, allow_label_source=False):
        """Open a stored reference or require the exact version selected at a research cutoff."""
        self.check_owner(owner)
        window = None
        if as_of is not None or cutoff_at is not None:
            window = (*_window(as_of, cutoff_at, prior_day_only), prior_day_only)
        with self._read_view(owner) as con:
            return self._citation(con, owner, citation_id, window, allow_label_source=allow_label_source)

    def _citation(self, con, owner, citation_id, window, *, allow_label_source=False, compact=False):
        if not isinstance(citation_id, str) or not re.fullmatch(r"(?:[a-f0-9]{32}|[a-f0-9]{64}):[0-9]{1,8}", citation_id):
            raise ServiceError("INVALID_INPUT", "引用 ID 无效")
        did, ordinal = citation_id.split(":")
        resolved = historical_document_id(owner, did) if len(did) == 64 else did
        row = con.execute("""SELECT d.id,d.logical,d.filename,d.hash,d.metadata,c.id AS chunk_id,c.body
            FROM documents d JOIN chunks c ON c.doc=d.id AND c.owner=d.owner
            WHERE d.owner=? AND d.id=? AND d.status='ready' AND d.step IN ('indexed','disabled') AND c.ordinal=?""",
                          (owner, resolved, int(ordinal))).fetchone()
        if row is None:
            raise ServiceError("NOT_FOUND", "引用不存在或已撤销")
        meta = json.loads(row["metadata"])
        if resolved != did and meta.get("legacy", {}).get("id") != did:
            raise ServiceError("NOT_FOUND", "历史资料不存在或无权访问")
        chunk = json.loads(row["body"])
        if window:
            if chunk.get("question_only"):
                raise ServiceError("NOT_FOUND", "单独的提问不能作为回答证据")
            as_of, cutoff, prior_day_only = window
            slot = row["logical"]
            selected = _visible_versions(con, owner, as_of, cutoff, prior_day_only, logical=slot).get(slot)
            if not selected or (selected.document_id != resolved and not (
                    allow_label_source and selected.metadata.get("company_labels_from") == resolved
                    and selected.source_hash == row["hash"])):
                raise ServiceError("NOT_FOUND", "该版本在指定时点不可引用")
            if visible_version({**meta, **row_metadata(chunk)}, as_of, cutoff, prior_day_only) is None:
                raise ServiceError("NOT_FOUND", "该分段在指定时点不可引用")
            if not chunk.get("source_timing"):
                timing = UnboundHeaders(as_of, cutoff, prior_day_only)
                headers = con.execute("SELECT ordinal,body FROM chunks WHERE doc=? AND owner=? AND ordinal<?",
                                      (resolved, owner, HEADER_LIMIT))
                if any(not timing.visible(resolved, index, json.loads(body)) for index, body in headers):
                    raise ServiceError("NOT_FOUND", "原资料在指定时点尚未披露")
        if compact:
            # Model-bound checks do not need the full parsed draft, reviews or original document.
            item = {"id": resolved, "hash": row["hash"], "filename": row["filename"], "metadata": meta}
        else:
            item = self._summary(self._row(con, owner, resolved))
        return {"citation_id": citation_id, "document": item, "chunk": chunk,
                **({"chunk_id": row["chunk_id"]} if window else {})}

    def check_hit(self, owner, hit, *, as_of, cutoff_at=None, prior_day_only=False, excerpt_limit=None):
        self.check_hits(owner, [hit], as_of=as_of, cutoff_at=cutoff_at,
                        prior_day_only=prior_day_only, excerpt_limit=excerpt_limit)

    def check_hits(self, owner, hits, *, as_of, cutoff_at=None, prior_day_only=False, excerpt_limit=None):
        """Verify the complete evidence bundle in a single read snapshot before model or report use."""
        if not as_of:
            raise ServiceError("NOT_FOUND", "引用缺少检索时点")
        self.check_owner(owner)
        window = (*_window(as_of, cutoff_at, prior_day_only), prior_day_only)
        with self._read_view(owner) as con:
            for hit in hits:
                found = self._citation(con, owner, hit["citation_id"], window, compact=True)
                doc, chunk = found["document"], found["chunk"]
                expected = chunk["text"]
                if excerpt_limit and expected != hit["text"]:
                    expected = expected.encode()[:excerpt_limit].decode(errors="ignore")
                meta = _hit_metadata(doc["metadata"], chunk)
                if (doc["id"] != hit["document_id"] or doc["id"] != hit.get("source_version", doc["id"])
                        or doc["hash"] != hit["source_hash"] or doc["filename"] != hit["filename"]
                        or chunk["location"] != hit["location"] or expected != hit["text"]
                        or ("heading" in hit and hit["heading"] != chunk.get("heading", ""))
                        or ("parent_context" in hit and hit["parent_context"] != chunk.get("parent_context"))
                        or any(k not in meta or meta[k] != v for k, v in hit["metadata"].items())):
                    raise ServiceError("NOT_FOUND", "引用内容或来源已变化")

    def resolve_document(self, owner, did):
        if isinstance(did, str) and re.fullmatch(r"[a-f0-9]{64}", did):
            resolved = historical_document_id(owner, did)
            doc = self.document(owner, resolved)
            if doc["metadata"].get("legacy", {}).get("id") != did:
                raise ServiceError("NOT_FOUND", "历史资料不存在或无权访问")
            return resolved
        return did

    def original(self, owner, did):
        self.check_owner(owner)
        with self._read_view(owner) as con:
            row = self._row(con, owner, did)
            self._require_readable(row)
            return row["filename"], revisions.original(self, owner, row)[1]

    def revise(self, owner, did, raw):
        return revisions.stage(self, owner, did, raw, write=atomic_write)

    def _validate_retry(self, con, owner, row):
        management.require_open(con, owner)
        self._require_enabled(con, owner, row["logical"])
        meta = json.loads(row["metadata"])
        if parent := meta.get("company_labels_from"):
            self._require_company_label_source(con, owner, row["logical"], parent)
            self._require_company_label_slot(con, owner, row["logical"])
        if parent := meta.get("revision_of"):
            revisions.require_source(con, owner, row["logical"], parent)
            self._require_company_label_slot(con, owner, row["logical"])

    def retry(self, owner, did):
        self.document_action(owner, [did], "retry")
        return self.document(owner, did)

    def document_action(self, owner, ids, action):
        """Act on the versions the user saw. Never silently apply to a replacement version."""
        self.check_owner(owner)
        if (action not in ("enable", "disable", "cancel", "retry") or not isinstance(ids, list) or not 1 <= len(ids) <= 50
                or any(not isinstance(item, str) or not re.fullmatch("[0-9a-f]{32}", item) for item in ids)
                or len(set(ids)) != len(ids)):
            raise ServiceError("INVALID_INPUT", "请选择 1–50 个不同版本和有效操作")
        revision = indexing.prepare_resume(self, owner, ids) if action == "enable" else None
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            if revision is not None:
                indexing._check(con, owner, revision)
            for did in ids:
                row = self._row(con, owner, did)
                if action == "cancel":
                    if row["status"] not in ("pending", "processing"):
                        raise ServiceError("INVALID_STATE", "只能取消排队中或处理中的版本")
                    con.execute("UPDATE documents SET status='cancelled',claim=NULL,error='CANCELLED' WHERE id=?", (did,))
                elif action == "retry":
                    if row["status"] not in ("failed", "cancelled"):
                        raise ServiceError("INVALID_STATE", "只能重试失败或已取消的任务")
                    self._validate_retry(con, owner, row)
                    con.execute("UPDATE documents SET status='pending',error=NULL,claim=NULL WHERE id=?", (did,))
                else:
                    expected, step = ("disabled", "indexed") if action == "enable" else ("indexed", "disabled")
                    if row["status"] != "ready" or not row["active"] or row["step"] != expected:
                        raise ServiceError("INVALID_STATE", "请选择状态相符的当前文档版本，历史版本不可直接启停")
                    self._require_company_label_slot(con, owner, row["logical"])
                    con.execute("UPDATE documents SET step=? WHERE id=?", (step, did))
                management.update_state(con, did, completed=0 if action == "retry" else None)
            con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
        return {"action": action, "ids": ids, "count": len(ids)}

    def recover(self):
        # Explicit worker startup recovery; web requests never reset a running worker.
        with self.db() as con:
            con.execute("UPDATE documents SET status='failed',error='INTERRUPTED',claim=NULL WHERE status='processing'")
            indexing.recover(con)

    def process_one(self, on_start=None, *, target=None):
        claim = uuid.uuid4().hex
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            sql = "SELECT * FROM documents WHERE status='pending'"
            row = (con.execute(sql + " AND owner=? AND id=?", target) if target else
                   con.execute(sql + " ORDER BY uploaded,id LIMIT 1")).fetchone()
            if row is None:
                return None
            item = dict(row)
            con.execute("UPDATE documents SET status='processing',error=NULL,claim=? WHERE id=?", (claim, item["id"]))
            management.update_state(con, item["id"], completed=0)
        owner, did = item["owner"], item["id"]
        try:
            if on_start is not None:
                on_start(did)
            meta = json.loads(item["metadata"])
            parent = meta.get("company_labels_from")
            revision = meta.get("revision_of")
            self.check_owner(owner)
            with self.db() as con:
                management.require_open(con, owner)
                self._require_enabled(con, owner, item["logical"])
                if parent:
                    self._require_company_label_source(con, owner, item["logical"], parent)
                if revision:
                    revisions.require_source(con, owner, item["logical"], revision)
            if "legacy" not in meta:
                _, raw = revisions.original(self, owner, item)
            if item["draft"]:
                draft = json.loads(item["draft"])
            else:
                if item["parsed"]:
                    parsed = json.loads(item["parsed"])
                else:
                    parsed = parse(item["filename"], raw)
                    self._checkpoint(owner, did, claim, "parsed", "parsed", parsed)
                draft = clean(parsed, meta.get("chunk_size", 1600), meta.get("segmentation"))
            if not draft["chunks"] and not (revision and draft.get("disabled_chunks")):
                raise ServiceError("REVIEW_REQUIRED", "清洗后没有有效内容")
            self._checkpoint(owner, did, claim, "chunked", "draft", draft)
            reviewed = json.loads(item["review"]) if item["review"] else None
            # Finish approvals written by older consoles without asking a model to extract anything.
            if reviewed and reviewed["decision"] == "approve":
                with self.db() as con:
                    row = self._row(con, owner, did)
                    if not row["extraction"] or self.review_digest(row) != reviewed["digest"]:
                        raise ServiceError("REVIEW_CHANGED", "审批证据不一致，不能发布")
                    state = json.loads(row["extraction"])
                approved = {c["id"] for c in state["candidates"] if c["validated"]} & set(reviewed["approved_ids"])
                for ordinal, chunk in enumerate(draft["chunks"]):
                    chunk["semantic_reviewed"] = True
                    chunk["extractions"] = [c for c in state["candidates"] if c["id"] in approved and c["chunk"] == ordinal]
            with self.db() as con:
                con.execute("BEGIN IMMEDIATE")
                self._claimed(con, owner, did, claim)
                active = con.execute("SELECT * FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()
                con.execute("UPDATE documents SET step='indexing' WHERE id=? AND owner=?", (did, owner))
                management.update_state(con, did, total=len(draft["chunks"]))
            if self.require_embeddings:
                configured = self.private_config(owner)
                if not active or not active["dimension"] or index_identity(self.opened(active["config"])) != index_identity(configured):
                    if not local_endpoint(configured):
                        raise ServiceError("EMBEDDING_REBUILD_REQUIRED", ERRORS["EMBEDDING_REBUILD_REQUIRED"], True)
                    # Files from the same batch may enter the queue during the first model probe.
                    for attempt in range(3):
                        try:
                            self.rebuild(owner, local_only=True)
                            break
                        except ServiceError as error:
                            if error.code != "INDEX_CHANGED" or attempt == 2:
                                raise
                            with self.db() as con:
                                self._claimed(con, owner, did, claim)
                    with self.db() as con:
                        active = con.execute("SELECT * FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()

            def authorize_import():
                with self.db() as con:
                    self._claimed(con, owner, did, claim)
                    if revision:
                        revisions.require_source(con, owner, item["logical"], revision)
                return self.authorized_config(owner, active["config"], require_current=True)

            def progress(completed):
                with self.db() as con:
                    con.execute("BEGIN IMMEDIATE")
                    self._claimed(con, owner, did, claim)
                    management.update_state(con, did, completed=completed)

            vectors = self._embed(authorize_import(), draft["chunks"], authorize=authorize_import, progress=progress) if active else []
            if self.require_embeddings and len(vectors) != len(draft["chunks"]):
                raise ServiceError("EMBEDDING_INVALID", ERRORS["EMBEDDING_INVALID"])
            if vectors and len(vectors[0]) != active["dimension"]:
                raise ServiceError("EMBEDDING_DIMENSION", "模型维度已改变，请重建索引")
            if "legacy" not in meta:
                revisions.original(self, owner, item)
            with self.db() as con:
                con.execute("BEGIN IMMEDIATE")
                row = self._claimed(con, owner, did, claim)
                current = con.execute("SELECT id FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()
                if (current[0] if current else None) != (active["id"] if active else None):
                    raise ServiceError("INDEX_CHANGED", "索引已切换，请重试当前步骤", True)
                if active:
                    config_blob = con.execute("SELECT config FROM owners WHERE owner=?", (owner,)).fetchone()[0]
                    self._authorize_generation(self.opened(active["config"]), self._embedding_config(config_blob),
                                               require_current=True)
                self._require_enabled(con, owner, row["logical"])
                if revision:
                    revisions.require_source(con, owner, row["logical"], revision)
                newer = con.execute("""SELECT 1 FROM documents WHERE owner=? AND logical=? AND status='ready'
                    AND step IN ('indexed','retired') AND (uploaded,id) > (?,?) LIMIT 1""",
                    (owner, row["logical"], row["uploaded"], did)).fetchone()
                if parent:
                    self._require_company_label_source(con, owner, row["logical"], parent)
                    if newer:
                        raise ServiceError("LABEL_SOURCE_CHANGED", ERRORS["LABEL_SOURCE_CHANGED"])
                publish = meta.get("legacy", {}).get("active", True) and not newer
                if publish:
                    # Older databases had no distinct retirement marker. A logical document with
                    # no active version must not regain its old indexed history on a later upload.
                    con.execute("""UPDATE documents SET step='retired' WHERE owner=? AND logical=?
                        AND status='ready' AND step='indexed' AND NOT EXISTS (
                            SELECT 1 FROM documents WHERE owner=? AND logical=? AND active=1)""",
                                (owner, row["logical"], owner, row["logical"]))
                    con.execute("UPDATE documents SET active=0 WHERE owner=? AND logical=?", (owner, row["logical"]))
                for ordinal, chunk in enumerate(draft["chunks"]):
                    chunk["stock_codes"] = sorted(set(stock_codes(chunk["text"]) + [
                        code for key, value in chunk["fields"].items()
                        if key.strip().casefold() in ("股票代码", "证券代码", "stock_code", "ticker")
                        for code in stock_codes(str(value), explicit=True)]))
                    chunk["entities"] = {k: chunk["fields"][k] for k in ("company", "industry", "subject", "object", "event", "person") if k in chunk["fields"]}
                    cid = con.execute("INSERT INTO chunks(doc,owner,ordinal,body) VALUES (?,?,?,?)",
                                      (did, owner, ordinal, packed(chunk))).lastrowid
                    con.execute("INSERT INTO chunk_fts(rowid,terms) VALUES (?,?)",
                                (cid, indexing.full_text_terms(chunk, row["metadata"])))
                    if vectors:
                        con.execute("INSERT INTO vectors VALUES (?,?,?)", (active["id"], cid, packed(vectors[ordinal])))
                    self._relations(con, owner, did, cid, chunk, json.loads(row["metadata"]))
                    for candidate in chunk.get("extractions", []):
                        if candidate["kind"] == "relation" and candidate["assertion"] == "asserted":
                            con.execute("INSERT INTO relations(id,owner,doc,chunk,subject,predicate,object,valid_from,valid_to,evidence,origin,claim_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                        (uuid.uuid4().hex, owner, did, cid, candidate["subject"], candidate["predicate"], candidate["object"],
                                         candidate["valid_from"], candidate["valid_to"], candidate["quote"], "model_reviewed", candidate["id"]))
                con.execute("UPDATE documents SET active=?,status='ready',step='indexed',error=NULL,claim=NULL WHERE id=? AND owner=?",
                            (int(publish), did, owner))
                management.update_state(con, did, published=True, completed=len(draft["chunks"]), total=len(draft["chunks"]))
                con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
        except BaseException as exc:
            code = (exc.code if isinstance(exc, ServiceError) else "INTERRUPTED" if not isinstance(exc, Exception)
                    else "UNSUPPORTED_ENCODING" if isinstance(exc, UnicodeDecodeError) else "PARSE_OR_IMPORT_FAILED")
            try:
                self.mark_failed(owner, did, claim, code)
            except ServiceError as blocked:
                if not isinstance(exc, Exception):
                    raise exc from None
                if blocked.code != "BUSY":
                    raise
                raise PendingFailure(owner, did, claim, code) from None
            if not isinstance(exc, Exception):
                raise
        try:
            return self.document(owner, did)
        except ServiceError as exc:
            if exc.code not in ("NOT_FOUND", "FORBIDDEN"):
                raise
            return {"id": did, "status": "deleted"}

    def mark_failed(self, owner, did, claim, code):
        with self.db() as con:
            failed = con.execute("""UPDATE documents SET status='failed',error=?,claim=NULL
                WHERE id=? AND owner=? AND status='processing' AND claim=?""", (code, did, owner, claim))
            if failed.rowcount:
                management.update_state(con, did)
        return {"id": did, "status": "failed" if failed.rowcount else "replaced"}

    def _claimed(self, con, owner, did, claim):
        row = self._row(con, owner, did)
        if row["status"] != "processing" or row["claim"] != claim:
            raise ServiceError("INTERRUPTED", "处理任务已被替换或撤销")
        return row

    def _checkpoint(self, owner, did, claim, step, column, value):
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            self._claimed(con, owner, did, claim)
            con.execute(f"UPDATE documents SET {column}=?,step=? WHERE id=? AND owner=?", (packed(value), step, did, owner))

    def authorized_config(self, owner, blob, *, require_current=False):
        return self._authorize_generation(self.opened(blob), self.private_config(owner), require_current=require_current)

    @staticmethod
    def _authorize_generation(cfg, current, *, require_current):
        same_destination = (current["provider"] == cfg["provider"]
                            and endpoint_base(current["provider"], current["base_url"]) == endpoint_base(cfg["provider"], cfg["base_url"]))
        if (cfg["provider"] != "none" and not local_endpoint(cfg)
                and (not current["allow_external"] or not same_destination)):
            raise ServiceError("EXTERNAL_CONSENT", "旧索引的外发授权已撤销，请按当前配置重建索引")
        if require_current and index_identity(cfg) != index_identity(current):
            raise ServiceError("INDEX_CHANGED", "Embedding 配置已变更，请按当前配置重建索引后重试", True)
        # Matching generations inherit the latest timeout, destination grant
        # and key. A historical snapshot never supplies a credential.
        if index_identity(cfg) == index_identity(current):
            return current
        return {**cfg, "api_key": current.get("api_key", "") if same_destination else ""}

    def _embed(self, cfg, chunks, *, authorize=None, progress=None):
        vectors = []
        for start in range(0, len(chunks), 16):
            if authorize:
                cfg = authorize() or cfg
            batch = chunks[start:start + 16]
            result = self.adapter.embed(cfg, [c["text"] for c in batch])
            if cfg["provider"] != "none":
                indexing.validate(result, len(batch))
            vectors.extend(result)
            if progress and result and len(chunks) > 16:
                progress(len(vectors))
        if vectors and len({len(v) for v in vectors}) != 1:
            raise ServiceError("EMBEDDING_DIMENSION", "批次间向量维度不一致")
        return vectors

    def _relations(self, con, owner, did, cid, chunk, meta):
        fields = chunk.get("normalized_fields", chunk["fields"])
        if chunk["location"].get("extracted_text_offset", 0) != 0:
            return
        if not all(isinstance(fields.get(k), str) and fields[k].strip() for k in ("subject", "predicate", "object")):
            return
        if fields.get("assertion", "asserted") != "asserted":
            return
        if any(len(fields[key]) > maximum for key, maximum in (("subject", 200), ("predicate", 100), ("object", 200))):
            raise ServiceError("REVIEW_REQUIRED", "关系实体或谓词过长，不能截断原始含义")
        start = fields.get("valid_from")
        end = fields.get("valid_to")
        if start:
            start = day(start)
        if end:
            end = day(end)
        if start and end and start > end:
            raise ServiceError("REVIEW_REQUIRED", "关系有效期无效")
        con.execute("INSERT INTO relations(id,owner,doc,chunk,subject,predicate,object,valid_from,valid_to,evidence) VALUES (?,?,?,?,?,?,?,?,?,?)", (uuid.uuid4().hex, owner, did, cid,
                    fields["subject"], fields["predicate"], fields["object"], start, end, packed(chunk["fields"])))

    def rebuild(self, owner, *, local_only=False):
        return indexing.rebuild(self, owner, local_only=local_only)

    def cancel_index(self, owner, gid):
        return indexing.cancel(self, owner, gid)

    def verify_index(self, owner):
        return indexing.verify(self, owner)

    def backfill_embeddings(self, *, apply=False):
        """Inspect coverage across searchable versions; rebuild local indexes only."""
        with self.db() as con:
            scopes = con.execute("""SELECT DISTINCT owner FROM documents
                WHERE status='ready' AND active=1 AND step!='attachment' ORDER BY owner""").fetchall()
        results = []
        for (owner,) in scopes:
            row = {"namespace": owner}
            try:
                self.profile(owner)  # Validate the namespace belongs to the selected vault before rebuilding.
                cfg = self.private_config(owner)
                with self.db() as con:
                    active = con.execute("SELECT id,config,dimension FROM generations WHERE owner=? AND status='active'",
                                         (owner,)).fetchone()
                    total, indexed = con.execute(
                        "SELECT COUNT(*),COUNT((SELECT 1 FROM vectors WHERE generation=? AND chunk=c.id)) " + SEARCHABLE_CHUNKS,
                        (active["id"] if active else None, owner, owner)).fetchone()
                row.update(total=total, indexed=indexed, model=cfg["model"])
                if not total or active and active["dimension"] and indexed == total and index_identity(self.opened(active["config"])) == index_identity(cfg):
                    row["status"] = "current"
                elif not local_endpoint(cfg):
                    row["status"] = "manual_remote_rebuild"
                elif apply:
                    rebuilt = self.rebuild(owner, local_only=True)
                    row.update(status="rebuilt", total=rebuilt["chunks"], indexed=rebuilt["chunks"], dimension=rebuilt["dimension"])
                else:
                    row["status"] = "planned"
            except ServiceError as error:
                row.update(status="failed", code=error.code, error=error.message)
            except InvalidToken:
                row.update(status="failed", code="SECRET_CONFIG", error="当前密钥库无法读取此知识库的配置")
            results.append(row)
        return {"applied": apply, "libraries": results}

    def indexes(self, owner):
        return indexing.history(self, owner)

    def heartbeat(self, host, pid, *, state, current=None, processed=0, started=None):
        # The worker is a separate process, so liveness cannot live in memory: SQLite is
        # the only thing it shares with the console. Only one worker runs at a time
        # (process_lock), so the table keeps the latest beat rather than a history.
        if state not in ("idle", "busy", "stopped"):
            raise ServiceError("INVALID_INPUT", "心跳状态无效")
        now = utcnow().isoformat()
        started = started or now
        wid = f"{host}:{pid}:{started}"
        with self.db() as con:
            con.execute("DELETE FROM workers")
            con.execute("INSERT INTO workers(id,host,pid,started,beat,state,current,processed) VALUES (?,?,?,?,?,?,?,?)",
                        (wid, str(host), int(pid), started, now, state, current, int(processed)))
        return {"id": wid, "state": state, "beat": now}

    def worker_status(self):
        # "Never started" and "went silent" are different problems for the operator: the
        # first needs the command, the second needs a look at the process. Keep them apart.
        with self.db() as con:
            row = con.execute("SELECT * FROM workers ORDER BY beat DESC, rowid DESC LIMIT 1").fetchone()
        if row is None:
            return {"seen": False, "online": False, "state": None, "beat": None, "age": None,
                    "host": None, "pid": None, "processed": 0, "current": None,
                    "current_logical": None, "stale_after": WORKER_STALE}
        age = round(max((utcnow() - datetime.fromisoformat(row["beat"])).total_seconds(), 0.0), 1)
        return {"seen": True, "online": row["state"] != "stopped" and age <= WORKER_STALE,
                "state": row["state"], "beat": row["beat"], "age": age, "host": row["host"],
                "pid": row["pid"], "processed": row["processed"], "current": row["current"],
                "current_logical": None, "stale_after": WORKER_STALE}

    def queue(self, owner, *, limit=5):
        # One GROUP BY feeds the console status bar; the document list has its own paging.
        # Kept cheap on purpose: the console polls this every few seconds.
        self.ensure(owner)
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ServiceError("INVALID_INPUT", "待办条数须为 1–20")
        with self._read_view(owner) as con:
            counts = dict(con.execute("SELECT status, COUNT(*) FROM documents WHERE owner=? GROUP BY status", (owner,)))
            attention = []
            for row in con.execute("SELECT id,logical,filename,status,error,uploaded FROM documents "
                                   "WHERE owner=? AND status IN ('failed','review') "
                                   "ORDER BY CASE status WHEN 'failed' THEN 0 ELSE 1 END, uploaded DESC, id LIMIT ?",
                                   (owner, limit)):
                item = dict(row)
                item["error_message"] = ERRORS.get(item["error"], item["error"])
                attention.append(item)
            jobs = []
            for row in con.execute("""SELECT d.id,d.logical,d.filename,d.uploaded,d.status,d.step,d.error,d.active,
                    s.completed,s.total,s.updated,s.published FROM documents d LEFT JOIN document_state s ON s.document=d.id
                    WHERE d.owner=? ORDER BY CASE d.status WHEN 'processing' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,
                    coalesce(s.updated,d.uploaded) DESC,d.id LIMIT ?""", (owner, limit)):
                jobs.append({**dict(row), "error_message": ERRORS.get(row["error"], row["error"])})
        worker = self.worker_status()
        if worker["current"]:
            # A worker imports for every owner. Name the document only when it is this
            # caller's; another owner's import is not this caller's business.
            with self._read_view(owner) as con:
                own = con.execute("SELECT logical FROM documents WHERE id=? AND owner=?",
                                  (worker["current"], owner)).fetchone()
            worker["current_logical"] = own["logical"] if own else None
            if own is None:
                worker["current"] = None
        counts = {state: counts.get(state, 0) for state in STATES}
        return {"counts": counts, "total": sum(counts.values()),
                "waiting": counts["pending"] + counts["processing"],
                "attention": attention, "worker": worker, "jobs": jobs}

    @staticmethod
    def _retire_history(con, owner, row):
        # An unfinished older import must not republish after its successor has been withdrawn.
        con.execute("""UPDATE documents SET active=0,step='retired',claim=NULL,
            status=CASE WHEN status='ready' THEN 'ready' ELSE 'rejected' END
            WHERE owner=? AND logical=? AND ((status='ready' AND step IN ('indexed','disabled')) OR
                status IN ('pending','processing','failed','review','cancelled','rejected'))""",
                    (owner, row["logical"]))

    def retire(self, owner, did):
        # Withdraws a version from retrieval while keeping its encrypted original:
        # deletion cannot be undone, so "revoke" must not be mapped onto it. Older
        # versions stay inactive because retirement is not a rollback.
        self.ensure(owner)
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            row = self._row(con, owner, did)
            if not row["active"]:
                raise ServiceError("INVALID_STATE", "该版本未激活，无需撤销")
            self._retire_history(con, owner, row)
            management.update_state(con, did)
            con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
        return {"id": did, "status": "retired"}

    def delete(self, owner, did):
        self.ensure(owner)
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            row = self._row(con, owner, did)
            if row["active"]:
                self._retire_history(con, owner, row)
            con.execute("UPDATE documents SET active=0,status='deleting',claim=NULL WHERE owner=? AND id=?", (owner, did))
            con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
        try:
            (self.root / owner / (did + ".bin")).unlink(missing_ok=True)
        except OSError:
            raise ServiceError("DELETE_PENDING", "原件暂时无法删除，请重试删除", True) from None
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            self._row(con, owner, did)
            ids = [r[0] for r in con.execute("SELECT id FROM chunks WHERE owner=? AND doc=?", (owner, did))]
            for cid in ids:
                con.execute("DELETE FROM chunk_fts WHERE rowid=?", (cid,))
                con.execute("DELETE FROM vectors WHERE chunk=?", (cid,))
            con.execute("DELETE FROM review_audit WHERE owner=? AND doc=?", (owner, did))
            con.execute("DELETE FROM relations WHERE owner=? AND doc=?", (owner, did))
            con.execute("DELETE FROM chunks WHERE owner=? AND doc=?", (owner, did))
            con.execute("DELETE FROM documents WHERE owner=? AND id=?", (owner, did))
            con.execute("DELETE FROM document_state WHERE document=?", (did,))
            management.touch_library(con, owner)
            con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
        # Deletion does not reactivate older versions.
        return {"status": "deleted", "id": did}

    def search(self, owner, query, *, as_of=None, start_date=None, stock_code=None, entity=None,
               limit=DEFAULT_RETRIEVAL, domains=None, retrieval=DEFAULT_RETRIEVAL, preset="stock",
               document_format=None, topic=None, cutoff_at=None, prior_day_only=False, metadata_filters=None,
               min_similarity=None, score_threshold=None, candidate_limit=None, rerank="off"):
        started = perf_counter()
        if limit is DEFAULT_RETRIEVAL or retrieval is DEFAULT_RETRIEVAL:
            profile = self.profile(owner)
            limit = profile["top_k"] if limit is DEFAULT_RETRIEVAL else limit
            retrieval = profile["retrieval"] if retrieval is DEFAULT_RETRIEVAL else retrieval
        else:
            self.ensure(owner)
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 4000:
            raise ServiceError("INVALID_INPUT", "查询须为 1–4000 字符")
        metadata_filters = validate_options(limit=limit, retrieval=retrieval, metadata_filters=metadata_filters,
                                            min_similarity=min_similarity, score_threshold=score_threshold,
                                            candidate_limit=candidate_limit, rerank=rerank)
        if preset not in ("general", "stock"):
            raise ServiceError("INVALID_INPUT", "检索场景须为 general 或 stock")
        stock = preset == "stock"
        vector_only = retrieval == "vector"
        if document_format is not None and (not isinstance(document_format, str) or "." + document_format not in FORMATS):
            raise ServiceError("INVALID_INPUT", "文件格式筛选无效")
        if document_format == "htm":
            document_format = "html"
        if topic is not None and (not isinstance(topic, str) or not 1 <= len(topic.strip()) <= 100):
            raise ServiceError("INVALID_INPUT", "主题标签须为 1–100 字符")
        topic_key = topic.strip().casefold() if topic else None
        as_of, cutoff = _window(as_of, cutoff_at, prior_day_only)
        start_date = day(start_date) if start_date else None
        # 空列表代表「什么都不许读」，与 None（不限制）必须区分开。
        allowed_domains = domain_scope(domains)
        if stock_code is not None and (not stock or not isinstance(stock_code, str) or not stock_codes(stock_code, explicit=True)):
            raise ServiceError("INVALID_INPUT", "股票代码只适用于股票研究，且须填写有效代码")
        if entity is not None and (not isinstance(entity, str) or not 1 <= len(entity.strip()) <= 200):
            raise ServiceError("INVALID_INPUT", "实体参数无效")
        code_filter = set(stock_codes(stock_code, explicit=True)) if stock_code else set()
        normalized_query = label_text(query)
        with self._read_view(owner) as con:
            revision = con.execute("SELECT revision FROM owners WHERE owner=?", (owner,)).fetchone()[0]
            selected = _visible_versions(con, owner, as_of, cutoff, prior_day_only, domains=allowed_domains)
            # Apply file predicates once, after choosing the visible version.
            # Filtering earlier could resurrect a superseded version.
            by_doc = {}
            for logical, version in selected.items():
                file_format = Path(version.filename).suffix.lower().removeprefix(".")
                if file_format == "htm":
                    file_format = "html"
                if document_format and file_format != document_format:
                    continue
                meta = version.metadata
                info = {"doc": version.document_id, "filename": version.filename, "uploaded": version.order[1],
                        "logical": logical, "hash": version.source_hash, "metadata": meta, "document_format": file_format}
                if not metadata_matches(info, meta, metadata_filters):
                    continue
                if topic_key and not any(tag.casefold() == topic_key for tag in meta.get("topics", [])):
                    continue
                if start_date and (not meta["document_date"] or meta["document_date"] < start_date):
                    continue
                by_doc[version.document_id] = info
            selected_ids = packed(list(by_doc))
            active = (con.execute("SELECT * FROM generations WHERE owner=? AND status='active'", (owner,)).fetchone()
                      if retrieval != "lexical" else None)
            eligible, columns, unreleased = [], {}, set()
            timing = UnboundHeaders(as_of, cutoff, prior_day_only)
            for cid, did, ordinal, body in con.execute("""SELECT id,doc,ordinal,body FROM chunks
                    WHERE owner=? AND doc IN (SELECT value FROM json_each(?))""", (owner, selected_ids)):
                info = by_doc[did]
                meta = info["metadata"]
                chunk = json.loads(body)
                if ordinal < HEADER_LIMIT and not timing.visible(did, ordinal, chunk):
                    unreleased.add(did)
                if chunk.get("question_only") or not visible_row(row_metadata(chunk, columns=columns), as_of, cutoff, prior_day_only):
                    continue
                if start_date and chunk.get("data_date") and chunk["data_date"] < start_date:
                    continue
                # A ticker typed in the current row is more specific than file-wide tags.
                codes = chunk.get("stock_codes") or (meta["stock_codes"] if len(meta["stock_codes"]) == 1 else [])
                if code_filter and code_filter.isdisjoint(codes):
                    continue
                record = {**chunk, **info, "id": cid, "ordinal": ordinal, "codes": codes}
                if "company" in metadata_filters and not contains_company(record, metadata_filters["company"]):
                    continue
                eligible.append(record)
            if unreleased:
                # Only older, unbound chunks need this conservative document-wide check.
                eligible = [r for r in eligible if r["doc"] not in unreleased or r.get("source_timing")]
            # No subject, relation, FTS rank or vector may originate outside this snapshot.
            registry, stocks = {}, {}
            if stock or entity:
                for row in eligible:
                    for name in row["metadata"]["companies"]:
                        registry.setdefault(name, set()).add(row["logical"])
                    for code in row["codes"]:
                        stocks.setdefault(code, set()).add(row["logical"])
            mentions, shared_stem = company_mentions(normalized_query, registry) if stock else ({}, False)
            subjects = entity_anchors(normalized_query if stock else "", entity, stock_code, registry, stocks, mentions)
            anchors = subjects if stock else []
            explicit = next((item for item in subjects if item["kind"] == "entity" and item["source"] == "param"), None)
            ambiguous = bool(explicit and not explicit["slots"] and sum(flat(entity) in flat(name) for name in registry) > 1)
            company, focus, shared_label = (general_company_topic(normalized_query, eligible)
                                            if not stock and retrieval != "lexical" else (None, normalized_query, False))
            if (shared_stem or shared_label) and not (entity or code_filter):
                ambiguous = True
            if ambiguous:
                eligible = []
            if company:
                eligible = [row for row in eligible if contains_company(row, company)]
            plan = Query(normalized_query, stock=stock, retrieval=retrieval, anchors=anchors, focus=focus)
            edges = []
            if stock and eligible and not vector_only and plan.relation:
                visible_ids = packed([r["id"] for r in eligible if not r["metadata"]["valid_to"] or r["metadata"]["valid_to"] >= as_of])
                relations = [dict(r) for r in con.execute("""SELECT * FROM relations WHERE owner=?
                    AND chunk IN (SELECT value FROM json_each(?)) AND doc IN (SELECT value FROM json_each(?))
                    AND (valid_from IS NULL OR valid_from='' OR valid_from<=?)
                    AND (valid_to IS NULL OR valid_to='' OR valid_to>=?)""", (owner, visible_ids, selected_ids, as_of, as_of))]
                edges = context_edges(relations, normalized_query, anchors, entity)
            edge_ids = {edge["chunk"] for edge in edges}
            connected = {value for edge in edges for value in (edge["subject"], edge["object"])} if plan.risk else set()
            scoped = []
            bind_subject = vector_only and any(item["slots"] for item in anchors)
            for row in eligible:
                row["linked"] = row["id"] in edge_ids or (
                    plan.risk_evidence(row) and any(contains_company(row, name) or name in row["metadata"]["industries"] for name in connected))
                if explicit and not (row["linked"] or contains_company(row, explicit["value"])):
                    continue
                belongs = any(
                    (item["value"] in row["codes"] if item["kind"] == "stock_code" else contains_company(row, item["value"]))
                    for item in anchors)
                if bind_subject and not belongs:
                    continue
                row["anchored"] = not vector_only and belongs
                scoped.append(row)
            unmatched = bool(entity and not scoped and not ambiguous)
            if explicit:
                allowed_slots = {row["logical"] for row in scoped}
                anchors = [{**item, "slots": sorted(allowed_slots.intersection(item["slots"]))} for item in anchors
                           if item["source"] == "param" or allowed_slots.intersection(item["slots"])]
            eligible = [row for row in scoped if plan.supports(row)]
            ids = {row["id"] for row in eligible}
            ranks, matched = plan.keywords(con, owner, eligible, ids)
            vecs, index_error = {}, None
            if active and active["dimension"] and ids:
                records = con.execute("""SELECT chunk,vector FROM vectors
                    WHERE generation=? AND chunk IN (SELECT value FROM json_each(?))""", (active["id"], packed(list(ids))))
                try:
                    vecs = checked_vectors(records, ids, active["dimension"])
                except ServiceError as exc:
                    index_error = exc
        vector_ranks, similarities, warnings = {}, {}, []
        effective_mode = "vector" if vector_only else "lexical"
        vector_floor = min_similarity
        vector_error, model_called = None, False
        if retrieval != "lexical" and ids:
            try:
                if index_error:
                    raise index_error
                if not vecs:
                    raise ServiceError("EMBEDDING_UNBUILT", "未启用语义向量索引")
                cfg = self.authorized_config(owner, active["config"], require_current=True)
                model_called = True
                vector = checked_query(self.adapter.embed(cfg, [plan.text]), active["dimension"])
                # Both sides were verified against the same index dimension.
                similarities = {cid: sum(map(mul, vector, values)) for cid, values in vecs.items()}
                if vector_floor is None:
                    # The calibrated floor applies to general retrieval and Chinese stock questions
                    # with this particular local model. Other models keep their own scale.
                    calibrated = (not stock or bool(re.search(r"[\u3400-\u9fff]", normalized_query))
                                  or bool(re.search(r"[?？]", normalized_query)))
                    if (calibrated and cfg["provider"] == "ollama" and local_endpoint(cfg)
                            and cfg["model"] in ("embeddinggemma", LOCAL_EMBEDDING["model"])
                            and cfg["version"] == "1" and active["dimension"] == 768):
                        vector_floor = EMBEDDINGGEMMA_GENERAL_FLOOR
                    else:
                        vector_floor = 0.
                retained = [(cid, score) for cid, score in similarities.items() if score > 0. and score + 1e-12 >= vector_floor]
                vector_ranks = {cid: i + 1 for i, (cid, _) in enumerate(sorted(retained, key=lambda p: (-p[1], p[0])))}
                effective_mode = "vector" if vector_only else "hybrid"
            except ServiceError as exc:
                vector_error = exc.code
                if vector_only:
                    effective_mode = "unavailable"
                    warnings.append(f"{exc.code}：纯向量检索不可用，请检查服务及索引或改用关键词")
                else:
                    detail = "未启用语义向量索引，" if exc.code == "EMBEDDING_UNBUILT" else ""
                    warnings.append(f"{exc.code}：{detail}已降级为关键词" + ("与关系检索" if stock else "检索"))
        vecs.clear()
        if company:
            warnings.append(f"已按资料中的公司「{company}」聚焦问题主题")
        if ambiguous:
            warnings.append("主体简称匹配多家公司，请改用公司全称或股票代码")
        if unmatched:
            warnings.append("主体名称没有匹配到任何可读资料；若填的是简称，请改用公司全称或股票代码")
        if stock and ANAPHORA.search(query) and not anchors:
            warnings.append("查询含「该公司」一类指代但没有锚定到具体主体，可填写公司名称或股票代码收窄")
        results = []
        dropped = 0
        for row in eligible:
            cid = row["id"]
            graph = row["anchored"] or row["linked"]
            if edges and plan.risk and not graph and cid not in ranks:
                # A semantically similar but disconnected incident is not evidence for this graph.
                continue
            # Naming a company is not evidence that the filing answers the topic.
            if cid not in ranks and cid not in vector_ranks and not (row["linked"] or graph and plan.subject_only):
                continue
            score = sum(1 / (RRF_BASE + ranking[cid]) for ranking in (ranks, vector_ranks) if cid in ranking)
            if graph:
                score += 1 / (RRF_BASE + 1)
            if score_threshold is not None and relative_score(score) < score_threshold:
                dropped += 1
                continue
            if score:
                meta = row["metadata"]
                results.append({"citation_id": f"{row['doc']}:{row['ordinal']}", "document_id": row["doc"], "chunk_id": cid,
                                "anchored": row["anchored"], "logical": row["logical"], "filename": row["filename"],
                                "expired": bool(meta["valid_to"] and meta["valid_to"] < as_of), "metadata": meta,
                                "text": row["text"], "_source": row, "score": score, "normalized_score": relative_score(score),
                                "matched_terms": matched.get(cid, []),
                                "ranking": {"keyword_rank": ranks.get(cid), "vector_rank": vector_ranks.get(cid),
                                            "vector_similarity": round(similarities[cid], 6) if cid in vector_ranks else None,
                                            "stock_context": graph}})
        # Peers can provide comparison context but cannot be the only evidence for a named issuer.
        if (not vector_only and any(anchor["slots"] for anchor in anchors)
                and not any(item["ranking"]["stock_context"] for item in results)):
            results = []
        total_candidates = len(results)
        results, candidate_limit = ranked_candidates(results, limit=limit, candidate_limit=candidate_limit,
                                                     rerank=rerank, query_words=plan.words)
        # 版本槽位优先：一份长资料的多个切片会占满名额，先把每个 logical 的最好一段纳入，
        # 再按分数补齐剩余名额。limit 仍严格生效，结果集不会因此变大。
        chosen, seen_logical = [], set()
        for item in results:
            if len(chosen) >= limit:
                break
            if item["logical"] not in seen_logical:
                seen_logical.add(item["logical"])
                chosen.append(item)
        shown = {item["chunk_id"] for item in chosen}
        for item in results:
            if len(chosen) >= limit:
                break
            if item["chunk_id"] not in shown:
                shown.add(item["chunk_id"])
                chosen.append(item)
        groups = {}
        for item in results:
            group = groups.get(item["logical"])
            if group is None:
                meta = item["metadata"]
                group = {"logical": item["logical"], "document_id": item["document_id"], "filename": item["filename"],
                         "document_date": meta["document_date"], "available_date": meta["available_date"],
                         "valid_to": meta["valid_to"], "expired": item["expired"],
                         "hits": 0, "shown": 0, "best_citation": item["citation_id"]}
                groups[item["logical"]] = group
            group["hits"] += 1
            group["shown"] += 1 if item["chunk_id"] in shown else 0
        order = {slot: index for index, slot in enumerate(groups)}
        chosen.sort(key=lambda item: order[item["logical"]])
        for position, hit in enumerate(chosen, 1):
            _complete_hit(hit, as_of)
            hit["display_rank"] = position
        chosen_ids = {r["chunk_id"] for r in chosen}
        # Ranking can outlive a concurrent withdrawal, deletion or publication during embedding.
        with self._read_view(owner) as con:
            if con.execute("SELECT revision FROM owners WHERE owner=?", (owner,)).fetchone()[0] != revision:
                raise ServiceError("INDEX_CHANGED", "检索期间资料或授权发生变化，请重新检索", True)
        reason_code, reason = None, None
        if not chosen:
            if ambiguous:
                reason_code, reason = "AMBIGUOUS_ENTITY", "主体简称存在歧义，请填写完整名称或股票代码"
            elif not scoped:
                reason_code, reason = "NO_ELIGIBLE", "当前权限、资料时点与筛选条件下没有可用分段"
            elif effective_mode == "unavailable":
                reason_code, reason = "VECTOR_UNAVAILABLE", "向量服务或索引不可用，本次未自动改用关键词"
            elif dropped or (similarities and not vector_ranks and min_similarity is not None):
                reason_code, reason = "BELOW_THRESHOLD", "没有候选达到当前阈值，请检查向量相似度和融合分设置"
            else:
                reason_code, reason = "NO_RELEVANT", "缺少与查询主题和期间一致的证据，请核对主体、关键词或报告期"
        diagnostics = {"eligible_chunks": len(scoped), "candidate_count": total_candidates, "candidate_limit": candidate_limit,
                       "keyword_matches": len(ranks), "vector_matches": len(vector_ranks), "threshold_excluded": dropped,
                       "min_similarity": vector_floor, "score_threshold": score_threshold, "rerank": rerank,
                       "retrieval_requested": retrieval, "model_called": model_called, "vector_error": vector_error,
                       "reason": reason, "reason_code": reason_code}
        return {"query": query, "aliases": plan.aliases, "anchors": anchors, "as_of": as_of, "start_date": start_date, "results": chosen,
                "diagnostics": diagnostics, "elapsed_ms": round((perf_counter() - started) * 1000, 3),
                **({"cutoff_at": cutoff_at or cutoff.isoformat(), "prior_day_only": prior_day_only} if cutoff else {}),
                "groups": [g for g in groups.values() if g["shown"]], "logical_total": len(groups), "limit": limit,
                "retrieval_mode": effective_mode, "preset": preset,
                "domains": sorted(allowed_domains) if allowed_domains is not None else None,
                "relations": [r for r in edges if r["chunk"] in chosen_ids], "warnings": warnings}

    def answer(self, owner, query, **filters):
        return self.summarize(self.search(owner, query, **filters))

    @staticmethod
    def summarize(found):
        """Extract evidence from final, authorized hits, including a multi-library merge."""
        citations = found["results"]
        end = found.get("cutoff_at") or found["as_of"]
        lines = [f"资料截止于 {end}。以下是可核对的来源摘录。"]
        if not citations:
            lines.append("证据不足：未找到当前权限与时间范围内的资料。")
        for item in citations:
            lines.append(f"[{item['citation_id']}] {item['metadata']['document_date'] or '日期未知'} {item['filename']}：{item['text']}")
        conflicts = table_conflicts(citations, financial_only=found["preset"] == "general")
        if found["preset"] == "general":
            return {**found, "answer": "\n\n".join(lines), "conflicts": conflicts, "inferences": [], "mode": "evidence_extract"}
        for edge in found["relations"]:
            cite = next((c["citation_id"] for c in citations if c["chunk_id"] == edge["chunk"]), None)
            if cite:
                lines.append(f"关系证据：{edge['subject']} —{edge['predicate']}→ {edge['object']}；有效期 {edge['valid_from'] or '未知'} 至 {edge['valid_to'] or '未声明'} [{cite}]")
        inferences = []
        for edge in found["relations"]:
            if edge["predicate"] not in ("供应商", "supplier", "采购自"):
                continue
            relation_source = next((c for c in citations if c["chunk_id"] == edge["chunk"]), None)
            for event in citations:
                risk = next((word for word in ("停产", "延期", "短缺", "制裁", "火灾") if word in event["text"]), None)
                supported_event = True
                if event.get("semantic_reviewed"):
                    typed_events = [c for c in event.get("extractions", []) if c["kind"] == "event" and c["assertion"] == "asserted"
                                    and c["subject"] == edge["object"] and c["event_date"] and c["event_date"] <= found["as_of"]
                                    and risk and risk in c["quote"]]
                    supported_event = bool(typed_events)
                elif risk:
                    clauses = [part for part in re.split(r"[，,。；;\n]", event["text"]) if risk in part]
                    supported_event = bool(clauses) and not any(re.search(r"否认|并非|不是|不再|尚未|未确认|未发生|未停产|不停产|没有|传闻|可能|拟|计划", part) for part in clauses)
                if edge.get("origin") == "model_reviewed" and not edge["valid_from"]:
                    supported_event = False
                if (supported_event and risk and edge["object"] in event["text"] and event["chunk_id"] != edge["chunk"]
                        and not event["warnings"] and relation_source and not relation_source["warnings"]):
                    refs = [relation_source["citation_id"], event["citation_id"]]
                    text = (f"条件性推断：资料将{edge['object']}列为{edge['subject']}的供应商，且有涉及该供应商的{risk}信息；"
                            f"{edge['subject']}可能存在交付连续性风险。采购占比、事件影响范围与替代能力尚无证据，不能量化损失。")
                    inferences.append({"text": text, "evidence_ids": refs, "kind": "bounded_rule_inference"})
                    lines.append(text + " " + " ".join(f"[{ref}]" for ref in refs))
        warnings = found["warnings"] + [w for c in citations for w in c["warnings"]]
        if conflicts:
            warnings.append("来源字段取值不同，请核对周期与口径：" + "、".join(dict.fromkeys(c["field"] for c in conflicts)))

        metric_groups = {}
        for item in citations:
            for claim in item.get("extractions", []):
                if claim["kind"] == "metric" and claim["assertion"] == "asserted":
                    key = (claim["subject"], claim["predicate"], claim["period"], claim["unit"])
                    metric_groups.setdefault(key, []).append({"value": claim["value"], "citation_id": item["citation_id"],
                                                              "document_date": item["metadata"]["document_date"]})
        typed_conflicts = [{"subject": key[0], "field": key[1], "period": key[2], "unit": key[3], "sources": items,
                            "status": "same_period_unit_different_source_values"} for key, items in metric_groups.items()
                           if len({Decimal(i["value"].replace(",", "")) for i in items}) > 1]
        if typed_conflicts:
            warnings.append("相同主体、指标、周期和单位存在不同来源数值，请核对原文，不自动择一")
        warnings.append("不能仅凭供应商或事件关联推断影响规模、确定因果关系或收益；需进一步核实。")
        return {**found, "answer": "\n\n".join(lines), "warnings": sorted(set(warnings)),
                "inferences": inferences, "conflicts": conflicts + typed_conflicts, "mode": "evidence_extract"}
