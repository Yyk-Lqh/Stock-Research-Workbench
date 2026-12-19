"""在 check_installed_wheel 的隔离解释器中生成并核对上轮合成历史。"""
import hashlib
import importlib.util
import json
import sys
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import stock_predict_mailer
from stock_predict_mailer.agent_service.adapters import MockPredictionAdapter
from stock_predict_mailer.agent_service.config import load
from stock_predict_mailer.agent_service.contracts import utcnow
from stock_predict_mailer.agent_service.forecast_archive import ForecastArchive
from stock_predict_mailer.control.orchestrator import Orchestrator, a2a_task
from stock_predict_mailer.control.store import Store
from stock_predict_mailer.control.workflow_chat import WorkflowChat
from stock_predict_mailer.operations import schema_planning

ROOT = Path.cwd()
APP = ROOT / "app"
CONFIG = ROOT / "agent.toml"


def files(folder):
    return {str(file.relative_to(folder)): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in folder.rglob("*") if file.is_file()}


def record(store, owner):
    issued = utcnow().replace(microsecond=0) - timedelta(hours=3)
    target = (issued + timedelta(hours=1)).isoformat()
    prediction = {"schema_version": "1", "prediction_id": "wheel-archive", "subject": "600519.SH",
                  "generated_at": issued.isoformat(), "valid_until": (issued + timedelta(minutes=30)).isoformat(),
                  "horizon": {"value": 1, "unit": "hours"}, "model_version": "local-wheel-check",
                  "synthetic": True, "direction": "up", "value": 110, "value_unit": "CNY"}
    definition = {"schema_version": "1", "target_at": target, "timezone": "Asia/Shanghai", "metric": "close_unadjusted",
                  "unit": "CNY", "flat_tolerance": .1,
                  "reference": {"value": 100, "source": "合成参考", "observed_at": issued.isoformat(),
                                "available_at": issued.isoformat(), "synthetic": True}}
    archive = ForecastArchive(APP)
    saved = archive.register(prediction, definition, now=issued + timedelta(seconds=5))["record"]
    key = saved["forecast_id"]
    observation = {"schema_version": "1", "subject": prediction["subject"], "metric": definition["metric"],
                   "unit": "CNY", "value": 112, "observed_at": target, "available_at": target,
                   "source": "合成观测", "synthetic": True}
    result = archive.evaluate(key, observation)
    assert result["persisted"]
    tid = "wheel-history"
    analysis = {"prediction": saved["prediction"], "forecast_evidence": {k: v for k, v in saved.items() if k != "prediction"}}
    store.task(tid, a2a_task(tid, "completed", mode="standard", result={"analysis": analysis}))
    store.append_event(tid, {"kind": "forecast", "forecast_id": key, "forecast_record_id": saved["integrity_id"]})
    with store.db() as con:
        con.execute("INSERT INTO memory_tasks VALUES (?,?,?)", (tid, owner, ""))
    return {"forecast": key, "integrity": saved["integrity_id"], "evaluation": result["evaluation"]["evaluation_id"]}


def finished(engine, task):
    end = time.monotonic() + 20
    while task["id"] in engine.active and time.monotonic() < end:
        time.sleep(.02)
    assert task["id"] not in engine.active and engine.store.task(task["id"])["status"]["state"] == "completed"
    return task["id"]


