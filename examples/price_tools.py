"""只读 MCP 示例。调用方提供日线，工具不联网、不读取用户文件。"""
from datetime import date
from math import isfinite
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field, StrictFloat

from stock_predict_mailer.agent_service.contracts import instant
from stock_predict_mailer.control import finance_tools, workflow_stock

app = FastMCP("workbench-price-tools")
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Closes = Annotated[list[tuple[str, StrictFloat]], Field(min_length=2, max_length=20)]


def metrics(kind: str, closes: Closes) -> dict:
    days = [date.fromisoformat(day) for day, _ in closes]
    if days != sorted(set(days)) or any(day.isoformat() != raw or not isfinite(price) or not 0 < price <= 1e9
                                        for day, (raw, price) in zip(days, closes, strict=True)):
        raise ValueError("请按日期升序提供不重复的 YYYY-MM-DD 与有效正收盘价")
    points = workflow_stock.close_points(closes)
    series = {"unit": "CNY", "series": {"observed": {"source": "工作流输入", "points": points}}}
    values, _, source = finance_tools.price_observations(kind, series, instant(points[-1]["at"]))
    return {"source": source, "as_of": closes[-1][0], "count": len(points),
            "metrics": {key: value for key, _, value, _ in values}, "units": {key: unit for key, _, _, unit in values}}


@app.tool(title="收盘收益与回撤", annotations=READ)
def price_risk(closes: Closes) -> dict:
    """基于输入的 2 至 20 个人民币收盘价计算区间收益与最大回撤，单位为百分比。"""
    return metrics(finance_tools.PERFORMANCE, closes)


@app.tool(title="收盘均线与区间", annotations=READ)
def price_levels(closes: Closes) -> dict:
    """返回收盘价高低点和已有完整窗口的 5、10、20 点均线，单位为人民币元。"""
    return metrics(finance_tools.AVERAGES, closes)


if __name__ == "__main__":
    app.run(transport="stdio")
