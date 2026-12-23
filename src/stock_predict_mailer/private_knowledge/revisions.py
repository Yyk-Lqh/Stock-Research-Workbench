"""Derive a replacement version from a published one without mutating its evidence."""
from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import suppress

from cryptography.fernet import InvalidToken

from ..agent_service.contracts import ServiceError, utcnow
from . import management
from .financial import financial_hints
from .parsing import estimated_tokens, segment_options, segment_text

FIELDS = {
    "edit": {"index", "text"}, "split": {"index", "offset"}, "merge": {"index"},
    "disable": {"index"}, "enable": {"index"}, "reparse": {"chunk_size", "segmentation"},
    "metadata": {"metadata"},
}
LABELS = {"companies", "industries", "topics", "stock_codes", "report_type", "report_period"}


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def with_label_time(meta, uploaded):
    # Older manual label confirmations preserved the source's availability
    # but did not record the new attribution's own time. Leave the stored
    # document and its historic citation payload untouched.
    if "company_labels_from" in meta and "revised_at" not in meta:
        return {**meta, "revised_at": uploaded}
    return meta


def original(kb, owner, row):
    if "legacy" in json.loads(row["metadata"]):
        raise ServiceError("NOT_FOUND", "旧库仅保存文本分段，原始文件不可用")
    try:
        encrypted = (kb.root / owner / (row["id"] + ".bin")).read_bytes()
        raw = kb.store.cipher.decrypt(encrypted)
    except FileNotFoundError:
        raise ServiceError("NOT_FOUND", "原始文件已不存在") from None
    except (OSError, InvalidToken):
        raise ServiceError("ORIGINAL_INVALID", "无法验证加密原件，请检查原件和工作区密钥") from None
    if hashlib.sha256(raw).hexdigest() != row["hash"]:
        raise ServiceError("ORIGINAL_INVALID", "原件与文档指纹不符，请先核对原始文件")
    return encrypted, raw


def require_source(con, owner, logical, source):
    if not con.execute("""SELECT 1 FROM documents WHERE owner=? AND logical=? AND id=? AND status='ready'
        AND step='indexed' AND active=1""", (owner, logical, source)).fetchone():
        raise ServiceError("REVISION_CHANGED", "来源版本已更新、停用或下架，请重新核对")


def _replace_text(source, value):
    text = value.strip()
    if not text or len(text) > 4000 or "\x00" in text:
        raise ServiceError("INVALID_INPUT", "修改后的每段须为 1–4000 个字符且不含空字符")
    chunk = {key: val for key, val in source.items() if key not in (
        "extractions", "semantic_reviewed", "parent_context", "financial_hints", "stock_codes", "entities")}
    chunk.update(text=text, manual=True, characters=len(text), estimated_tokens=estimated_tokens(text))
    if hints := financial_hints(text):
        chunk["financial_hints"] = hints
    return chunk


def _revise_chunks(chunks, raw, meta):
    action, index = raw["action"], raw["index"]
    if type(index) is not int or not 0 <= index < len(chunks):
        raise ServiceError("INVALID_INPUT", "分段序号无效，请刷新文档")
    chunk = chunks[index]
    if bool(chunk.get("disabled")) != (action == "enable"):
        raise ServiceError("INVALID_STATE", "分段已停用或已启用，请刷新后核对")
    if action in ("disable", "enable"):
        if action == "disable":
            chunk["disabled"] = True
        else:
            chunk.pop("disabled", None)
    else:
        if chunk.get("fields"):
            raise ServiceError("INVALID_STATE", "表格行含结构化字段，请更新原文件以保留列、单位和时间")
        if chunk.get("qa"):
            raise ServiceError("INVALID_STATE", "问答有独立的来源位置，请在原文件中修改后重新上传")
        value = chunk["text"]
        if action == "edit":
            if not isinstance(raw["text"], str) or len(raw["text"]) > 4000:
                raise ServiceError("INVALID_INPUT", "修改内容须为 1–4000 个字符")
            replacement = segment_text(raw["text"], meta.get("segmentation"))
            if value == replacement:
                raise ServiceError("INVALID_INPUT", "分段内容没有变化")
            chunks[index] = _replace_text(chunk, replacement)
            meta["revised_at"] = utcnow().isoformat()
        elif action == "split":
            offset = raw["offset"]
            if type(offset) is not int or not 0 < offset < len(value):
                raise ServiceError("INVALID_INPUT", "请把拆分位置放在分段正文内部")
            before, after = _replace_text(chunk, value[:offset]), _replace_text(chunk, value[offset:])
            # Both keep the true source anchor, including when normalized text has a different length.
            after["split_offset"] = offset
            chunks[index:index + 1] = [before, after]
        elif action == "merge":
            other = chunks[index + 1] if index + 1 < len(chunks) else None
            if (not other or other.get("disabled") or other.get("fields") or other.get("qa")
                    or any(chunk.get(k) != other.get(k) for k in ("heading", "data_date", "normalized_fields", "source_timing"))
                    or any(chunk["location"].get(k) != other["location"].get(k) for k in ("sheet", "page", "slide"))):
                raise ServiceError("INVALID_STATE", "仅可合并同章节、同页、相邻且启用的普通文本段")
            merged = _replace_text(chunk, value + "\n" + other["text"])
            merged["merged_locations"] = [*chunk.get("merged_locations", [chunk["location"]]),
                                          *other.get("merged_locations", [other["location"]])]
            if chunk.get("original") != other.get("original"):
                merged["original"] = chunk.get("original", value) + "\n" + other.get("original", other["text"])
            chunks[index:index + 2] = [merged]
    # An old parent can contain the text of a removed or corrected child. Prefer a
    # smaller, verified context to silently leaking the stale sibling on another hit.
    if action in ("disable", "edit", "merge", "split"):
        meta["manual_changes"] = True
        old_parent = chunk.get("parent_context")
        old_heading = chunk["text"].strip("# ")
        for sibling in chunks:
            if sibling.get("parent_context") and (sibling.get("parent_context") == old_parent
                                                  or chunk["text"] in sibling["parent_context"] or action == "merge"):
                sibling.pop("parent_context", None)
            if action in ("disable", "edit") and old_heading and old_heading in (sibling.get("heading") or ""):
                sibling["heading"] = ""


