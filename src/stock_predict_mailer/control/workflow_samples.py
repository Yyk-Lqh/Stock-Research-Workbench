"""Bounded CSV/TSV input for local research nodes."""
import csv
import re
from io import StringIO

from ..core import timestamp
from .market_feed import SHANGHAI

SYMBOL = re.compile(r"[0-9]{6}[.](?:SH|SZ|BJ)")
MISSING = {"", "-", "--", "—", "NA", "N/A", "NULL", "未知", "缺失"}
MAX_ROWS = 16
LOCAL_TIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:[.]\d+)?)?(?:Z|[+-]\d{2}:?\d{2})")


def sample_time(value):
    """Read an explicit offset without rounding evidence past a cutoff."""
    if not LOCAL_TIME.fullmatch(value):
        return None
    try:
        return timestamp(value).astimezone(SHANGHAI)
    except (ValueError, OverflowError):
        return None


def sample_rows(samples, header, limits, invalid, *, timed_headers=()):
    text = samples.strip(" \r\n").lstrip("\ufeff")
    if not text or len(text) > 4000:
        invalid("请粘贴不超过 4000 字的样本表")
    separator = "\t" if "\t" in text.split("\n", 1)[0] else ","
    reader = csv.reader(StringIO(text, newline=""), delimiter=separator, strict=True)
    rows = []
    try:
        columns = [v.strip() for v in next(reader, [])]
        if any(columns == entry.split(",") for entry in timed_headers):
            limits = (*limits, 40, 40)
        elif columns != header.split(","):
            expected = "」或「".join((header, *timed_headers))
            invalid(f"请保留表头「{expected}」，使用英文逗号或制表符分隔")
        for fields in reader:
            if not fields:
                continue
            if len(rows) >= MAX_ROWS:
                invalid(f"最多比较 {MAX_ROWS} 行资料，请先缩小样本范围")
            if len(fields) != len(limits):
                invalid(f"第 {reader.line_num} 行需要 {len(limits)} 列，含逗号的来源请用双引号包住")
            values = [value.strip() for value in fields]
            if any(len(value) > limit or not value.isprintable()
                   for value, limit in zip(values, limits, strict=True)):
                invalid(f"第 {reader.line_num} 行含控制字符或字段过长，请核对代码、数据和来源")
            rows.append((reader.line_num, values))
    except csv.Error:
        invalid(f"第 {reader.line_num} 行引号或分隔格式无效")
    if not rows:
        invalid("表头下方缺少样本资料")
    return rows
