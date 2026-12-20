"""Readable escaped HTML and plain text from the same structured result.

The formatters themselves live in ``plugins/builtin/report.py``; this module keeps
the public entry points and the write path, so callers, frozen mail bodies and
tests keep the same bytes. Each saved report also records which renderers and
which module versions produced it — a report is a frozen artifact, and the rest
of this project already hashes whatever it freezes.
"""
from __future__ import annotations

import json
import re

from .. import __version__
from ..core import atomic_create, digest
from .analysis import identity
from .contracts import ServiceError
from .input_evidence import persist


def render_with_provenance(analysis, timezone="Asia/Shanghai", *, charts="inline"):
    """Both formats plus the declared renderers behind them."""
    from ..plugins.registry import API_VERSION, identity, resolve

    view = {"analysis": analysis, "timezone": timezone, "charts": charts}
    text_plugin = resolve("report_text", kind="report_renderer")
    page = analysis.get("report_renderer", "report_html") if charts == "inline" else "report_html"
    html_plugin = resolve(page, kind="report_renderer")
    text = text_plugin.render(view).decode("utf-8")
    html = html_plugin.render(view).decode("utf-8")
    provenance = {"plugin_api_version": API_VERSION, "release": __version__,
                  "renderers": [{"format": "text", **identity(text_plugin.manifest.id)},
                                {"format": "html", **identity(html_plugin.manifest.id)}]}
    return text, html, provenance


def render(analysis, timezone="Asia/Shanghai", *, charts="inline"):
    """Both formats come from the declared renderers; neither owns the content."""
    text, html, _ = render_with_provenance(analysis, timezone, charts=charts)
    return text, html


def _folder(workspace, analysis_id, variant=None):
    if not isinstance(analysis_id, str) or not re.fullmatch(r"[\w-]+", analysis_id):
        raise ValueError
    folder = workspace.resolve() / "analysis" / analysis_id
    if variant is not None:
        if not isinstance(variant, str) or not re.fullmatch(r"[0-9a-f]{64}", variant):
            raise ValueError
        folder = folder / "versions" / variant
    if folder.resolve() != folder:
        raise ValueError
    return folder


def _publish(folder, files):
    folder.mkdir(parents=True, exist_ok=True)
    # Claim this revision with its manifest first. Equal concurrent writes share
    # files, different revisions never overwrite a previously served artifact.
    for name, content in files.items():
        path = folder / name
        try:
            atomic_create(path, content)
        except FileExistsError:
            if (path.resolve() != path or not path.is_file() or path.stat().st_size != len(content)
                    or path.read_bytes() != content):
                return False
    return True


def save_report(workspace, analysis, timezone="Asia/Shanghai", *, receipt=None):
    if "input_evidence" in analysis:
        persist(workspace, analysis["input_evidence"])
    text, html, provenance = render_with_provenance(analysis, timezone)
    page, plain = html.encode(), text.encode()
    stamps = {"report_sha256": digest(page), "report_text_sha256": digest(plain),
              "report_bytes": len(page), "report_text_bytes": len(plain)}
    manifest = {**provenance, **stamps}
    files = {"renderers.json": json.dumps(manifest, ensure_ascii=False, indent=2).encode(),
             "analysis.json": json.dumps(analysis, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode(),
             "report.txt": plain, "report.html": page}
    try:
        folder = _folder(workspace, analysis["analysis_id"])
        if not _publish(folder, files):
            stamps["report_variant"] = digest(files["renderers.json"])
            folder = _folder(workspace, analysis["analysis_id"], stamps["report_variant"])
            if not _publish(folder, files):
                raise ValueError
    except (OSError, RuntimeError, ValueError):
        raise ServiceError("REPORT_SAVE_FAILED", "无法安全保存报告，请检查工作区或原件完整性") from None
    if receipt is not None:
        receipt.update(stamps, report_path=str(folder / "report.html"))
    return folder


def saved_report(workspace, result, *, plain=False):
    """Never open a path supplied by a task. Only old tasks may be reconstructed."""
    analysis = result["analysis"]
    if "report_sha256" not in result:
        return render(analysis)[0 if plain else 1].encode(), "reconstructed"
    try:
        aid = identity({k: v for k, v in analysis.items() if k != "analysis_id"})
        if aid != analysis["analysis_id"]:
            raise ValueError
        folder = _folder(workspace, aid, result.get("report_variant"))
        key, name = ("report_text", "report.txt") if plain else ("report", "report.html")
        path = folder / name
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size != result[key + "_bytes"]:
            raise ValueError
        body = path.read_bytes()
        if digest(body) != result[key + "_sha256"]:
            raise ValueError
        return body, "original"
    except (KeyError, OSError, RuntimeError, TypeError, ValueError):
        raise ServiceError("NOT_READY", "原始报告缺失或校验未通过，请检查工作区中的原件") from None
