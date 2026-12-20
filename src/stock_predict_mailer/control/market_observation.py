"""Explicitly authorized close candidates for the existing forecast review flow."""
import secrets
from datetime import time
from time import monotonic

from ..agent_service.contracts import instant, keys, string, utcnow
from ..agent_service.forecast_contracts import check_market_evidence, daily_source, observation
from . import analysis_tools, market_context, workflow_stock
from .forecast_views import bounded, detail, fail
from .market_feed import SHANGHAI, TIMEOUT_SECONDS
from .market_quality import is_a_share
from .modes import STANDARD
from .personal_watchlist import canonical_symbol

LIFETIME = 900
MAX_CANDIDATES = 128


def _record(store, tid, scope, expected):
    if not scope or not scope[0] or scope[1] != STANDARD:
        fail("FORBIDDEN", "仅支持普通模式下本人的预测")
    record = detail(store, tid, scope=scope)["record"]
    if record["integrity_id"] != expected:
        fail("FORECAST_CONFLICT", "原始预测已变更，请重新打开复盘")
    return record


def _select(raw, record, target, cutoff):
    prediction = record["prediction"]
    symbol = canonical_symbol(prediction["subject"])
    if raw.get("status") != "ok":
        return None, "来源未返回足够的有效日线，请检查数据源或改用手动录入。"
    issues = raw["quality"]["issues"]
    if (raw.get("symbol") != symbol or "symbol_unknown" in issues or raw.get("unit") != "CNY"
            or raw.get("adjustment") != "none"):
        return None, "证券、人民币单位或不复权口径缺少完整证明。"
    if raw.get("synthetic") is not prediction["synthetic"]:
        return None, "来源未声明数据类型，或真实与合成标记不匹配。"
    matches = [row for row in raw["observations"] if instant(row["observed_at"]) == target]
    if len(matches) != 1:
        return None, "未找到目标日的有效收盘价。请核对停牌、休市及发布时间，不使用前一日替代。"
    point, = matches
    if not point["available_at"] or not target <= instant(point["available_at"]) <= cutoff:
        return None, "目标收盘价缺少有效可用时间，或当时尚未发布。"
    # A fresh fetch of an unchanged observation must retain its evaluation ID.
    source = daily_source(raw["source"], symbol, point["at"])
    return observation({"schema_version": "1", "subject": prediction["subject"], "metric": "close_unadjusted",
                        "unit": "CNY", "value": point["close"], "source": source,
                        "observed_at": point["observed_at"], "available_at": point["available_at"],
                        "synthetic": raw["synthetic"]}, record), None


def _check_source(declaration, chain):
    source_id = declaration.get("source_id")
    if (not chain or source_id not in chain or declaration.get("fallback") is not (source_id != chain[0])):
        fail("FORECAST_CONFLICT", "行情来源或备用顺序与本次授权不一致，请重新核对")


def _expire(cache, now):
    for token in [k for k, item in cache.items() if item["expires"] <= now]:
        del cache[token]


def eligible(record, at):
    d = record["definition"]
    target = instant(d["target_at"]).astimezone(SHANGHAI)
    return (is_a_share(record["prediction"]["subject"]) and target.time() == time(15)
            and target.weekday() < 5 and target <= at and d["metric"] == "close_unadjusted" and d["unit"] == "CNY")


def query(store, tid, request, *, scope):
    keys(request, ("forecast_record_id", "subject", "market_revision"))
    record = _record(store, tid, scope, string(request["forecast_record_id"]))
    p, d = record["prediction"], record["definition"]
    target = instant(d["target_at"]).astimezone(SHANGHAI)
    cutoff = utcnow()
    if target > cutoff:
        fail("NOT_READY", "目标尚未到期，未发起行情查询")
    if not eligible(record, cutoff):
        fail("INVALID_INPUT", "仅查询支持的沪深 A 股交易日上海时间 15:00 不复权收盘价（CNY）")
    tool = market_context.TOOL
    consent = {"_owner": scope[0], "prediction": {"subject": p["subject"]},
               "market_subject": string(request["subject"]), "market_revision": string(request["market_revision"])}
    consent["_installed_tools"] = analysis_tools.freeze(store, scope[0], [tool], consent)
    chain = analysis_tools.require_current(store, consent, tool)
    try:
        raw = workflow_stock.daily_bars(store.root, market_context.authorized_symbol(consent), TIMEOUT_SECONDS,
                                        as_of=cutoff, through=target.date(), approved_sources=chain,
                                        recheck=lambda: analysis_tools.require_current(store, consent, tool))
    except ValueError:
        fail("MARKET_CONFIG", "行情来源配置无效，请核对后重试")
    # Never hold SQLite or the archive lock across a provider call.
    _record(store, tid, scope, record["integrity_id"])
    analysis_tools.require_current(store, consent, tool)
    actual, reason = _select(raw, record, target, cutoff)
    receipt = {"persisted": False, "forecast_record_id": record["integrity_id"],
               "quality": raw.get("quality", {}), "as_of": cutoff.isoformat()}
    if reason:
        return bounded({**receipt, "state": "unavailable", "reason": reason})
    _check_source(raw, chain)
    reasons = raw["quality"].get("fallback_reasons")
    if not isinstance(reasons, list) or len(reasons) != chain.index(raw["source_id"]):
        fail("FORECAST_CONFLICT", "行情来源顺序与查询记录不一致，请重新核对")
    evidence = {"source_id": raw["source_id"], "provider": raw["source"], "fallback": raw["fallback"],
                "queried_at": cutoff.isoformat(), "collected_at": raw["collected_at"]}
    check_market_evidence(evidence, actual, utcnow())
    token = secrets.token_hex(32)
    with store.forecast_lock:
        cache = store.market_candidates
        _expire(cache, monotonic())
        if len(cache) >= MAX_CANDIDATES:
            cache.pop(next(iter(cache)))
        cache[token] = {"scope": scope, "task": tid, "record": record["integrity_id"], "consent": consent,
                        "expires": monotonic() + LIFETIME, "observation": actual, "market_evidence": evidence}
    return bounded({**receipt, "state": "candidate", "observation": actual, "candidate_id": token,
                    "source_id": evidence["source_id"], "collected_at": raw["collected_at"],
                    "source": raw["source"], "fallback": raw["fallback"],
                    "expires_in": LIFETIME})


def resolve(store, tid, scope, record_id, request):
    keys(request, ("candidate_id",), ("as_of",))
    token = string(request["candidate_id"])
    with store.forecast_lock:
        _expire(store.market_candidates, monotonic())
        item = store.market_candidates.get(token)
    if not item or (scope, tid, record_id) != (item["scope"], item["task"], item["record"]):
        fail("MARKET_CANDIDATE_EXPIRED", "本次查询已失效，请重新核对来源并查询")
    chain = analysis_tools.require_current(store, item["consent"], market_context.TOOL)
    _check_source(item["market_evidence"], chain)
    return dict(item["observation"]), dict(item["market_evidence"])
