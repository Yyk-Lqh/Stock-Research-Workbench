"""数据面两套产物的共享读取层：small=单池，big=沪深300∪中证A500。

只读工具不建目录、不联网；run_stage 才会写盘并启动子进程。
"""
import csv
import json
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from . import quality


def _src_root() -> Path:
    return Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Dataset:
    key: str
    label: str
    env: str
    default_dir: Path
    models: tuple[str, ...]
    stages: dict[str, str]


ARTIFACTS = {
    "universe": ("stock_data117.csv", "股票池：代码、名称、现价、成交量"),
    "history_raw": ("all_stock_history119.csv", "原始日线（带 sh./sz. 前缀）"),
    "history_cleaned": ("all_stock_history120_cleaned.csv", "清洗后日线"),
    "features": ("all_stock_history120_deep_cleaned.csv", "量价特征"),
    "fundamental_raw": ("fundamental_quarterly_new.csv", "原始季度基本面"),
    "fundamental_cleaned": ("fundamental_quarterly_cleaned.csv", "清洗后季度基本面"),
}

DATASETS = {
    "small": Dataset(
        key="small",
        label="数据面（单池，东方财富 bk0500 约 117 只）",
        env="STOCK_PREDICT_MAILER_DATAMART_SMALL_DIR",
        default_dir=_src_root() / "数据面",
        models=("random_forest_monthly_candidate.pkl", "random_forest_monthly.pkl"),
        stages={
            "universe": "fetch_stock_universe.py",
            "history": "fetch_stock_history.py",
            "clean_history": "clean_stock_history.py",
            "features": "build_price_volume_features.py",
            "clean_fundamental": "clean_quarterly_fundamentals.py",
            "validate_fundamental": "validate_quarterly_fundamentals.py",
            "rank_ic": "evaluate_factor_rank_ic.py",
            "train": "train_random_forest.py",
        },
    ),
    "big": Dataset(
        key="big",
        label="数据面（大股池，沪深300 ∪ 中证A500）",
        env="STOCK_PREDICT_MAILER_DATAMART_BIG_DIR",
        default_dir=_src_root() / "数据面（大股池）",
        models=("random_forest_model.pkl",),
        stages={
            "universe": "拉取指数成分.py",
            "history": "历史股票数据爬虫_步骤(2).py",
            "clean_history": "处理_步骤(3).py",
            "features": "特征工程2_步骤(4).py",
            "fundamental": "我已无力2，要更新数据面就用这个_步骤(5).py",
            "clean_fundamental": "数据面清洗版_步骤(6).py",
            "validate_fundamental": "校验_步骤(7).py",
            "factor_test": "因子试探_步骤(8).py",
            "rank_ic": "IC.py",
            "train": "模型落盘.py",
        },
    ),
}

SERIES_ARTIFACTS = ("history_cleaned", "features")
MAX_LIMIT = 2000
DEFAULT_BARS_START = "2009-10-23"
DEFAULT_BARS_END = "2026-10-23"


def data_dir(dataset: Dataset) -> Path:
    configured = os.environ.get(dataset.env)
    return Path(configured).expanduser().resolve() if configured else dataset.default_dir


def _fail(code, message, **details):
    return json.dumps({"ok": False, "error": {"code": code, "message": message}, "details": details},
                      ensure_ascii=False)


def _int(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} 须为 {low} 至 {high} 的整数")
    return value


def _date(value, name):
    if value is None:
        return None
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError()
    except (TypeError, ValueError):
        raise ValueError(f"{name} 须为 YYYY-MM-DD") from None
    return value


def _num(text):
    if text is None:
        return None
    text = text.strip()
    if text in ("", "-", "--"):
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return round(float(text), 6)
        except ValueError:
            return text


_SYMBOL = re.compile(r"(?:(sh|sz|bj)\.?)?([0-9]{1,6})(?:\.(sh|sz|bj))?")
# These are downstream training targets in this project's weekly/monthly exports.
_TARGET_FIELDS = {"下月收益", "下周收益", "下周间隔", "涨", "涨_相对"}


