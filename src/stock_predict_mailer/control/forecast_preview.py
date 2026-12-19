"""Validate observation previews and explicitly save matching evaluations."""
from ..agent_service.contracts import instant
from ..agent_service.forecast_archive import KEY, history_id
from ..agent_service.forecast_contracts import MARKET_PREFIX, score
from ..agent_service.input_evidence import fingerprint
from ..agent_service.observation_input import parse
from .forecast_scope import begin_write
from .forecast_views import Reader, bounded, fail


def preview(store, tid, request, *, scope=None):
    """Caller applies session, CSRF and task-owner guards before this function."""
    reader = Reader(store)
    with store.db() as con:
        con.execute("BEGIN")
        key = reader.key(con, tid, scope=scope)
    if key is None:
        fail("NOT_FOUND", "此任务没有关联的预测归档")
    view = reader.view(key)
    record = view["record"]
    # Validate even a not-yet-due observation; never hide malformed inputs
    # behind a maturity state or substitute the reference for actual data.
    from . import market_observation

    if isinstance(request, dict) and "candidate_id" in request:
        actual, evidence = market_observation.resolve(store, tid, scope, record["integrity_id"], request)
        imported = parse({"observation": actual}, record)
        imported["input"].update(format="market", market_evidence=evidence)
        imported["input"]["query_id"] = fingerprint(request["candidate_id"])
    else:
        imported = parse(request, record)
        if imported["observation"]["source"].startswith(MARKET_PREFIX):
            fail("INVALID_INPUT", "请通过授权日线查询采用该观测，手动录入须注明自己的来源")
    at = instant(request["as_of"]) if "as_of" in request else reader.now
    if at > reader.now:
        fail("INVALID_INPUT", "预览截止不能晚于现在")
    if at < instant(record["registered_at"]):
        fail("FORECAST_NOT_YET_REGISTERED", "截止时点该预测尚未注册")
    result = {"task_id": tid, "forecast_id": key, "forecast_content_id": record["content_id"],
              "forecast_record_id": record["integrity_id"], "as_of": at.isoformat(), "computed_at": reader.now.isoformat(),
              "persisted": False, "synthetic": record["prediction"]["synthetic"], **imported,
              "limitations": ["仅预览，未保存评估回执；来源与其时间为提供方声明，未独立认证。",
                              "这些指标不代表交易收益或置信度校准。"]}
    if at < instant(record["definition"]["target_at"]):
        result["state"] = "not_due"
    elif at < instant(imported["observation"]["available_at"]):
        result["state"] = "awaiting_observation"
    else:
        result.update(state="ready", metrics=score(record, imported["observation"]))
    # Keep confirmation stateless. A changed input or cutoff always needs a
    # fresh preview. A changed history only matters when adding a revision.
    binding = fingerprint([tid, reader.scope, record["integrity_id"], imported["input"], imported["observation_id"], result["as_of"]])
    result["preview_id"] = binding + "." + history_id(view["evaluations"])
    return bounded(result)


def evaluate(store, tid, request, *, scope=None):
    if (not isinstance(request, dict) or set(request) - {"preview_id"} != {"preview", "forecast_record_id", "observation_id"}
            or not isinstance(request["preview"], dict) or "as_of" not in request["preview"]):
        fail("INVALID_INPUT", "保存评估需要原始观测、固定截止时点和预览标识")
    receipt = preview(store, tid, request["preview"], scope=scope)
    if any(receipt[key] != request[key] for key in ("forecast_record_id", "observation_id")):
        fail("FORECAST_CONFLICT", "预测或观测与预览不一致，请重新预览")
    if receipt["state"] != "ready":
        fail("NOT_READY", "目标尚未到期或观测在预览时点不可用")
    history = None
    if "candidate_id" in request["preview"] and "preview_id" not in request:
        fail("INVALID_INPUT", "采用行情观测必须确认本次预览")
    if "preview_id" in request:
        token = request["preview_id"]
        binding, _, history = token.partition(".") if isinstance(token, str) else ("", "", "")
        if binding != receipt["preview_id"].partition(".")[0] or not KEY.fullmatch(history):
            fail("FORECAST_CONFLICT", "任务、观测输入或截止时点与预览不一致，请重新预览")
    # Match registration's lock order. Keep parsing outside the transaction,
    # then pin task ownership until the non-blocking archive write completes.
    with store.db() as con:
        begin_write(con)
        reader = Reader(store)
        key = reader.key(con, tid, scope=scope)
        if key != receipt["forecast_id"]:
            fail("FORECAST_CONFLICT", "关联预测已变化，请重新打开详情")
        reader.bind(key, receipt["forecast_record_id"])
        evidence = None
        if "candidate_id" in request["preview"]:
            from .market_observation import resolve

            actual, evidence = resolve(store, tid, scope, receipt["forecast_record_id"], request["preview"])
            if actual != receipt["observation"] or evidence != receipt["input"]["market_evidence"]:
                fail("FORECAST_CONFLICT", "行情核对记录已变化，请重新查询并预览")
        return bounded(reader.archive.evaluate(
            key, receipt["observation"], as_of=receipt["as_of"], expected_record_id=receipt["forecast_record_id"],
            expected_history_id=history, market_evidence=evidence))
