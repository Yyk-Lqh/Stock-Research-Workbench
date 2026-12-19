"""Opt-in, as-of closing prices for an ordinary analysis round."""
from __future__ import annotations

import asyncio
import re
from time import monotonic

from ..agent_service.charts import chart_data
from ..agent_service.contracts import ServiceError, context, instant
from ..plugins import registry
from ..plugins.errors import PluginError
from . import workflow_stock
from .finance_tools import price_points
from .market_feed import TIMEOUT_SECONDS, _settings, _sources
from .market_quality import for_prediction, receipt_source

TOOL = "stock:market_context"
LABEL = "沪深收盘行情"
ENTRY = {
    "id": TOOL, "kind": "builtin", "name": LABEL, "source": "工作区行情源",
    "description": "观测价格不足时，查询本轮沪深标的已经收盘的日线。",
    "tags": ["金融股票", "行情分析", "内置工具"],
    "parameters": [{"name": "subject", "type": "string", "required": True}],
    "result": "截至预测生成时点的最多 20 个未复权收盘价、来源与截至日期",
    "requirements": "通用分析 · 填写沪深代码并授权本轮查询",
    "general_only": True,
}
SYMBOL = re.compile(workflow_stock.DEFINITION["parameters"]["properties"]["symbol"]["pattern"])
CURRENCIES = {"CNY", "RMB", "人民币", "元"}


def _symbol(value):
    if not isinstance(value, str) or not SYMBOL.fullmatch(value):
        return None
    return re.sub(r"^([0-9]{6})\.(sh|sz)$", r"\2\1", value.lower())


def authorized_symbol(request):
    read = _symbol(request["prediction"]["subject"])
    if request.get("_expert", {}).get("id", "general") != "general" or not read or read != _symbol(request.get("market_subject")):
        raise ServiceError("TOOL_UNAVAILABLE", "沪深收盘行情需要通用分析、有效的沪深代码和与本轮标的匹配的查询授权")
    return read


def enabled(store):
    return _settings(store.root)[2]


def configuration(root):
    """Report declared capabilities without fetching quotes or disclosing arbitrary config values."""
    sources = []
    try:
        _, refresh, active, raw = _settings(root, strict=True)
        chain = _sources(raw) or registry.DEFAULT_MARKET_SOURCES
    except ValueError:
        return {"enabled": None, "refresh_seconds": None, "sources": [], "reason": "行情来源配置无效"}, ()
    for key in chain:
        try:
            manifest = registry.resolve(key, "market_source").manifest
        except PluginError:
            sources.append({"label": "来源不可用", "quotes": False, "bars": False})
        else:
            sources.append({"label": manifest.label, "quotes": "quotes" in manifest.capabilities,
                            "bars": "bars" in manifest.capabilities})
    reason = ("工作区行情已停用" if not active else
              "当前来源不支持历史收盘价" if not any(s["bars"] for s in sources) else "")
    return {"enabled": active, "refresh_seconds": refresh, "sources": sources, "reason": reason}, chain


def _observed(request, raw, series, cutoff):
    points = workflow_stock.close_points(raw["closes"])
    points = [point for point in points if instant(point["at"]) <= cutoff][-20:]
    if len(points) < 2:
        return None
    source = receipt_source(raw)
    unit = series["unit"] if series else "CNY"
    observed = {"observed": {"source": source, "points": points}}
    merged = chart_data({"unit": unit, "series": {**(series or {}).get("series", {}), **observed}}, request["prediction"])
    return merged, merged["series"]["observed"]["points"]


async def prefetch(engine, request, facts, series, budget, notes, receipts):
    from .analysis_tools import record_dispatch, require_current

    def finish(status, **fields):
        item = {"binding": TOOL, "status": status, **fields}
        receipts[TOOL] = item
        budget.progress.emit("tool_receipt", step="tools", label=LABEL, **item)
        return series

    cutoff = instant(request["prediction"]["generated_at"])
    existing = price_points(series, cutoff)
    if len(existing) >= 2:
        return finish("not_called", code="MARKET_OBSERVED_AVAILABLE",
                      source=series["series"]["observed"]["source"], as_of=existing[-1]["at"])
    try:
        symbol = authorized_symbol(request)
        if series and series["unit"].upper() not in CURRENCIES:
            raise ServiceError("MARKET_UNIT_MISMATCH", "本轮价格序列的单位与人民币行情不兼容")
        with budget.progress.tool("tools", LABEL, tool=TOOL, transport="market") as counts:
            with engine.store.lock:
                approved = require_current(engine.store, request, TOOL)
                budget.check()
                record_dispatch(budget.progress, request, TOOL, "tools")
            timeout = min(TIMEOUT_SECONDS, max(0, budget.deadline - monotonic()))

            def recheck():
                budget.check()
                return require_current(engine.store, request, TOOL)

            try:
                raw = await asyncio.to_thread(workflow_stock.daily_bars, engine.store.root, symbol, timeout,
                                              as_of=cutoff, approved_sources=approved, recheck=recheck)
            except ValueError:
                raise ServiceError("MARKET_CONFIG", "工作区行情源配置无效") from None
            budget.check()
            require_current(engine.store, request, TOOL)
            if raw["status"] == "ok":
                raw = for_prediction(raw, request["prediction"])
            workflow_stock.record_market(budget.progress, "tools", symbol, raw)
            observed = _observed(request, raw, series, cutoff) if raw["status"] == "ok" else None
            if observed:
                merged, points = observed
                last = points[-1]
                source = merged["series"]["observed"]["source"]
                if warning := raw.get("warning"):
                    notes.append(f"{warning}：日线过期或缺少完整声明，仅供合成图表和区间计算，未加入本轮收盘价事实。")
                    counts.update(fact_count=0, point_count=len(points))
                    request["_market_context_synthetic"] = True
                    finish("returned", source=source, as_of=last["at"], synthetic=True, code=warning)
                    return merged
                result = context({"schema_version": "1", "context_id": TOOL, "subject": request["prediction"]["subject"],
                                  "facts": [{"id": TOOL + ":close", "name": "预测时点前最近可用的不复权收盘价",
                                             "value": last["value"], "unit": merged["unit"],
                                             "source": f"{source[:150]} · {last['at'][:10]}", "observed_at": last["at"],
                                             "available_at": raw["available_at"]}]}, request["prediction"]["subject"])
                incoming, = result["facts"]
                if incoming["id"] in {fact["id"] for fact in facts}:
                    raise ServiceError("INVALID_TOOL_DATA", "收盘行情事实标识与本轮既有事实重复")
                counts.update(fact_count=1, point_count=len(points))
                facts.append(incoming)
                synthetic = raw["synthetic"]
                request["_market_context_synthetic"] = synthetic
                finish("returned", source=source, as_of=last["at"], synthetic=synthetic, evidence_ids=[incoming["id"]])
                return merged
            counts.update(fact_count=0, point_count=0)
    except ServiceError as exc:
        if exc.code in ("CANCELLED", "TASK_TIMEOUT"):
            raise
        notes.append(f"{exc.code}：{exc.message}，本轮使用已有资料。")
        return finish("failed", code=exc.code)
    notes.append("MARKET_NO_DATA：预测时点前可用的收盘行情不足，本轮使用已有资料。")
    return finish("empty", code="MARKET_NO_DATA")