def fragments(con, owner, source):
    draft = json.loads(source["draft"] or "{}")
    rows = con.execute("SELECT ordinal,body FROM chunks WHERE owner=? AND doc=? ORDER BY ordinal", (owner, source["id"]))
    pieces = []
    for expected, row in enumerate(rows):
        if row["ordinal"] != expected:
            raise ServiceError("INVALID_STATE", "旧分段编号不连续，请先核对来源")
        pieces.append(json.loads(row["body"]))
    if ("chunks" in draft and len(draft["chunks"]) != len(pieces)) or not (pieces or draft.get("disabled_chunks")):
        raise ServiceError("INVALID_STATE", "源版本分段不完整，请核对原件后重新解析")
    for excluded in draft.get("disabled_chunks", []):
        if not 0 <= excluded["index"] <= len(pieces):
            raise ServiceError("INVALID_STATE", "停用的分段顺序异常，请重新核对")
        pieces.insert(excluded["index"], {**excluded["chunk"], "disabled": True})
    return draft, pieces


def stage(kb, owner, did, raw, *, write):
    kb.check_owner(owner)
    if not isinstance(raw, dict) or not isinstance(raw.get("action"), str) or raw["action"] not in FIELDS:
        raise ServiceError("INVALID_INPUT", "请选择分段操作、标签修订或重新解析")
    action = raw["action"]
    if set(raw) != FIELDS[action] | {"action"}:
        raise ServiceError("INVALID_INPUT", "修订参数无效")
    try:
        fingerprint = hashlib.sha256(encoded(raw).encode()).hexdigest()
    except (TypeError, ValueError, RecursionError):
        raise ServiceError("INVALID_INPUT", "修订参数须为有效的 JSON 值") from None
    target = None
    try:
        with kb.db() as con:
            con.execute("BEGIN IMMEDIATE")
            management.require_open(con, owner)
            source = kb._row(con, owner, did)
            logical = source["logical"]
            existing = con.execute("""SELECT * FROM documents WHERE owner=? AND logical=? AND status!='deleting'
                AND json_extract(metadata,'$.revision_of')=? AND json_extract(metadata,'$.revision_digest')=?""",
                                   (owner, logical, did, fingerprint)).fetchone()
            if existing:
                return {**kb._summary(existing), "duplicate": True}
            require_source(con, owner, logical, did)
            kb._require_company_label_slot(con, owner, logical)
            meta = with_label_time(json.loads(source["metadata"]), source["uploaded"])
            if "legacy" in meta:
                raise ServiceError("INVALID_STATE", "迁移资料缺少原件，请保留旧引用并上传新原件")
            meta.pop("company_labels_from", None)
            meta.update(revision_kind=action, revision_of=did, revision_digest=fingerprint)
            encrypted, content = original(kb, owner, source)
            if action == "reparse":
                meta.pop("manual_changes", None)
                size = raw["chunk_size"]
                options = segment_options(size, raw["segmentation"])
                meta["chunk_size"] = size
                meta["segmentation"] = options
                draft, step = None, "received"
            else:
                draft, chunks = fragments(con, owner, source)
                if action == "metadata":
                    changes = raw["metadata"]
                    if not isinstance(changes, dict) or not changes or set(changes) - LABELS:
                        raise ServiceError("INVALID_INPUT", "仅可修订主体、行业、主题、代码和财报标签")
                    cleared = {k for k in ("report_type", "report_period") if k in changes and changes[k] is None}
                    checked = kb.metadata({key: value for key, value in changes.items() if key not in cleared})
                    if all(meta.get(key) == checked.get(key) for key in changes):
                        raise ServiceError("INVALID_INPUT", "文档标签没有变化")
                    for key in cleared:
                        meta.pop(key, None)
                    meta.update({key: checked[key] for key in changes if key not in cleared}, revised_at=utcnow().isoformat())
                else:
                    _revise_chunks(chunks, raw, meta)
                draft["chunks"] = [chunk for chunk in chunks if not chunk.get("disabled")]
                draft["disabled_chunks"] = [{"index": index, "chunk": chunk} for index, chunk in enumerate(chunks)
                                            if chunk.get("disabled")]
                step = "chunked"
            version = uuid.uuid4().hex
            target = kb.root / owner / (version + ".bin")
            write(target, encrypted)
            con.execute("""INSERT INTO documents(id,owner,logical,filename,hash,metadata,uploaded,status,step,parsed,draft)
                VALUES(?,?,?,?,?,?,?,'pending',?,?,?)""",
                        (version, owner, logical, source["filename"], source["hash"], encoded(meta), utcnow().isoformat(),
                         step, source["parsed"] if draft else None, encoded(draft) if draft else None))
            management.update_state(con, version, size=len(content), total=len(draft["chunks"]) if draft else 0)
            con.execute("UPDATE owners SET revision=revision+1 WHERE owner=?", (owner,))
            result = kb._summary(kb._row(con, owner, version))
        return result
    except BaseException:
        if target:
            with suppress(OSError):
                target.unlink(missing_ok=True)
        raise
