"""Workbench access to immutable trained prediction versions and snapshots."""

import json
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from importlib.util import find_spec
from uuid import uuid4
from zoneinfo import ZoneInfo

from ..agent_service.contracts import ServiceError, prediction, utcnow

PREFIX = "registry-run:"


def dependencies():
    return next((name for name in ("numpy", "sklearn", "pyarrow") if find_spec(name) is None), None)


def configuration(store, owner):
    from ..core import Config

    if not owner:
        raise ServiceError("FORBIDDEN", "使用训练版本需要当前控制台身份")
    if missing := dependencies():
        raise ServiceError("NOT_READY", f"训练模型需要 research 额外依赖（缺少 {missing}）")
    return Config(store.root, principal=owner)


def enable_key(owner, version):
    return f"trained-model:{owner}:{version}"


def eligibility(cfg, version, state):
    if state["scope"] == "platform":
        if not (state["status"] == "published" and state["channel"] == "demo"):
            return "当前执行器要求已发布的演示版本"
    else:
        if state["status"] != "ready":
            return "个人版本尚未完成"
        from ..model_training import latest_comparison

        if latest_comparison(cfg, version) is None:
            return "请先使用 model-compare 比较此个人版本"


def entries(store, owner):
    missing = dependencies()
    if missing or not owner:
        return {"items": [], "reason": f"缺少 research 额外依赖（{missing}）" if missing else "请建立控制台身份"}
    if not (store.root / "state.sqlite3").is_file():
        return {"items": [], "reason": None}
    from ..model_registry import describe_models, list_models, model_folder, personal_model_folder
    from ..native_models import ARTIFACTS

    cfg = configuration(store, owner)
    visible = list_models(cfg)
    described = describe_models(cfg, limit=100)
    by_version = {row["version"]: row for row in visible}
    with store.db() as con:
        prefix = enable_key(owner, "")
        enabled = {row[0].removeprefix(prefix) for row in con.execute(
            "SELECT id FROM state WHERE substr(id,1,?)=?", (len(prefix), prefix))}
    items = []
    for row in described:
        version, algorithm = row["version"], row["algorithm"]
        state = by_version[version]
        folder = model_folder(cfg, version) if state["scope"] == "platform" else personal_model_folder(cfg, state["owner"], version)
        reason = None
        contract = {}
        try:
            if not algorithm or not (folder / ARTIFACTS[algorithm]).is_file():
                raise ValueError()
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            contract = manifest["contract"]
        except (OSError, ValueError, KeyError, TypeError):
            reason = "训练清单或模型产物不可读，请检查注册表目录"
        if not reason:
            reason = ("缺少 LightGBM 推理依赖" if algorithm == "lightgbm" and not find_spec("lightgbm")
                      else eligibility(cfg, version, state))
        items.append({**row, "id": "trained:" + version, "name": f"{algorithm or '训练版本'} · {version[:12]}",
                      "purpose": "prediction", "source": "trained", "enabled": version in enabled,
                      "available": not reason and version in enabled, "reason": reason,
                      "features": contract.get("features"), "horizon": contract.get("horizon"),
                      "timezone": contract.get("timezone"),
                      "universe": contract.get("universe", []), "benchmark": contract.get("benchmark_id")})
    return {"items": items, "reason": None}


def load_version(cfg, version):
    from ..model_registry import get_model, identifier, list_models

    try:
        identifier(version)
    except ValueError:
        raise ServiceError("INVALID_INPUT", "训练模型版本无效") from None
    if not any(row["version"] == version for row in list_models(cfg)):
        raise ServiceError("NOT_FOUND", "此身份无可用的训练版本")
    try:
        manifest, _, row = get_model(cfg, version)
    except (OSError, KeyError, ValueError, TypeError):
        raise ServiceError("MODEL_ARTIFACT_INVALID", "训练产物缺失或完整性校验失败") from None
    if reason := eligibility(cfg, version, row):
        raise ServiceError("MODEL_NOT_READY", reason)
    if manifest["algorithm"] == "lightgbm" and not find_spec("lightgbm"):
        raise ServiceError("NOT_READY", "缺少 LightGBM 推理依赖")
    return manifest, row


def enable(store, owner, version, raw):
    if set(raw) != {"enabled"} or type(raw["enabled"]) is not bool:
        raise ServiceError("INVALID_INPUT", "请设置训练版本的启用状态")
    cfg = configuration(store, owner)
    from ..model_registry import identifier

    try:
        identifier(version)
    except ValueError:
        raise ServiceError("INVALID_INPUT", "训练模型版本无效") from None
    if raw["enabled"]:
        load_version(cfg, version)
    with store.db() as con:
        if raw["enabled"]:
            con.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (enable_key(owner, version), "{}"))
        else:
            con.execute("DELETE FROM state WHERE id=?", (enable_key(owner, version),))
    return {"version": version, "enabled": raw["enabled"]}


