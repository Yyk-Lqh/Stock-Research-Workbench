"""Built-in stock question workflow and its bounded read-only market tool."""
import asyncio
import re
from datetime import date, datetime, timedelta, timezone
from time import monotonic

from ..agent_service.analysis import identity
from ..agent_service.charts import chart_svg
from ..agent_service.contracts import ServiceError, instant
from ..plugins import registry
from ..plugins.builtin.eastmoney import EastmoneyError
from ..plugins.builtin.market import TencentError
from ..plugins.errors import PluginError
from .market_feed import SHANGHAI, TIMEOUT_SECONDS, MarketError, _settings, _sources
from .market_quality import QualityError, for_prediction, project
from .mcp_layer import validate_data
from .personal_watchlist import canonical_symbol

FLOW_ID = "stock-qa"
TOOL = "stock:daily_bars"
TOOL_NAME = "行情插件 · 沪深日线"
DEFINITION = {
    "description": "Fetch up to 20 recent daily closes for one mainland China symbol. Supply a confirmed ticker such as 600519.SH. Set chart=true to show the observed closing prices as a chart when useful.",
    "parameters": {"type": "object", "properties": {
        "symbol": {"type": "string", "pattern": r"^(?:[sS][hHzZ][0-9]{6}|[0-9]{6}\.[sS][hHzZ])$"},
        "chart": {"type": "boolean"},
    }, "required": ["symbol"], "additionalProperties": False},
}


def definition():
    instruction = (
        "你是沪深股票问答助手，用中文简明回答。涉及具体标的的价格、涨跌或下一交易日走势时，先调用日线工具，"
        "确认证券代码和交易所，标的不明确时请用户补充。用户要求图或趋势需要可视化时，在工具参数中设置 chart=true。"
        "把历史走势与下一交易日的条件分析分开，注明数据来源和最后交易日。日线属于历史收盘数据。"
        "依据实际数据给出观察和可能情景，避免承诺涨跌、编造价格、日期、消息或预测概率。"
        "行情不可用时说明原因和分析限制。除非有可靠交易日信息，不把自然日当成交易日。"
    )
    nodes = [
        {"id": "question", "position": {"x": 36, "y": 160}, "data": {
            "type": "input", "label": "股票问题", "config": {"fields": []},
        }},
        {"id": "agent", "position": {"x": 315, "y": 160}, "data": {
            "type": "analysis", "label": "股票问答 Agent", "config": {
                "strategy": "react", "max_iterations": 4, "tools": [TOOL], "format": "text",
                "template": "{{question.message}}", "instruction": instruction,
            },
        }},
        {"id": "reply", "position": {"x": 594, "y": 160}, "data": {
            "type": "answer", "label": "股票问答", "config": {"template": "{{agent.text}}"},
        }},
    ]
    graph = {"version": 2, "nodes": nodes, "edges": [
        {"source": "question", "target": "agent"}, {"source": "agent", "target": "reply"},
    ]}
    version = identity(graph)
    return {"id": FLOW_ID, "mode": "custom", "builtin": True, "name": "股票问答 Agent", "revision": version, "graph_version": version,
            "description": "查询沪深股票日线，回答走势问题，并按需生成收盘走势图。", "graph": graph,
            "start": "question", "fields": [], "inputs": {}}


def close_points(closes):
    return [{"at": instant(day + "T15:00:00+08:00").isoformat(), "value": value} for day, value in closes]


def _chain(root):
    _, _, enabled, raw = _settings(root, strict=True)
    return (_sources(raw) or registry.DEFAULT_MARKET_SOURCES) if enabled else ()


def _basis(plugin_id, capability):
    if capability == "bars" and plugin_id in ("market_tencent", "market_eastmoney"):
        return "none"
    if capability == "candles" and plugin_id == "market_eastmoney":
        return "qfq"
    # Tencent may return unadjusted day rows even for a qfq request.
    return "unknown"


