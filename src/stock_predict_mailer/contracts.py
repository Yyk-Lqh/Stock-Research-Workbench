"""Versioned feature/target contract for published models, independent of upload universe."""
from __future__ import annotations

import json
import math
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from .calendar import adjust_rows, has_trading_bar, market_context
from .core import Config, digest, timestamp
from .data import validate_rows
from .market_symbols import equity_candidate, security_key

FEATURE_ORDER = ("return_1", "return_5", "return_20", "volatility_20", "relative_volume")
KEYS = {"schema_version", "market", "benchmark_id", "universe", "features", "horizon", "timezone",
        "feature_cutoff", "price_basis", "volume_unit", "calendar", "target"}


def validate_contract(raw: dict) -> dict:
    if not isinstance(raw, dict) or set(raw) != KEYS:
        raise ValueError("task contract has missing or unsupported fields")
    result = json.loads(json.dumps(raw, allow_nan=False))
    if type(result["schema_version"]) is not int or result["schema_version"] != 1:
        raise ValueError("unsupported contract schema")
    if result["features"] != list(FEATURE_ORDER):
        raise ValueError("feature order or feature implementation is incompatible")
    if type(result["horizon"]) is not int or not 1 <= result["horizon"] <= 60:
        raise ValueError("horizon must be an integer in 1..60")
    for key in ("market", "benchmark_id"):
        if not isinstance(result[key], str) or not result[key].strip() or len(result[key]) > 100:
            raise ValueError(f"invalid {key}")
    universe = result["universe"]
    if not isinstance(universe, list) or not 3 <= len(universe) <= 2000 or any(not isinstance(v, str) or not v.strip() for v in universe):
        raise ValueError("contract needs 3..2000 distinct nonempty security ids")
    peers = {security_key(value) for value in universe}
    if len(peers) != len(universe) or security_key(result["benchmark_id"]) in peers:
        raise ValueError("universe must be unique and exclude the benchmark")
    result["universe"] = sorted(universe)
    ZoneInfo(result["timezone"])
    cutoff = time.fromisoformat(result["feature_cutoff"])
    if cutoff.tzinfo is not None:
        raise ValueError("feature_cutoff uses the contract timezone")
    if result["price_basis"] not in ("unadjusted", "forward_adjusted", "backward_adjusted", "total_return") or result["volume_unit"] != "shares":
        raise ValueError("explicit supported price basis and shares volume required")
    if result["calendar"] != "benchmark_sessions" or result["target"] != "open_to_open_excess_return":
        raise ValueError("unsupported calendar or target")
    return result


def contract_id(contract: dict) -> str:
    return digest(json.dumps(validate_contract(contract), sort_keys=True, separators=(",", ":")).encode())


def read_contract(path: Path) -> dict:
    return validate_contract(json.loads(path.read_text(encoding="utf-8")))


def draft_contract(rows: list[dict], benchmark_id: str, market: str = "CN", *, horizon: int = 5,
                   timezone: str = "Asia/Shanghai", price_basis: str = "unadjusted") -> dict:
    """Draft a contract from the securities a snapshot actually contains.

    The universe is every security except the benchmark. Nothing is padded: a
    snapshot without the benchmark, or with fewer than three other securities,
    is refused here instead of producing a contract the model cannot honour.
    """
    if not isinstance(benchmark_id, str) or not benchmark_id.strip():
        raise ValueError("基准证券代码不能为空")
    symbols = sorted({str(row["security_id"]).strip() for row in rows})
    matches = [symbol for symbol in symbols if security_key(symbol) == security_key(benchmark_id)]
    if not matches:
        raise ValueError(f"快照里没有基准 {benchmark_id}，请先用 --benchmark 指定一个存在的标的")
    if len(matches) > 1:
        raise ValueError("快照里同一基准有多个代码写法，请先统一证券代码")
    benchmark_id = matches[0]
    universe = [symbol for symbol in symbols if symbol != benchmark_id]
    if len(universe) < 3:
        raise ValueError(f"快照里除基准外只有 {len(universe)} 个标的，契约至少需要 3 个")
    return validate_contract({
        "schema_version": 1, "market": market, "benchmark_id": benchmark_id,
        "universe": universe, "features": list(FEATURE_ORDER), "horizon": horizon,
        "timezone": timezone, "feature_cutoff": "20:00:00",
        "price_basis": price_basis, "volume_unit": "shares",
        "calendar": "benchmark_sessions", "target": "open_to_open_excess_return",
    })