def snapshots(store, owner):
    from ..core import connect
    from ..dataset_auth import schema

    cfg = configuration(store, owner)
    with connect(cfg) as con:
        schema(con)
        rows = con.execute("SELECT snapshot_id FROM dataset_authorizations WHERE owner=? ORDER BY recorded_at DESC LIMIT 100", (owner,))
        ids = [row[0] for row in rows]
    result = []
    for snapshot in ids:
        folder = cfg.workspace / "snapshots" / snapshot
        try:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if (folder / "bars.parquet").is_file():
                result.append({key: manifest[key] for key in ("snapshot_id", "start", "end", "synthetic", "row_count")})
        except (OSError, KeyError, ValueError):
            continue
    return result


class PredictionFieldError(ServiceError):
    """Identify a fixed control without echoing user-provided data in an error."""

    def __init__(self, field, code, message):
        super().__init__(code, message)
        self.field = field


def validate_fields(raw):
    labels = {"version": "训练版本", "snapshot": "行情快照", "subject": "标的", "cutoff": "数据截止日"}
    if not isinstance(raw, dict) or set(raw) - {*labels, "horizon"}:
        raise ServiceError("INVALID_INPUT", "请选择版本和快照，填写标的、截止日及预测周期")
    for name, label in labels.items():
        if not isinstance(raw.get(name), str) or not raw[name].strip():
            raise PredictionFieldError(name, "INVALID_INPUT", f"请选择有效的{label}")
    if type(raw.get("horizon")) is not int or raw["horizon"] < 1:
        raise PredictionFieldError("horizon", "INVALID_INPUT", "请重新选择训练版本以获取交易日周期")


def validate_run(store, owner, raw):
    cfg = configuration(store, owner)

    from ..dataset_auth import record
    from ..model_registry import identifier
    validate_fields(raw)
    version, snapshot, subject, cutoff = (raw[field] for field in ("version", "snapshot", "subject", "cutoff"))
    try:
        identifier(snapshot)
    except ValueError:
        raise PredictionFieldError("snapshot", "INVALID_INPUT", "行情快照标识无效") from None
    try:
        if date.fromisoformat(cutoff).isoformat() != cutoff:
            raise ValueError()
    except ValueError:
        raise PredictionFieldError("cutoff", "INVALID_INPUT", "请按 YYYY-MM-DD 填写有效的数据截止日") from None
    manifest, row = load_version(cfg, version)
    with store.db() as con:
        enabled = con.execute("SELECT 1 FROM state WHERE id=?", (enable_key(owner, version),)).fetchone()
    if not enabled:
        raise ServiceError("MODEL_NOT_READY", "请先在模型服务启用此训练版本")
    if record(cfg, snapshot) is None:
        raise PredictionFieldError("snapshot", "FORBIDDEN", "当前身份无此行情快照的使用权")
    folder = cfg.workspace / "snapshots" / snapshot
    if not (folder / "manifest.json").is_file() or not (folder / "bars.parquet").is_file():
        raise PredictionFieldError("snapshot", "PREDICTION_INPUT_UNAVAILABLE", "行情快照文件缺失，请重新登记可用的快照")
    contract = manifest["contract"]
    if raw["horizon"] != contract["horizon"]:
        raise PredictionFieldError("horizon", "INVALID_INPUT", "交易日周期与训练契约不符，请重新选择训练版本")
    if subject not in contract["universe"]:
        raise PredictionFieldError("subject", "INVALID_INPUT", "标的与训练契约不符，请从版本适用范围内选择")
    if cutoff <= manifest["train_label_end"]:
        raise PredictionFieldError("cutoff", "INVALID_INPUT", "数据截止日须晚于模型训练标签结束日")
    zone = ZoneInfo(contract["timezone"])
    now = utcnow().astimezone(zone)
    if date.fromisoformat(cutoff) > now.date():
        raise PredictionFieldError("cutoff", "INVALID_INPUT", "数据截止日不能晚于当前交易日历日期")
    point = min(now, datetime.combine(date.fromisoformat(cutoff), time.max, zone)).isoformat()
    return cfg, manifest, row, point


