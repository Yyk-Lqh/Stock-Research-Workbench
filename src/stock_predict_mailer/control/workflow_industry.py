"""Compare a supplied peer sample without requesting data or inferring membership."""
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal
from statistics import median

from ..agent_service.contracts import ServiceError
from .market_feed import SHANGHAI
from .workflow_samples import MISSING, SYMBOL, sample_rows, sample_time

KIND = "industry"
INPUTS = ("target", "period", "classification", "samples")
HEADER = "代码,行业,报告期,口径,营收同比(%),来源"
TIMED_HEADERS = (HEADER + ",披露时间,比较截止时间",
                 "symbol,industry,period,basis,growth_pct,source,disclosed_at,cutoff_at")
PERIOD = re.compile(r"[1-9][0-9]{3}-(?:03-31|06-30|09-30|12-31)")
PERCENT = re.compile(r"[+-]?[0-9]{1,7}(?:[.][0-9]{1,4})?%?")


def _number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def _rows(samples, invalid):
    rows = []
    cutoff = None
    now = datetime.now(SHANGHAI)
    for line, fields in sample_rows(samples, HEADER, (16, 32, 16, 12, 20, 80), invalid, timed_headers=TIMED_HEADERS):
        symbol, industry, period, basis, growth, source, *times = fields
        row = {"line": line, "symbol": symbol.upper(), "industry": industry, "period": period,
               "basis": basis, "growth": growth, "source": source}
        if times:
            row["disclosed_at"], row["cutoff_at"] = times
            disclosed, deadline = map(sample_time, times)
            if deadline is None:
                invalid(f"第 {line} 行比较截止时间需要带时区的 ISO 日期时间")
            if deadline > now:
                invalid(f"第 {line} 行比较截止时间不能晚于当前时间")
            if cutoff is not None and cutoff != deadline:
                invalid(f"第 {line} 行比较截止时间与其他行不一致")
            cutoff = deadline
            if disclosed is None:
                row["reason"] = "披露时间缺失、精度无效或未含有效时区"
            elif disclosed > cutoff:
                row["reason"] = "披露时间晚于比较截止时间"
            elif disclosed.date().isoformat() < period:
                row["reason"] = "披露时间早于报告期末"
        rows.append(row)
    return rows, cutoff


def _issue(row, period, counts):
    if not SYMBOL.fullmatch(row["symbol"]):
        return "证券代码无效"
    if row["period"] != period:
        return "报告期不同或无效"
    if "reason" in row:
        return row["reason"]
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
    rows, cutoff = _rows(samples, invalid)
    current = [row for row in rows if row["period"] == period]
    counts = Counter(row["symbol"] for row in current if "reason" not in row)
    targets = [row for row in current if row["symbol"] == target]
    focus = next((row for row in targets if "reason" not in row), targets[0] if targets else None)
    reason = _issue(focus, period, counts) if focus else "找不到目标证券当期记录"
    peers, excluded, rates = [], [], []
    target_rate = None
    result = {"target": target, "period": period, "classification": classification, "status": "unavailable",
              "cutoff_at": cutoff.isoformat() if cutoff else None,
              "timing_status": "unverified",
              "timing_note": ("目标记录不可用，无法核验比较时点" if cutoff else "未提供披露和截止时间，无法核验当时可见性"),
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
    if cutoff:
        result.update(timing_status="verified", timing_note="仅使用样本中截至比较时点已披露的有效记录")
    if len(peers) < 2:
        result.update(status="insufficient", reason="有效同业不足两家")
        return result
    middle = median(rates)
    result.update(status="ok", median_pct=_number(middle), difference_pp=_number(target_rate - middle))
    return result