def _security(code):
    """CSV numeric inference sometimes removes leading zeroes. Never infer an exchange."""
    match = _SYMBOL.fullmatch(code.strip().lower()) if isinstance(code, str) else None
    if not match or (match[1] and match[3]):
        raise ValueError("证券代码须为数字，可带 sh.、sz.、bj. 前缀或对应后缀")
    return match[2].zfill(6), match[1] or match[3] or ""


def _series_row(row, identity, day):
    code, venue = identity
    result = {"股票代码": f"{venue}.{code}" if venue else code, "日期": day}
    for field, raw in row.items():
        if field in ("股票代码", "日期"):
            continue
        if not field:
            raise ValueError("数据列与表头不一致")
        value = _num(raw)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{field} 必须是有限值")
        result[field] = value
    return result


def _rows(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _series_rows(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if not {"日期", "股票代码"}.issubset(fields) or len(set(fields)) != len(fields) or "" in fields:
            raise ValueError("序列表头重复或者缺少代码及日期")
        labels = set(fields) & _TARGET_FIELDS
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("序列数据列数与表头不一致")
            for field in labels:
                del row[field]
            yield row


def _series_cutoff(end):
    now = quality.utc_now()
    day = now.astimezone(quality.SHANGHAI).date().isoformat()
    if end and end < day:
        return end, datetime.fromisoformat(end + "T23:59:59.999999+08:00")
    return day, now


def _available(row, day, cutoff):
    """Legacy date-only rows stay unverified. Never ignore a supplied availability."""
    if "available_at" not in row and "可用时间" not in row:
        return True
    declared = {quality.timestamp(row[key]) for key in ("available_at", "可用时间") if key in row}
    if len(declared) != 1:
        raise ValueError("数据可用时间冲突")
    at = declared.pop()
    try:
        local_day = at.astimezone(quality.SHANGHAI).date().isoformat()
    except OverflowError:
        raise ValueError("数据可用时间超出范围") from None
    if local_day < day:
        raise ValueError("数据可用时间早于观测日")
    return at <= cutoff


def status(dataset: Dataset, count_rows: bool = False) -> str:
    """列出产物路径、大小、修改时间与列名；count_rows=True 时逐个数行（大文件偏慢）。"""
    root = data_dir(dataset)
    items = []
    for name, (filename, description) in ARTIFACTS.items():
        path = root / filename
        entry = {"name": name, "file": str(path), "exists": path.exists(), "description": description}
        if path.exists():
            stat = path.stat()
            entry["size_bytes"] = stat.st_size
            entry["modified"] = datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds")
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                entry["columns"] = next(reader, [])
                if count_rows:
                    entry["rows"] = sum(1 for _ in reader)
        items.append(entry)
    models = [{"file": str(root / name), "exists": (root / name).exists()} for name in dataset.models]
    return json.dumps({"ok": True, "dataset": dataset.key, "label": dataset.label,
                       "dir": str(root), "artifacts": items, "models": models}, ensure_ascii=False)


def list_universe(dataset: Dataset, keyword: str = "", prefix: str = "", limit: int = 50) -> str:
    """按名称关键词或代码前缀查询股票池。"""
    try:
        limit = _int(limit, "limit", 1, MAX_LIMIT)
    except ValueError as exc:
        return _fail("INVALID_ARGUMENT", str(exc))
    path = data_dir(dataset) / ARTIFACTS["universe"][0]
    if not path.exists():
        return _fail("ARTIFACT_MISSING", "股票池文件不存在", dataset=dataset.key, file=str(path))
    items, total = [], 0
    for row in _rows(path):
        code, name = (row.get("股票代码") or "").strip(), (row.get("股票名称") or "").strip()
        if prefix and not code.startswith(prefix):
            continue
        if keyword and keyword not in name and keyword not in code:
            continue
        total += 1
        if len(items) < limit:
            items.append({"code": code, "name": name,
                          **{k: _num(v) for k, v in row.items() if k not in ("股票代码", "股票名称")}})
    return json.dumps({"ok": True, "dataset": dataset.key, "total": total,
                       "returned": len(items), "items": items}, ensure_ascii=False)


def read_bars(dataset: Dataset, code: str, artifact: str = "features",
              start: str | None = None, end: str | None = None, limit: int = 120) -> str:
    """读取单只证券的日线或特征序列；不给区间时返回最近 limit 条。"""
    try:
        limit, start, end = _int(limit, "limit", 1, MAX_LIMIT), _date(start, "start"), _date(end, "end")
        wanted, exchange = _security(code)
        if start and end and start > end:
            raise ValueError("start 不能晚于 end")
    except ValueError as exc:
        return _fail("INVALID_ARGUMENT", str(exc))
    if artifact not in SERIES_ARTIFACTS:
        return _fail("INVALID_ARGUMENT", f"artifact 仅支持 {'、'.join(SERIES_ARTIFACTS)}")
    path = data_dir(dataset) / ARTIFACTS[artifact][0]
    if not path.exists():
        return _fail("ARTIFACT_MISSING", "数据文件不存在", dataset=dataset.key, file=str(path))
    last_day, cutoff = _series_cutoff(end)
    bars, venues = {}, set()
    try:
        for row in _series_rows(path):
            identity = _security(row.get("股票代码"))
            if identity[0] != wanted:
                continue
            day = _date((row.get("日期") or "").strip(), "日期")
            if (start and day < start) or day > last_day or not _available(row, day, cutoff):
                continue
            venues.add(identity[1])
            if len(venues) > 1 and (not exchange or "" in venues):
                return _fail("AMBIGUOUS_SECURITY", "同一代码存在多个市场标识，请确认证券及来源")
            if exchange and identity[1] and exchange != identity[1]:
                continue
            if day in bars and bars[day] != row:
                return _fail("DATA_CONFLICT", "同一证券同一交易日存在冲突记录", date=day, security=code)
            bars[day] = row
        days = sorted(bars)
        venue = exchange if exchange in venues else next(iter(venues), "")
        rows = [_series_row(bars[day], (wanted, venue), day) for day in days[-limit:]]
    except (ValueError, csv.Error) as exc:
        return _fail("INVALID_DATA", str(exc), dataset=dataset.key)
    return json.dumps({"ok": True, "dataset": dataset.key, "code": wanted, "artifact": artifact,
                       "matched": len(days), "latest": days[-1] if days else None, "rows": rows,
                       "exchange_verified": bool(venue and rows), "point_in_time_verified": False}, ensure_ascii=False)


def latest_cross_section(dataset: Dataset, artifact: str = "features", top: int = 0) -> str:
    """取最近交易日的横截面（每只证券一行）；top>0 时只返回按代码排序的前 top 只。"""
    try:
        top = _int(top, "top", 0, MAX_LIMIT)
    except ValueError as exc:
        return _fail("INVALID_ARGUMENT", str(exc))
    if artifact not in SERIES_ARTIFACTS:
        return _fail("INVALID_ARGUMENT", f"artifact 仅支持 {'、'.join(SERIES_ARTIFACTS)}")
    path = data_dir(dataset) / ARTIFACTS[artifact][0]
    if not path.exists():
        return _fail("ARTIFACT_MISSING", "数据文件不存在", dataset=dataset.key, file=str(path))
    latest, seen, as_of = {}, set(), ""
    last_day, cutoff = _series_cutoff(None)
    conflict = None
    try:
        for row in _series_rows(path):
            day = _date((row.get("日期") or "").strip(), "日期")
            if day > last_day or not _available(row, day, cutoff):
                continue
            identity = _security(row.get("股票代码"))
            seen.add(identity)
            if day > as_of:
                latest, as_of, conflict = {}, day, None
            if day == as_of:
                if identity in latest and latest[identity] != row:
                    conflict = row["股票代码"]
                latest[identity] = row
        if conflict:
            return _fail("DATA_CONFLICT", "同一证券同一交易日存在冲突记录", date=as_of, security=conflict)
        if any(venue and (code, "") in latest for code, venue in latest):
            return _fail("AMBIGUOUS_SECURITY", "同一代码存在有市场与无市场标识的记录")
        items = [_series_row(latest[key], key, as_of) for key in sorted(latest)]
    except (ValueError, csv.Error) as exc:
        return _fail("INVALID_DATA", str(exc), dataset=dataset.key)
    if top:
        items = items[:top]
    return json.dumps({"ok": True, "dataset": dataset.key, "as_of": as_of, "artifact": artifact,
                       "total": len(latest), "returned": len(items), "items": items,
                       "missing_on_latest_date": len(seen) - len(latest),
                       "historical_pool_verified": False, "point_in_time_verified": False}, ensure_ascii=False)


def model_info(dataset: Dataset) -> str:
    """读取模型包里的训练元数据（不含模型对象）。pickle 会执行反序列化，只读可信来源。"""
    root = data_dir(dataset)
    path = next((root / name for name in dataset.models if (root / name).exists()), None)
    if path is None:
        return _fail("ARTIFACT_MISSING", "模型文件不存在，先跑 train 阶段", dataset=dataset.key,
                     expected=[str(root / name) for name in dataset.models])
    try:
        import pickle
        with path.open("rb") as stream:
            bundle = pickle.load(stream)
    except ModuleNotFoundError as exc:
        return _fail("DEPENDENCY_MISSING", str(exc), hint="uv sync --extra datamart")
    except Exception as exc:
        return _fail("MODEL_UNREADABLE", str(exc))
    if not isinstance(bundle, dict):
        return _fail("MODEL_UNREADABLE", "模型包不是字典结构")
    meta = {k: v for k, v in bundle.items() if k != "model"}
    return json.dumps({"ok": True, "dataset": dataset.key, "file": str(path), "meta": meta},
                      ensure_ascii=False, default=str)


def run_stage(dataset: Dataset, stage: str, timeout_seconds: int = 900,
              args: list[str] | None = None,
              bars_start: str | None = None, bars_end: str | None = None) -> str:
    """按白名单执行脚本；bars_start/bars_end 仅对 history 阶段有意义，通过环境变量注入。"""
    if stage not in dataset.stages:
        return _fail("INVALID_ARGUMENT", f"stage 仅支持 {sorted(dataset.stages)}", dataset=dataset.key)
    try:
        timeout_seconds = _int(timeout_seconds, "timeout_seconds", 1, 3600)
        start_value = _date(bars_start, "bars_start") or os.environ.get(
            "STOCK_PREDICT_MAILER_BARS_START", DEFAULT_BARS_START)
        end_value = _date(bars_end, "bars_end") or os.environ.get(
            "STOCK_PREDICT_MAILER_BARS_END", DEFAULT_BARS_END)
    except ValueError as exc:
        return _fail("INVALID_ARGUMENT", str(exc))
    if start_value > end_value:
        return _fail("INVALID_ARGUMENT", "bars_start 不能晚于 bars_end",
                     bars_start=start_value, bars_end=end_value)
    extra = []
    for token in args or []:
        if not isinstance(token, str) or len(token) > 200 or "\n" in token:
            return _fail("INVALID_ARGUMENT", "args 只接受不超过 200 字符的单行字符串")
        extra.append(token)
    root = data_dir(dataset)
    script = root / dataset.stages[stage]
    if not script.exists():
        return _fail("SCRIPT_MISSING", "脚本不存在", dataset=dataset.key, script=str(script))
    root.mkdir(parents=True, exist_ok=True)
    (_src_root() / "sessions").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["STOCK_PREDICT_MAILER_BARS_START"] = start_value
    env["STOCK_PREDICT_MAILER_BARS_END"] = end_value
    started = time.monotonic()
    try:
        done = subprocess.run([sys.executable, str(script)] + extra, cwd=str(root), capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout_seconds,
                              env=env)
    except subprocess.TimeoutExpired:
        return _fail("STAGE_TIMEOUT", f"{stage} 超过 {timeout_seconds} 秒未结束", dataset=dataset.key)
    return json.dumps({"ok": done.returncode == 0, "dataset": dataset.key, "stage": stage,
                       "exit_code": done.returncode, "seconds": round(time.monotonic() - started, 1),
                       "bars_start": start_value, "bars_end": end_value,
                       "output_tail": (done.stdout or "").strip().splitlines()[-30:],
                       "stderr_tail": (done.stderr or "").strip().splitlines()[-20:]},
                      ensure_ascii=False)