def run(store, owner, raw, *, persist=True):
    """Run the same authorized inference for previews, without registering a reusable receipt."""
    cfg, manifest, row, point = validate_run(store, owner, raw)

    from ..model_registry import predict_snapshot

    version, snapshot, subject = raw["version"], raw["snapshot"], raw["subject"]
    contract = manifest["contract"]
    try:
        result = predict_snapshot(replace(cfg, top_k=len(contract["universe"])), snapshot, point, version,
                                  allow_demo=row["channel"] == "demo", allow_personal=row["scope"] == "personal", persist=False)
    except ImportError:
        raise ServiceError("NOT_READY", "训练版本缺少运行依赖") from None
    except (OSError, ValueError, KeyError, TypeError):
        raise PredictionFieldError("snapshot", "PREDICTION_INPUT_UNAVAILABLE", "快照不完整、口径不兼容或截止时点缺少有效特征") from None
    item = next((item for item in result["predictions"] if item["security_id"] == subject), None)
    if not item or result["data_date"] <= manifest["train_label_end"]:
        raise PredictionFieldError("subject" if not item else "cutoff", "PREDICTION_INPUT_UNAVAILABLE",
                                   "所选标的缺少晚于训练标签结束日的完整特征")
    now = utcnow()
    snapshot_manifest = json.loads((cfg.workspace / "snapshots" / snapshot / "manifest.json").read_text(encoding="utf-8"))
    result["synthetic"] = result["synthetic"] or bool(snapshot_manifest["synthetic"])
    generated = prediction({
        "schema_version": "1", "prediction_id": PREFIX + uuid4().hex, "subject": subject,
        "generated_at": now.isoformat(), "valid_until": (now + timedelta(days=1)).isoformat(),
        "horizon": {"value": contract["horizon"], "unit": "trading_days"}, "model_version": version,
        "synthetic": result["synthetic"], "value": item["score"], "value_unit": "模型排序分数",
        "metrics": {"registry_rank": result["predictions"].index(item) + 1, "registry_universe": result["feature_complete_securities"]},
    })
    provenance = {key: result[key] for key in ("model_version", "snapshot", "cutoff", "data_date", "channel",
                                              "contract_id", "synthetic", "training_performed")}
    provenance.update(algorithm=manifest["algorithm"], horizon=generated["horizon"])
    answer = {"prediction": generated, "source": provenance}
    if persist:
        with store.db() as con:
            con.execute("INSERT INTO state VALUES (?,?)", (owner + ":" + generated["prediction_id"], json.dumps(answer)))
    return answer


def verify(store, owner, generated):
    if not generated["prediction_id"].startswith(PREFIX):
        return None
    with store.db() as con:
        row = con.execute("SELECT body FROM state WHERE id=?", (str(owner) + ":" + generated["prediction_id"],)).fetchone()
    if row is None:
        raise ServiceError("FORBIDDEN", "当前身份无权使用此训练预测结果")
    saved = json.loads(row[0])
    if saved["prediction"] != generated:
        raise ServiceError("INVALID_INPUT", "已生成的训练预测被修改，请重新生成或使用原结果")
    return saved["source"]


def prepare_basis(store, owner, raw_prediction, raw_definition):
    """Shared by read-only preview and admission. Never register a forecast here."""
    from ..agent_service.forecast_contracts import definition

    predicted = prediction(raw_prediction)
    receipt = verify(store, owner, predicted)
    basis = definition(raw_definition, predicted, utcnow()) if raw_definition is not None else None
    return predicted, basis, receipt


def validate_material(store, owner, body):
    """Read-only preview. Task admission and later tool enrichment recheck their own inputs."""
    from ..agent_service.charts import chart_data
    from ..agent_service.contracts import FieldError, context, keys
    from .workflow_tools import check_forecast_facts, material_summary

    keys(body, ("prediction",), ("evaluation_definition", "context", "chart_data", "historical"))
    historical = body.get("historical", False)
    if type(historical) is not bool:
        raise FieldError("historical", "历史口径标记须为布尔值")
    p, basis, _ = prepare_basis(store, owner, body["prediction"], body.get("evaluation_definition"))
    if not {"context", "chart_data", "historical"}.intersection(body):
        return {"valid": True}
    facts = (context(body.get("context"), p["subject"]) or {}).get("facts", [])
    state = {"request": {"prediction": p, "evaluation_definition": basis},
             "facts": facts, "series": chart_data(body.get("chart_data"), p)}
    if basis or historical:
        check_forecast_facts(state)
    return {"valid": True, "material": material_summary(state)}


def reusable(store, owner):
    """Only return valid prediction inputs from the owner's recent professional runs."""
    from .modes import PROFESSIONAL, TASK_MODE_SQL

    with store.db() as con:
        rows = con.execute(f"""
            SELECT t.id, json_extract(t.body,'$.status.timestamp'),
                   json_extract(t.body,'$.artifacts[0].parts[0].data.analysis.prediction')
            FROM tasks t JOIN memory_tasks m ON m.task=t.id
            WHERE m.owner=? AND {TASK_MODE_SQL}=? AND json_extract(t.body,'$.contextId')=t.id
              AND json_extract(t.body,'$.status.state')='completed'
              AND json_type(t.body,'$.artifacts[0].parts[0].data.analysis.prediction')='object'
            ORDER BY t.rowid DESC LIMIT 30
            """, (owner, PROFESSIONAL)).fetchall()
    items = []
    for tid, completed_at, raw in rows:
        try:
            value = prediction(json.loads(raw))
            verify(store, owner, value)
        except ServiceError:
            continue
        items.append({"task_id": tid, "completed_at": completed_at, "prediction": value})
    return items