def daily_features(window: list[dict]) -> list[float]:
    """The five schema-v1 features, shared with the synthetic research harness."""
    try:
        close = np.array([r["close"] for r in window], dtype=float)
        volume = np.array([r["volume"] for r in window], dtype=float)
        with np.errstate(divide="raise", invalid="raise", over="raise"):
            features = [close[-1] / close[-2] - 1, close[-1] / close[-6] - 1,
                        close[-1] / close[0] - 1, np.std(np.diff(np.log(close))),
                        volume[-1] / max(float(np.mean(volume[:-1])), 1.0)]
        if all(math.isfinite(value) for value in features) and np.isfinite(volume).all():
            return [float(value) for value in features]
    except (FloatingPointError, OverflowError):
        pass
    raise ValueError("日线技术指标超出可计算范围，请核对收盘价和成交量")


def open_return(entry: dict, exit_bar: dict) -> float:
    """An invalid endpoint or overflow must not turn into a model target."""
    first, last = entry["open"], exit_bar["open"]
    if 0 < first < math.inf and 0 < last < math.inf:
        change = last / first - 1
        if math.isfinite(change):
            return change
    raise ValueError("开盘收益率超出可计算范围，请核对入场和出场价格")


def _panel(raw, contract, last_date, instant):
    """Restrict the session evidence to the named benchmark and its declared peers."""
    benchmark = contract["benchmark_id"]
    ids = {security_key(symbol): symbol for symbol in [benchmark, *contract["universe"]]}
    index_like = not equity_candidate(benchmark)
    sessions, seen, lookup = set(), set(), {}
    for row in raw:
        if row["date"] > last_date or timestamp(row["available_at"]) > instant:
            continue
        symbol = ids.get(security_key(row["security_id"]))
        if symbol is None:
            continue
        key = row["date"], symbol
        if key in seen:
            raise ValueError("同一证券同一交易日有多条可用行情，请先消除冲突")
        seen.add(key)
        if symbol == benchmark:
            sessions.add(row["date"])
        # An index may have no trading volume. An explicitly suspended series
        # or a stock used as a benchmark still needs a usable endpoint.
        if has_trading_bar(row) or (symbol == benchmark and index_like and row.get("suspended", False) is False):
            lookup[key] = row if symbol == row["security_id"] else {**row, "security_id": symbol}
    return sessions, lookup


def _peer_session(row, contract):
    """Accept a missing benchmark day only from a validated, contemporaneous peer."""
    market = contract["market"]
    synthetic = str(row.get("source", "")).strip().casefold() == "synthetic"
    if market == "synthetic":
        if not synthetic:
            return False
    elif market == "CN":
        benchmark = security_key(contract["benchmark_id"])
        venue = security_key(row["security_id"])[:2]
        if (not benchmark.startswith(("sh.", "sz.")) or len(benchmark) != 9
                or not benchmark[3:].isascii() or not benchmark[3:].isdigit()
                or not equity_candidate(row["security_id"])
                or str(row.get("market", "CN")).lower() not in ("cn", venue)
                or str(row.get("exchange", venue)).lower() != venue
                or row.get("synthetic", False) is not False or synthetic):
            return False
    else:
        # Opaque market IDs provide no evidence of shared trading hours.
        return False
    try:
        quote, = validate_rows([row])
    except (TypeError, ValueError):
        return False
    day = date.fromisoformat(quote["date"])
    zone = ZoneInfo(contract["timezone"])
    cutoff = datetime.combine(day, time.fromisoformat(contract["feature_cutoff"]), zone)
    close = datetime.combine(day, time(15), ZoneInfo("Asia/Shanghai") if market == "CN" else zone)
    return (day.weekday() < 5 and has_trading_bar(quote)
            and close <= timestamp(quote["available_at"]) <= cutoff)


