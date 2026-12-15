"""Compare a supplied peer sample without requesting data or inferring membership."""
import csv
import re
from collections import Counter
from decimal import Decimal
from io import StringIO
from statistics import median

from ..agent_service.contracts import ServiceError

KIND = "industry"
INPUTS = ("target", "period", "classification", "samples")
HEADER = "代码,行业,报告期,口径,营收同比(%),来源"
SYMBOL = re.compile(r"[0-9]{6}[.](?:SH|SZ|BJ)")
PERIOD = re.compile(r"[1-9][0-9]{3}-(?:03-31|06-30|09-30|12-31)")
PERCENT = re.compile(r"[+-]?[0-9]{1,7}(?:[.][0-9]{1,4})?%?")
MISSING = {"", "-", "--", "—", "NA", "N/A", "NULL", "未知", "缺失"}
MAX_ROWS = 16


def _number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def _rows(samples, invalid):
    text = samples.strip().lstrip("\ufeff")
    if not text or len(text) > 4000:
        invalid("请粘贴不超过 4000 字的样本表")
    separator = "\t" if "\t" in text.split("\n", 1)[0] else ","
    reader = csv.reader(StringIO(text, newline=""), delimiter=separator, strict=True)
    rows = []
    try:
        if [v.strip() for v in next(reader, [])] != HEADER.split(","):
            invalid("请保留六列表头「" + HEADER + "」，使用英文逗号或制表符分隔")
        for fields in reader:
            if not fields:
                continue
            if len(rows) >= MAX_ROWS:
                invalid(f"最多比较 {MAX_ROWS} 行资料，请先缩小样本范围")
            if len(fields) != 6:
                invalid(f"第 {reader.line_num} 行需要六列，含逗号的来源请用双引号包住")
            values = [value.strip() for value in fields]
            if any(len(value) > limit or not value.isprintable()
                   for value, limit in zip(values, (16, 32, 16, 12, 20, 80), strict=True)):
                invalid(f"第 {reader.line_num} 行含控制字符或字段过长，请核对代码、行业和来源")
            symbol, industry, period, basis, growth, source = values
            rows.append({"line": reader.line_num, "symbol": symbol.upper(), "industry": industry, "period": period,
                         "basis": basis, "growth": growth, "source": source})
    except csv.Error:
        invalid(f"第 {reader.line_num} 行引号或分隔格式无效")
    if not rows:
        invalid("表头下方缺少样本资料")
    return rows


def _issue(row, period, counts):
    if not SYMBOL.fullmatch(row["symbol"]):
        return "证券代码无效"
    if row["period"] != period:
        return "报告期不同或无效"
    if counts[row["symbol"]] > 1:
        return "同一证券当期重复"
    if row["industry"].upper() in MISSING:
        return "缺少行业"
    if row["basis"] not in ("合并累计", "母公司累计"):
        return "口径未知"
    if row["source"].upper() in MISSING:
        return "缺少来源"
    if row["growth"].upper() in MISSING:
        return "缺少营收同比"
    if not PERCENT.fullmatch(row["growth"]):
        return "同比格式无效"
    return ""


def compare(target, period, classification, samples, *, key):
    def invalid(reason):
        raise ServiceError("WORKFLOW_VALUE", f"{key} · {reason}")

    if not all(isinstance(value, str) for value in (target, period, classification, samples)):
        invalid("行业比较的四项输入均须为文本")
    target, period, classification = target.strip().upper(), period.strip(), classification.strip()
    if not SYMBOL.fullmatch(target):
        invalid("目标代码应为六位数字加 .SH、.SZ 或 .BJ")
    if not PERIOD.fullmatch(period):
        invalid("报告期请填写季度末日期，例如 2025-12-31")
    if classification.upper() in MISSING or len(classification) > 100 or not classification.isprintable():
        invalid("请提供 1 至 100 字的行业分类来源及版本")
    rows = _rows(samples, invalid)
    counts = Counter(row["symbol"] for row in rows if row["period"] == period)
    focus = next((row for row in rows if row["symbol"] == target and row["period"] == period), None)
    reason = _issue(focus, period, counts) if focus else "找不到目标证券当期记录"
    peers, excluded, rates = [], [], []
    target_rate = None
    result = {"target": target, "period": period, "classification": classification, "status": "unavailable",
              "reason": reason, "subject": None, "peers": peers, "excluded": excluded,
              "median_pct": None, "difference_pp": None, "input_count": len(rows)}
    for row in rows:
        issue = _issue(row, period, counts)
        if not issue:
            if reason:
                issue = "目标记录不可用"
            elif row["industry"] != focus["industry"]:
                issue = "行业不同"
            elif row["basis"] != focus["basis"]:
                issue = "报表口径不同"
        if issue:
            excluded.append({**row, "reason": issue})
            continue
        rate = Decimal(row["growth"].removesuffix("%"))
        row["growth_pct"] = _number(rate)
        if row is focus:
            result["subject"] = row
            target_rate = rate
        else:
            peers.append(row)
            rates.append(rate)
    result.update(peer_count=len(peers), excluded_count=len(excluded))
    if target_rate is None:
        return result
    if len(peers) < 2:
        result.update(status="insufficient", reason="有效同业不足两家")
        return result
    middle = median(rates)
    result.update(status="ok", median_pct=_number(middle), difference_pp=_number(target_rate - middle))
    return result
