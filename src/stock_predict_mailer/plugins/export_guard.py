"""Publish only complete exports after rechecking ownership and the active plugin."""
import os
import re
import sqlite3
import stat
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from ..agent_service.contracts import ServiceError
from .errors import PluginError

INTERNAL = {"snapshots", "forecasts", "private-knowledge", "agent-outbox", "jobs", "models", "reports",
            "artifacts", "backups", ".runtime", "control-development.key", ".control-development.key",
            "market.json", "pipeline.lock"}
DATABASE = re.compile(r".*\.(?:sqlite3?|db)(?:-wal|-shm|-journal)?")


def _stamp(target):
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise PluginError("导出目标不能是目录、特殊文件或链接")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _destination(path, root):
    if os.name == "nt" and (path.name.endswith((".", " ")) or ":" in path.name):
        raise PluginError("导出目标文件名无效")
    target = path.parent.resolve() / path.name
    workspace = Path(root).resolve()
    if target.is_relative_to(workspace):
        parts = target.relative_to(workspace).parts
        if not parts or parts[0].casefold() in INTERNAL or any(DATABASE.fullmatch(p.casefold()) for p in parts):
            raise PluginError("请将导出文件保存到工作区数据库、配置和历史档案之外")
    return target


def publish(writer, rows, path, root, authorize):
    """Keep serialization and fsync outside the brief final authorization lock."""
    target = _destination(path, root)
    before = _stamp(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".pending-export-") as folder:
        staged = Path(folder, "dataset")
        result = writer.export(rows, staged)
        with staged.open("r+b") as stream:
            os.fsync(stream.fileno())
        with authorize():
            if _stamp(target) != before:
                raise PluginError("准备期间导出目标已有更改，请核对文件后重试")
            if before is not None:
                os.replace(staged, target)
            elif os.name == "nt":
                os.rename(staged, target)
            else:
                os.link(staged, target)
    return {**result, "path": str(path)}


@contextmanager
def _owned(cfg, snapshot, *, publish=False):
    # Exporting one's own data is separate from authorizing training or replay.
    path = cfg.workspace / "state.sqlite3"
    denied = ServiceError("PERMISSION_DENIED", "当前身份没有此快照的归属记录，无法导出")
    if not path.is_file():
        raise denied
    uri = path.resolve().as_uri() + ("?mode=rw" if publish else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True)) as con, con:
        con.execute("BEGIN IMMEDIATE" if publish else "BEGIN")
        if (not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dataset_authorizations'").fetchone()
                or not con.execute("SELECT 1 FROM dataset_authorizations WHERE snapshot_id=? AND owner=?",
                                   (snapshot, cfg.principal)).fetchone()):
            raise denied
        yield


def export_snapshot(cfg, args):
    from ..marketdata import UpdateError, _verified_snapshot
    from . import github, registry

    snapshot, output = args.snapshot_id, args.output
    try:
        if not re.fullmatch("[a-f0-9]{64}", snapshot):
            raise PluginError("快照标识无效")
        if _destination(output, cfg.workspace) == args.config.resolve():
            raise PluginError("导出目标不能覆盖当前配置")
        with _owned(cfg, snapshot):
            manifest, rows = _verified_snapshot(cfg, snapshot)

        def authorize():
            return _owned(cfg, snapshot, publish=True)

        if args.plugin:
            result = github.export(args.plugin_workspace or cfg.workspace, args.plugin, rows, output, authorize=authorize)
        else:
            result = publish(registry.exporter(args.format), rows, output, cfg.workspace, authorize)
        return {**result, "snapshot_id": snapshot, "synthetic": manifest["synthetic"]}
    except UpdateError as exc:
        raise PluginError(exc.message) from None
    except (AttributeError, KeyError, OSError, sqlite3.Error, TypeError, ValueError):
        raise PluginError("快照或导出文件不可用，请检查快照清单、插件状态与输出路径") from None