def prepare_rows(raw: list[dict], contract: dict, cutoff: str, *, sessions: list[str] | None = None,
                 actions: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Build point-in-time features and matured labels.

    ``sessions`` replaces the benchmark-observed session list with a certified
    exchange calendar: a day the exchange traded but the benchmark lacks stays a
    gap, so the two surrounding bars are never treated as adjacent. ``actions``
    applies corporate-action factors when the contract asks for adjusted prices.
    """
    contract = validate_contract(contract)
    instant = timestamp(cutoff)
    zone = ZoneInfo(contract["timezone"])
    last_date = instant.astimezone(zone).date().isoformat()
    benchmark = contract["benchmark_id"]
    observed, lookup = _panel(raw, contract, last_date, instant)
    if sessions is not None:
        calendar = sorted({day for day in sessions if day <= last_date})
        if not calendar:
            raise ValueError("certified calendar has no sessions inside the data window")
    else:
        # A peer observed on a day with missing benchmark data is evidence
        # of a gap. Dropping it would shift the next open and the holding period.
        for (day, _), row in lookup.items():
            if day not in observed and _peer_session(row, contract):
                observed.add(day)
        calendar = sorted(observed)
    if not calendar or not any((day, benchmark) in lookup for day in calendar):
        raise ValueError("fixed benchmark is missing; cannot infer a benchmark from uploaded stocks")
    # A later split must not alter an earlier history, even when the two
    # price ratios would otherwise cancel (e.g. a low-volume denominator).
    basis = contract["price_basis"]
    factors = actions if basis != "unadjusted" else None
    if factors and basis != "backward_adjusted":
        raise ValueError("unsupported local adjustment basis")
    available = {key: timestamp(row["available_at"]) for key, row in lookup.items()}
    feature_time = time.fromisoformat(contract["feature_cutoff"])
    features, labelled = [], []
    for i in range(20, len(calendar)):
        day = calendar[i]
        feature_cutoff = datetime.combine(date.fromisoformat(day), feature_time, zone)
        if feature_cutoff > instant:
            continue
        if sessions is None and any((d, benchmark) not in available or available[d, benchmark] > feature_cutoff
                                    for d in calendar[i - 20:i + 1]):
            continue
        for security in contract["universe"]:
            keys = [(d, security) for d in calendar[i - 20:i + 1]]
            if any(key not in available or available[key] > feature_cutoff for key in keys):
                continue
            window = [lookup[key] for key in keys]
            if factors and security in factors:
                window, _ = adjust_rows(window, factors, basis)
            x = daily_features(window)
            feature = {"date": day, "security_id": security, "cutoff": feature_cutoff.isoformat(), "x": x}
            features.append(feature)
            end = i + contract["horizon"] + 1
            if end >= len(calendar):
                continue
            entry_day, exit_day = calendar[i + 1], calendar[end]
            entry, exit_bar = lookup.get((entry_day, security)), lookup.get((exit_day, security))
            if entry is None or exit_bar is None:
                continue
            benchmark_entry = lookup.get((entry_day, contract["benchmark_id"]))
            benchmark_exit = lookup.get((exit_day, contract["benchmark_id"]))
            if benchmark_entry is None or benchmark_exit is None:
                continue
            if factors and (security in factors or benchmark in factors):
                bars, _ = adjust_rows([entry, exit_bar, benchmark_entry, benchmark_exit], factors, basis)
                entry, exit_bar, benchmark_entry, benchmark_exit = bars
            gross = open_return(entry, exit_bar)
            reference = open_return(benchmark_entry, benchmark_exit)
            labelled.append({**feature, "entry_date": entry_day, "label_end": exit_day,
                             "gross_return": gross, "benchmark_return": reference, "y": gross - reference})
    return features, labelled


def dataset_compatible(manifest: dict, contract: dict, allow_unverified_real: bool = False, *, actions=None) -> None:
    if type(manifest.get("synthetic")) is not bool or manifest["synthetic"] != (contract["market"] == "synthetic"):
        raise ValueError("synthetic/real dataset does not match the contract market")
    if not manifest["synthetic"] and not allow_unverified_real:
        raise ValueError("real data requires explicit exploratory allowance; stable certification is not implemented")
    provenance = manifest.get("provenance", {})
    for field in ("price_basis", "volume_unit"):
        value = provenance.get(field)
        if field == "price_basis" and value == "unadjusted" and contract[field] == "backward_adjusted" and actions:
            continue
        if value and value != "unknown" and value != contract[field]:
            raise ValueError(f"dataset {field} conflicts with the task contract")


def dataset_context(cfg: Config, manifest: dict, contract: dict, allow_unverified_real: bool = False):
    """Resolve input basis and compatibility identically for training and replay."""
    sessions, actions = market_context(cfg, contract, manifest)
    dataset_compatible(manifest, contract, allow_unverified_real, actions=actions)
    return sessions, actions
