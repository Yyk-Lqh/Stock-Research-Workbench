"""Workspace-local declarative exporters from local JSON or public GitHub repositories."""
from __future__ import annotations

import base64
import binascii
import re
import sqlite3
from contextlib import closing, contextmanager, nullcontext
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..agent_service.contracts import ServiceError, decode
from ..core import digest
from ..naming import PROJECT_NAME
from . import registry
from .builtin.export import DeclarativeExporter
from .contract import PLUGIN_ID, PluginManifest, validate_manifest
from .errors import PluginError, PluginIncompatible, PluginNotFound
from .export_guard import publish

MANIFEST_NAME = "stock-predict-mailer-plugin.json"
MAX_MANIFEST_BYTES = 8192
_REPOSITORY = re.compile(
    r"https://github\.com/([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9_.-]{1,100})/?", re.IGNORECASE | re.ASCII
)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _download(repository: str) -> bytes:
    request = Request(
        f"https://api.github.com/repos/{repository}/contents/{MANIFEST_NAME}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": PROJECT_NAME},
    )
    max_response = MAX_MANIFEST_BYTES * 3
    try:
        with build_opener(_NoRedirect()).open(request, timeout=8) as response:
            body = decode(response.read(max_response + 1), max_bytes=max_response)
        if (not isinstance(body, dict) or body.get("type") != "file" or body.get("encoding") != "base64"
                or type(body.get("size")) is not int or not 0 <= body["size"] <= MAX_MANIFEST_BYTES):
            raise PluginIncompatible("GitHub 仓库根目录需要一个不超过 8 KiB 的插件声明文件")
        raw = base64.b64decode(body.get("content", "").replace("\n", ""), validate=True)
        if len(raw) != body["size"]:
            raise PluginIncompatible("GitHub 返回的插件声明大小不一致")
        return raw
    except HTTPError as exc:
        try:
            if exc.code == 404:
                raise PluginNotFound(f"公开仓库默认分支的根目录中找不到 {MANIFEST_NAME}") from None
            if exc.code in (403, 429):
                raise ServiceError("GITHUB_UNAVAILABLE", "GitHub 拒绝了请求或已达到请求额度，请稍后重试") from None
            raise ServiceError("GITHUB_UNAVAILABLE", f"GitHub 获取失败（HTTP {exc.code}）") from None
        finally:
            exc.close()
    except (URLError, OSError, HTTPException):
        raise ServiceError("GITHUB_UNAVAILABLE", "无法连接 GitHub，请检查网络后重试") from None
    except (AttributeError, TypeError, ValueError, binascii.Error):
        raise PluginIncompatible("GitHub 返回了无效的插件声明") from None


def _parse(raw: bytes) -> DeclarativeExporter:
    body = decode(raw, max_bytes=MAX_MANIFEST_BYTES)
    if not isinstance(body, dict) or set(body) != {"id", "kind", "label", "api_version", "export"}:
        raise PluginIncompatible("插件声明需要且仅接受 id、kind、label、api_version 和 export")
    plugin_id, settings = body["id"], body["export"]
    if not isinstance(plugin_id, str) or len(plugin_id) > 64 or not PLUGIN_ID.fullmatch(plugin_id):
        raise PluginIncompatible("插件 id 须为不超过 64 字符的小写下划线标识符")
    if body["kind"] != "exporter" or not isinstance(settings, dict):
        raise PluginIncompatible("声明式插件当前支持 exporter 类型")
    fmt = settings.get("format")
    if fmt == "csv":
        if (set(settings) - {"format", "delimiter", "bom"} or settings.get("delimiter", ",") not in (",", "\t", ";")
                or type(settings.get("bom", False)) is not bool):
            raise PluginIncompatible("CSV 导出仅支持逗号、制表符或分号分隔，以及可选的 UTF-8 BOM")
    elif fmt == "json":
        if (set(settings) - {"format", "indent"} or type(settings.get("indent", 0)) is not int
                or settings.get("indent", 0) not in range(5)):
            raise PluginIncompatible("JSON 数组导出的缩进须为 0 到 4")
    else:
        raise PluginIncompatible("声明式导出格式须为 csv 或 json")
    manifest = validate_manifest(PluginManifest(
        id=plugin_id, kind="exporter", label=body["label"], capabilities=(fmt,), api_version=body["api_version"],
    ))
    if re.search(r"[\x00-\x1f\ud800-\udfff]", manifest.label):
        raise PluginIncompatible("插件显示名包含无效字符")
    if any(adapter.manifest.id == plugin_id for kind in registry.KINDS for adapter in registry.select(kind)):
        raise PluginIncompatible(f"插件 id 已由内置插件使用：{plugin_id}")
    return DeclarativeExporter(manifest, settings)