def daily_bars(root, symbol, timeout, *, as_of=None, approved_sources=None, through=None, recheck=None):
    """Bound observed sessions by through and information availability by as_of."""
    if through is not None and (as_of is None or type(through) is not date):
        raise ValueError("指定最后观测日须同时提供截止时间，观测日须为日期")
    sources = _chain(root)
    if not sources:
        return {"status": "unavailable", "reason": "工作区已停用行情"}
    ticker = canonical_symbol(symbol)
    if ticker is None or not ticker.endswith((".SH", ".SZ")):
        return {"status": "invalid_symbol", "reason": "请提供有效的沪深股票代码，例如 600519.SH"}
    symbol = ticker[-2:].lower() + ticker[:6]
    deadline = monotonic() + timeout
    now = datetime.now(SHANGHAI)
    if as_of is not None:
        if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
            raise ValueError("行情截止时间必须含时区")
        now = min(now, as_of.astimezone(SHANGHAI))
    capability = "bars" if as_of is not None else "candles"
    last_closed = now.date() if now.hour >= 15 else now.date() - timedelta(days=1)
    if through is not None:
        last_closed = min(last_closed, through)
    start = date.fromordinal(max(1, last_closed.toordinal() - 59))
    if approved_sources is not None and sources != approved_sources:
        raise ServiceError("PERMISSION_DENIED", "行情来源已变更，请重新授权")
    failures, quality = [], {}
    for index, plugin_id in enumerate(sources):
        if index and _chain(root) != sources:
            raise ServiceError("PERMISSION_DENIED", "行情来源已变更，请重新授权")
        # The owner can uninstall or replace a tool while a failed primary is
        # still in flight. The workspace's configured chain need not change.
        if recheck is not None and recheck() != sources:
            raise ServiceError("PERMISSION_DENIED", "行情授权已变化，请重新核对来源")
        remaining = deadline - monotonic()
        if remaining <= 0:
            failures.append("timeout")
            break
        try:
            adapter = registry.resolve(plugin_id, "market_source")
            if capability not in adapter.manifest.capabilities:
                failures.append("capability_unavailable")
                continue
            # A later corporate action can change today's forward-adjusted history.
            rows = (adapter.bars(symbol, start, last_closed, remaining)
                    if capability == "bars" else adapter.candles(symbol, remaining))
            collected_at = datetime.now(timezone.utc).isoformat()
            result = project(rows, ticker, now, last_closed, historical=as_of is not None,
                             default_adjustment=_basis(plugin_id, capability))
        except QualityError as exc:
            failures.append(str(exc))
            continue
        except (PluginError, MarketError, TencentError, EastmoneyError, OSError, ValueError, TypeError, KeyError, OverflowError):
            failures.append("provider_error")
            continue
        quality = result["quality"]
        if result["status"] == "ok":
            if _chain(root) != sources:
                raise ServiceError("PERMISSION_DENIED", "行情来源已变更，请重新授权")
            quality["fallback_reasons"] = failures
            return {**result, "source": adapter.manifest.label, "source_id": plugin_id,
                    "collected_at": collected_at, "fallback": index > 0}
        failures.append("insufficient_data")
    return {"status": "unavailable", "reason": "所配置的行情源未返回足够的可用日线",
            "quality": {"issues": [], **quality, "fallback_reasons": failures}}


def record_market(progress, step, symbol, result):
    """Only source declarations and aggregate checks belong in the event log."""
    fields = ("status", "source", "as_of", "reason", "basis", "data_kind", "fallback", "synthetic",
              "unit", "adjustment", "observed_at", "available_at", "collected_at", "quality", "warning")
    observation = {field: result[field] for field in fields if field in result}
    observation["symbol"] = result.get("symbol") or canonical_symbol(symbol)
    label = " · ".join(observation[field] for field in ("symbol", "source", "as_of") if observation.get(field))
    progress.emit("market_observation", step=step, label=label, **observation)
    return observation


async def execute(root, arguments, budget, key, *, on_dispatch=None, on_return=None, as_of=None, prediction=None):
    with budget.progress.tool(key, TOOL_NAME, tool=TOOL, transport="market") as counts:
        try:
            validate_data(DEFINITION["parameters"], arguments)
        except ServiceError as exc:
            if exc.code != "INVALID_TOOL_DATA":
                raise
            return {"status": "invalid_symbol", "reason": "请提供有效的沪深股票代码，例如 600519.SH"}
        ticker = arguments["symbol"].lower()
        symbol = re.sub(r"^([0-9]{6})\.(sh|sz)$", r"\2\1", ticker)
        timeout = min(TIMEOUT_SECONDS, max(0, budget.deadline - monotonic()))
        clock = {"as_of": as_of} if as_of is not None else {}
        if on_dispatch is not None:
            clock["approved_sources"] = on_dispatch()
            if on_return is not None:
                def recheck():
                    budget.check()
                    return on_return()

                clock["recheck"] = recheck
        try:
            result = await asyncio.to_thread(daily_bars, root, symbol, timeout, **clock)
        except ValueError:
            result = {"status": "unavailable", "reason": "工作区行情源配置无效"}
        budget.check()
        if on_return is not None:
            on_return()
        if prediction is not None and result["status"] == "ok":
            result = for_prediction(result, prediction)
        counts.update(argument_count=len(arguments), point_count=len(result.get("closes", ())))
        metadata = record_market(budget.progress, key, symbol, result)
        if prediction is not None:
            result = {**result, "market": metadata}
        if result["status"] == "ok" and arguments.get("chart"):
            title = f"{result['symbol']} · 日线收盘价"
            caption = f"历史收盘数据 · {result['source']} · 截至 {result['as_of']}"
            if result.get("basis"):
                caption += " · " + result["basis"]
            if result.get("fallback"):
                caption += " · 备用来源"
            if result.get("synthetic") is True:
                caption += " · 合成数据"
            elif result.get("synthetic") is not False:
                caption += " · 真实性未声明"
            if not result.get("available_at"):
                caption += " · 可用时间未声明"
            points = close_points(result["closes"])
            chart = {"title": title, "caption": caption, "unit": result.get("unit") or "单位未声明",
                     "series": {"observed": {"source": result["source"], "points": points}}}
            budget.progress.emit("chart", step=key, label=title, caption=caption, svg=chart_svg(chart))
    return result