def seed():
    assert not importlib.util.find_spec("stock_predict_mailer.control.forecast_review")
    assert not APP.exists()
    with CONFIG.open("x", encoding="utf-8") as config:
        config.write('workspace="app"\n[mail]\ntransport="file"\nsender="preview@example.invalid"\n')
    engine = Orchestrator(Store(APP))
    chat = WorkflowChat(engine)
    owner, other = (engine.memory.create_owner() for _ in range(2))
    user = owner["owner"]
    ids = record(engine.store, user)
    ordinary = {"prediction": MockPredictionAdapter().fetch(), "complexity": "simple",
                "conversation_id": engine.memory.new(user)["id"], "submission_id": "wheel-analysis"}
    task = finished(engine, engine.submit(ordinary, user))
    graph = {"version": 2, "nodes": [
        {"id": "start", "data": {"type": "input", "label": "开始", "config": {"fields": []}}},
        {"id": "end", "data": {"type": "output", "label": "结束", "config": {"template": "合成记录", "format": "text"}}}],
        "edges": [{"source": "start", "target": "end", "output": "value"}]}
    flow = chat.save(user, {"name": "升级前的流程", "graph": graph})
    professional = {"revision": flow["revision"], "key": "wheel-workflow", "message": "合成演练", "parameters": {}}
    run = finished(engine, chat.submit(user, flow["id"], professional))
    return dict(ids, owner=owner, other=other, ordinary=ordinary, task=task, professional=professional,
                flow=flow["id"], run=run, archives=files(APP / "forecasts"))


def verify(data, expected):
    from stock_predict_mailer.control import forecast_review, forecast_views

    cfg = load(CONFIG)
    before = files(APP)
    plan = schema_planning.plan(cfg, crawler_workspace=ROOT / "crawler")
    assert plan["ready"] and plan["source_writes"] == 0, [(db["store"], db["state"]) for db in plan["databases"]]
    assert plan["state"] == expected
    rehearsal = schema_planning.plan(cfg, crawler_workspace=ROOT / "crawler", rehearse=True, expected_plan=plan["plan_id"])
    assert rehearsal["source_writes"] == 0 and rehearsal["rehearsal"]
    assert all(db["target_verified"] for db in rehearsal["rehearsal"])
    assert before == files(APP), "预检或演练改动了来源库"
    with patch.object(Orchestrator, "_launch", side_effect=AssertionError("升级后重复启动了旧执行")):
        engine = Orchestrator(Store(APP))
        chat = WorkflowChat(engine)
        for identity in (data["owner"], data["other"]):
            assert engine.memory.owner(identity["key"]) == identity["owner"]
        user = data["owner"]["owner"]
        assert finished(engine, engine.submit(data["ordinary"], user)) == data["task"]
        assert finished(engine, chat.submit(user, data["flow"], data["professional"])) == data["run"]
    assert chat.get(user, data["flow"])["revision"] == data["professional"]["revision"]
    store = engine.store
    page = forecast_review.review(store, user, {"review": ["1"]})
    item, = page["items"]
    assert item["forecast_id"] == data["forecast"] and item["forecast_record_id"] == data["integrity"]
    assert item["evaluation_count"] == 1 and item["latest_metrics"]["absolute_error"] == 2
    receipt, = forecast_views.detail(store, "wheel-history", scope=(user, "standard"))["evaluations"]
    assert receipt["evaluation_id"] == data["evaluation"]
    assert data["archives"] and files(APP / "forecasts") == data["archives"]
    other = forecast_review.review(store, data["other"]["owner"], {"review": ["1"]})
    assert other["total"] == 0
    with store.db() as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert con.execute("SELECT count(*) FROM tasks").fetchone() == (3,)
        assert con.execute("SELECT count(*) FROM state WHERE id GLOB 'task-owner:v1:*'").fetchone() == (3,)
        assert con.execute("SELECT count(*) FROM state WHERE id GLOB 'task-submit:v1:*' AND id!='task-submit:v1:indexed'").fetchone() == (2,)
    print(f"结构预演 {plan['state']} · 源写入 0 · 身份 2 · 任务 3 · 旧评价 1 · 追加执行 0 · 完整性通过")


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or ROOT.name != "history" or
            not ROOT.parent.name.startswith("workbench-wheel-") or sys.stdout.isatty() and sys.argv[1:] == ["seed"]):
        raise SystemExit("请通过 check_installed_wheel.py --offline --upgrade 运行")
    assert Path(stock_predict_mailer.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    if sys.argv[1:] == ["seed"]:
        sys.stdout.buffer.write(json.dumps(seed(), allow_nan=False).encode("utf-8"))
    elif len(sys.argv) == 3 and sys.argv[1] == "verify":
        verify(json.load(sys.stdin.buffer), sys.argv[2])
    else:
        raise SystemExit(2)