def _stored(pid, raw):
    if not isinstance(raw, bytes):
        raise PluginIncompatible("已安装的插件声明无法读取")
    plugin = _parse(raw)
    if plugin.manifest.id != pid:
        raise PluginIncompatible("已安装的插件标识与声明不一致，请核对插件库")
    return plugin


def _database(root: Path) -> Path:
    return Path(root) / "github-plugins.sqlite3"


@contextmanager
def _open(path: Path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS plugins (
            id TEXT PRIMARY KEY, repository TEXT NOT NULL, manifest BLOB NOT NULL
        )""")
        yield db


def install(root: Path, url: str) -> dict:
    match = _REPOSITORY.fullmatch(url.strip()) if isinstance(url, str) and len(url) <= 256 else None
    if not match or match[2] in (".", "..") or len(match[1]) > 39:
        raise ServiceError("INVALID_INPUT", "请输入公开 GitHub 仓库地址，例如 https://github.com/owner/repo")
    repository = f"{match[1]}/{match[2]}".lower()
    raw = _download(repository)
    plugin = _parse(raw)
    with _open(_database(root)) as db:
        db.execute("INSERT OR IGNORE INTO plugins VALUES (?, ?, ?)", (plugin.manifest.id, repository, raw))
        saved = db.execute("SELECT repository, manifest FROM plugins WHERE id = ?", (plugin.manifest.id,)).fetchone()
        if saved != (repository, raw):
            raise PluginError(f"插件 id 已存在：{plugin.manifest.id}。请在插件管理中检查更新")
        return _row(plugin, repository, raw, *_state(db, plugin.manifest.id))


def _has_state(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='plugin_state'").fetchone()


def _state(db, pid):
    if _has_state(db):
        state = db.execute("SELECT enabled,previous FROM plugin_state WHERE id=?", (pid,)).fetchone()
        if state:
            return state
    return True, None


def _snapshot(db, pid):
    record = db.execute("SELECT repository,manifest FROM plugins WHERE id=?", (pid,)).fetchone()
    return (*record, *_state(db, pid)) if record else ("", None, True, None)


def _export_impact(before, after, enabled, target):
    """Compare the writer options actually used, independent of manifest whitespace and label edits."""
    if before is None:
        return {"level": "install", "changes": []}
    if enabled != target:
        return {"level": "enable" if target else "disable", "changes": []}
    old, new = DeclarativeExporter.effective(before), DeclarativeExporter.effective(after)
    fields = ["format"] if old["format"] != new["format"] else old.keys()
    changes = [{"field": key, "before": old[key], "after": new[key]} for key in fields if old[key] != new[key]]
    level = "unchanged"
    if changes:
        level = "layout" if all(item["field"] == "indent" for item in changes) else "reader"
    return {"level": level, "changes": changes}


def change(root: Path, body: dict, *, apply: bool) -> dict:
    """Validate before locking, then compare both the preview and the database snapshot."""
    action = body.get("action")
    local = action == "local"
    fields = {"action", "manifest" if local else "id"}
    if apply:
        fields.add("expected")
    if set(body) != fields or action not in ("local", "update", "rollback", "enable", "disable"):
        raise ServiceError("INVALID_INPUT", "插件操作或参数无效")
    if local:
        if not isinstance(body["manifest"], str) or len(body["manifest"]) > MAX_MANIFEST_BYTES:
            raise PluginIncompatible("请提供 8 KiB 以内的 JSON 插件声明文本")
        try:
            raw = body["manifest"].encode("utf-8")
        except UnicodeEncodeError:
            raise PluginIncompatible("插件声明须为 UTF-8 文本") from None
        plugin = _parse(raw)
        pid = plugin.manifest.id
    else:
        pid = body["id"]
        if not isinstance(pid, str) or len(pid) > 64 or not PLUGIN_ID.fullmatch(pid):
            raise ServiceError("INVALID_INPUT", "插件标识无效")

    path = _database(root)
    snapshot = ("", None, True, None)
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            snapshot = _snapshot(db, pid)
    repository, current, enabled, previous = snapshot
    active = _stored(pid, current) if current is not None else None
    if local and repository:
        raise PluginIncompatible("本地清单不能覆盖 GitHub 来源的插件")
    if not local:
        if not current:
            raise PluginNotFound("插件已移除，请刷新后重试")
        raw = current
        if action == "update":
            if not repository or not _REPOSITORY.fullmatch("https://github.com/" + repository):
                raise PluginIncompatible("本地插件请通过重新选择声明文件检查更新")
            raw = _download(repository)
        elif action == "rollback":
            if not previous:
                raise PluginError("没有可回退的版本")
            raw = previous
        plugin = active if raw == current else _stored(pid, raw)
    target = action == "enable" if action in ("enable", "disable") else bool(enabled)
    expected = {"repository": repository, "current": digest(current) if current else None, "candidate": digest(raw),
                "enabled": bool(enabled), "action": action, "previous": digest(previous) if previous else None}
    changed = raw != current or target != bool(enabled)
    result = {"expected": expected, "changed": changed, "id": pid, "label": plugin.manifest.label, "enabled": target,
              "before": active.settings if active else None, "after": plugin.settings}
    result["impact"] = _export_impact(result["before"], result["after"], enabled, target)
    if not apply:
        return result
    if body["expected"] != expected:
        raise PluginError("插件或候选版本已变化，请重新预检")
    with _open(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if _snapshot(db, pid) != snapshot:
            raise PluginError("插件状态已变化，请重新预检")
        if changed:
            db.execute("CREATE TABLE IF NOT EXISTS plugin_state (id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, previous BLOB)")
            db.execute("INSERT INTO plugins VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET manifest=excluded.manifest",
                       (pid, repository, raw))
            backup = None if action == "rollback" else current if current != raw else previous
            db.execute("INSERT OR REPLACE INTO plugin_state VALUES (?,?,?)", (pid, target, backup))
    return result


def remove(root: Path, plugin_id: str) -> None:
    path = _database(root)
    if path.is_file():
        with _open(path) as db:
            if db.execute("DELETE FROM plugins WHERE id = ?", (plugin_id,)).rowcount:
                if _has_state(db):
                    db.execute("DELETE FROM plugin_state WHERE id=?", (plugin_id,))
                return
    raise PluginNotFound(f"未添加的声明式插件：{plugin_id}")


def _source(repository):
    return {"source": "github", "github_url": f"https://github.com/{repository}"} if repository else {"source": "local"}


def _row(plugin: DeclarativeExporter, repository: str, raw: bytes, enabled=True, previous=None) -> dict:
    manifest = plugin.manifest
    return {"id": manifest.id, "kind": manifest.kind, "label": manifest.label,
            "capabilities": list(manifest.capabilities), "requires": [], "extra": "", "available": bool(enabled),
            "api_version": manifest.api_version, **_source(repository), "workflow_nodes": [],
            "permission": "通过 dataset-export 写入指定快照文件", "problems": [] if enabled else ["插件已停用"],
            "manifest_sha256": digest(raw), "previous_sha256": digest(previous) if previous else None}


def describe(root: Path) -> list[dict]:
    path = _database(root)
    if not path.is_file():
        return []
    with _open(path) as db:
        if _has_state(db):
            records = db.execute("""SELECT id,repository,manifest,coalesce(enabled,1),previous
                                    FROM plugins LEFT JOIN plugin_state USING(id) ORDER BY id""").fetchall()
        else:
            records = db.execute("SELECT id,repository,manifest,1,NULL FROM plugins ORDER BY id").fetchall()
    result = []
    for pid, repository, raw, enabled, previous in records:
        try:
            result.append(_row(_stored(pid, raw), repository, raw, enabled, previous))
        except (PluginError, ServiceError):
            # One broken entry must not hide healthy plugins or borrow another one's identity.
            result.append({"id": pid, "kind": "exporter", "label": "插件声明异常", "capabilities": [],
                           "requires": [], "extra": "", "available": False, "source": "github" if repository else "local",
                           "api_version": None, "workflow_nodes": [], "permission": "不可导出",
                           "problems": ["插件声明校验失败，请核对插件库"],
                           "manifest_sha256": digest(raw) if isinstance(raw, bytes) else None, "previous_sha256": None})
    return result


def export(root: Path, plugin_id: str, rows: list[dict], output: Path, *, authorize=nullcontext) -> dict:
    path = _database(root)
    if path.is_file():
        with _open(path) as db:
            db.execute("BEGIN")
            snapshot = _snapshot(db, plugin_id)
            repository, raw, enabled, _ = snapshot
        if raw:
            if not enabled:
                raise PluginError("插件已停用，请在插件管理中启用后再导出")

            @contextmanager
            def verify():
                with authorize(), closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    if _snapshot(db, plugin_id) != snapshot:
                        raise PluginError("准备期间导出插件已变化，请核对插件状态与版本")
                    yield

            result = publish(_stored(plugin_id, raw), rows, output, root, verify)
            return {**result, "plugin_id": plugin_id, **_source(repository),
                    "manifest_sha256": digest(raw)}
    raise PluginNotFound(f"未添加的声明式插件：{plugin_id}")
