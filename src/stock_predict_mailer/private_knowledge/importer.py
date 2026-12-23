"""Bulk import of a folder tree, driven by a reviewable CSV manifest.

The manifest carries distinct dates and labels for each file across an entire tree.
The console and CLI use the same upload queue, duplicate detection and encrypted
originals. A dry run returns the plan and per-file failures without publishing.

Two rules are deliberately strict, because both mistakes are permanent:

* ``available_date`` is never guessed silently. Prefer the declared availability.
  The document-date fallback and explicit ``--assume-available-today`` flag are
  counted in warnings so the reviewer can investigate each inferred date.
* A manifest is authoritative. When one is supplied, files it does not list are
  skipped rather than imported with invented metadata, and rows that name a
  missing file are reported as failures.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import stat
import sys
from contextlib import nullcontext
from pathlib import Path, PureWindowsPath

from ..agent_service.contracts import ServiceError, utcnow
from ..core import atomic_create
from ..knowledge_api import open_store, preview_workspace
from ..naming import env, env_key
from .companies import company_key
from .parsing import FORMATS

COLUMNS = ("path", "logical", "source", "document_date", "available_date", "valid_to",
           "companies", "industries", "topics", "stock_codes", "published_at", "available_at", "report_type", "report_period")
TAGS = ("companies", "industries", "topics", "stock_codes")
SPLIT = re.compile(r"[;,|、，；]")
MAX_BYTES = 10 * 1024 * 1024
SKIP_DIRS = {"__pycache__", "private-knowledge"}


def _posix(folder, path):
    return path.relative_to(folder).as_posix()


def _files(folder, recursive, exclude):
    # Never follow a symlink or Windows junction outside the directory review.
    pending, files, failures = [folder], [], []
    while pending:
        directory = pending.pop()
        try:
            children = list(directory.iterdir())
        except OSError:
            failures.append({"path": _posix(folder, directory), "error": "目录无法读取，请确认访问权限"})
            continue
        for item in children:
            if item.name.startswith(".") or item.name.casefold() in SKIP_DIRS:
                continue
            try:
                info = item.lstat()
            except OSError:
                failures.append({"path": _posix(folder, item), "error": "文件不可访问或已移出导入目录"})
                continue
            if stat.S_ISLNK(info.st_mode) or (hasattr(info, "st_file_attributes")
                                             and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            if recursive and stat.S_ISDIR(info.st_mode):
                pending.append(item)
            elif stat.S_ISREG(info.st_mode) and item.resolve() not in exclude:
                files.append(item)
    return sorted(files), failures


def _logical(rel):
    # Slot identity: the tree the operator already sorted, minus the extension.
    return rel.rsplit(".", 1)[0] if "." in Path(rel).name else rel


def _split(value):
    return [part.strip() for part in SPLIT.split(value or "") if part.strip()]


def _read_manifest(path):
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ServiceError("FILE_LIMIT", "清单超过 10 MiB，请拆分后再试")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return _manifest_rows(csv.DictReader(handle, strict=True))
    except OSError:
        raise ServiceError("INVALID_INPUT", f"清单不可读：{path}") from None
    except (UnicodeDecodeError, csv.Error):
        raise ServiceError("INVALID_INPUT", "清单必须是有效的 UTF-8 CSV，请检查编码与引号") from None


def _manifest_rows(reader):
    fields = reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
    if len(set(fields)) != len(fields):
        raise ServiceError("INVALID_INPUT", "清单存在重复列，请先核对表头")
    unknown = set(fields) - set(COLUMNS)
    if unknown:
        raise ServiceError("INVALID_INPUT", f"清单含未知列：{'、'.join(sorted(unknown))}；允许 {', '.join(COLUMNS)}")
    if "path" not in fields:
        raise ServiceError("INVALID_INPUT", "清单缺少 path 列")
    rows = {}
    for number, row in enumerate(reader, start=2):
        if None in row:
            raise ServiceError("INVALID_INPUT", f"清单第 {number} 行列数超出表头，请核对逗号和引号")
        rel = (row.get("path") or "").strip().replace("\\", "/")
        if not rel:
            if not any((value or "").strip() for value in row.values()):
                continue
            raise ServiceError("INVALID_INPUT", f"清单第 {number} 行缺少 path")
        if PureWindowsPath(rel).anchor or any(part in ("", ".", "..") for part in rel.split("/")):
            raise ServiceError("INVALID_INPUT", f"清单第 {number} 行 path 须为导入目录内的相对路径")
        if rel in rows:
            raise ServiceError("INVALID_INPUT", f"清单第 {number} 行的 path 重复：{rel}")
        rows[rel] = {key: (row.get(key) or "").strip() for key in COLUMNS}
    return rows


def _write_manifest(path, folder, files, source):
    if path.exists():
        raise ServiceError("INVALID_INPUT", f"清单已存在，避免覆盖已填写的标签：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"path": _posix(folder, item), "logical": _logical(_posix(folder, item)), "source": source}
            for item in files if item.suffix.lower() in FORMATS]
    handle = io.StringIO(newline="")
    writer = csv.DictWriter(handle, fieldnames=COLUMNS)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in COLUMNS})
    try:
        atomic_create(path, handle.getvalue().encode("utf-8-sig"))
    except FileExistsError:
        raise ServiceError("INVALID_INPUT", "清单已存在，避免覆盖已填写的标签") from None
    return len(rows)


def _metadata(row, *, source, available, assume_today, today):
    meta = {"source": row.get("source") or source,
            "valid_to": row.get("valid_to") or None}
    for key in ("published_at", "available_at", "document_date", "available_date", "report_type", "report_period"):
        if row.get(key):
            meta[key] = row[key]
    for key in TAGS:
        meta[key] = _split(row.get(key, ""))
    if "published_at" in meta or "available_at" in meta:
        # Validate the paired timestamps and derive their calendar days in Knowledge.metadata.
        return meta, False
    available_date = meta.get("available_date") or available
    inferred = False
    if not available_date and meta.get("document_date"):
        # Dated today is a known wrong answer; dated as published is an honest guess.
        available_date, inferred = meta["document_date"], True
    if not available_date:
        if not assume_today:
            raise ServiceError("INVALID_INPUT",
                               "缺少可用日期：请填 available_date 或传 --available；确有当日可用依据时用 --assume-available-today")
        available_date, inferred = today, True
    meta["available_date"] = available_date
    return meta, inferred


def _existing(kb, owner, logical, fingerprint, metadata):
    def match_key(value):
        value = dict(value)
        value.pop("company_labels_from", None)
        value["companies"] = {company_key(name) for name in value.get("companies", ())}
        return value

    key = match_key(metadata)
    with kb.db() as con:
        for row in con.execute("SELECT id,status,metadata FROM documents WHERE owner=? AND logical=? AND hash=?",
                               (owner, logical, fingerprint)):
            if match_key(json.loads(row["metadata"])) == key:
                return row
    return None


def run(workspace, folder, *, principal="owner", manifest=None, write_manifest=None, source="本地导入",
        available=None, assume_available_today=False, dry_run=False, limit=None, recursive=True,
        progress=True, process=False):
    context = preview_workspace(workspace) if dry_run and not write_manifest else nullcontext(workspace)
    with context as target:
        result = _run(target, folder, principal=principal, manifest=manifest, write_manifest=write_manifest, source=source,
                      available=available, assume_available_today=assume_available_today, dry_run=dry_run, limit=limit,
                      recursive=recursive, progress=progress, process=process)
        if dry_run and not write_manifest:
            result["owner_is_preview"] = True
        return result


def _run(workspace, folder, *, principal, manifest, write_manifest, source,
         available, assume_available_today, dry_run, limit, recursive, progress, process):
    folder = Path(folder)
    if not folder.is_dir():
        raise ServiceError("INVALID_INPUT", "目录不存在或不是目录")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ServiceError("INVALID_INPUT", "--limit 须为正整数")
    today = utcnow().date().isoformat()
    pending, target = (Path(manifest).resolve() if manifest else None), (Path(write_manifest).resolve() if write_manifest else None)
    files, failures = _files(folder, recursive, {item for item in (pending, target) if item})

    if target:
        rows = _write_manifest(target, folder, files, source)
        return {"folder": str(folder), "manifest": str(target), "rows": rows, "failed": failures,
                "next": f"填写 {', '.join(COLUMNS[1:])} 后运行：knowledge-import {folder} --manifest {target} --dry-run"}

    rows = _read_manifest(pending) if pending else {}
    kb, owner = open_store(workspace, principal)
    summary = {"folder": str(folder), "manifest": str(pending) if pending else None,
               "principal": principal, "owner": owner, "dry_run": bool(dry_run), "scanned": len(files),
               "queued": [], "skipped": [], "failed": failures, "warnings": {"available_date_inferred": 0}}
    tell = (lambda text: print(text, file=sys.stderr)) if progress else (lambda text: None)
    root = folder.resolve(strict=True)
    seen, done = {problem["path"] for problem in failures}, 0

    for path in files:
        rel = _posix(folder, path)
        if pending and rel not in rows:
            summary["skipped"].append({"path": rel, "reason": "清单未登记；清单存在时以其为准"})
            continue
        if path.suffix.lower() not in FORMATS:
            summary["skipped"].append({"path": rel, "reason": f"不支持的格式，支持 {', '.join(FORMATS)}"})
            continue
        if limit is not None and done >= limit:
            summary["skipped"].append({"path": rel, "reason": f"超出 --limit {limit}"})
            continue
        seen.add(rel)
        try:
            if not path.resolve(strict=True).is_relative_to(root):
                raise ServiceError("INVALID_INPUT", "文件已移出导入目录，请重新核对")
            if not 1 <= path.stat().st_size <= MAX_BYTES:
                summary["skipped"].append({"path": rel, "reason": "空文件或超过 10 MiB"})
                continue
            done += 1
            tell(f"[{done}] {rel}")
            row = rows.get(rel, {})
            logical = row.get("logical") or _logical(rel)
            if len(logical) > 200 or len(path.name) > 200:
                raise ServiceError("INVALID_INPUT", "文件名或逻辑名称超过 200 字符，请缩短文件名或在清单里用 logical 列简写")
            meta, inferred = _metadata(row, source=source, available=available,
                                       assume_today=assume_available_today, today=today)
            meta = kb.metadata(meta)
            with path.open("rb") as handle:
                raw = handle.read(MAX_BYTES + 1)
            if not 1 <= len(raw) <= MAX_BYTES:
                raise ServiceError("FILE_LIMIT", "文件已改变，大小须为 1 字节至 10 MiB")
            fingerprint = hashlib.sha256(raw).hexdigest()
            found = _existing(kb, owner, logical, fingerprint, meta)
            if found:
                summary["skipped"].append({"path": rel, "reason": f"内容已存在（{found['status']}），未重复写入"})
                continue
            summary["warnings"]["available_date_inferred"] += int(inferred)
            if dry_run:
                summary["queued"].append({"path": rel, "logical": logical, "metadata": meta, "status": "planned"})
                continue
            item = kb.upload(owner, path.name, raw, meta, logical)
            summary["queued"].append({"path": rel, "logical": logical, "metadata": meta,
                                      "document_id": item["id"], "status": item["status"]})
        except ServiceError as exc:
            summary["failed"].append({"path": rel, "error": exc.message})
        except OSError as exc:
            summary["failed"].append({"path": rel, "error": f"读取失败：{exc.strerror or exc}"})

    for rel in rows:
        if rel not in seen and not any(item["path"] == rel for item in summary["skipped"]):
            summary["failed"].append({"path": rel, "error": "清单登记但文件不存在"})

    if process and not dry_run and summary["queued"]:
        from .worker import run as run_worker
        summary["worker"] = {"exit": run_worker(workspace, once=True)}
    summary["totals"] = {"queued": len(summary["queued"]), "skipped": len(summary["skipped"]),
                         "failed": len(summary["failed"])}
    if not env("KB_KEY") and not dry_run:
        summary["note"] = (f"本次写入 owner {owner}；若控制台看不到资料，请用 {env_key('KB_KEY')}=<控制台密钥> 重新导入，"
                           "或用同一 config 的 principal")
    return summary
