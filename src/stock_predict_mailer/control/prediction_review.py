"""Owner review of the frozen prediction report before its optional terminal delivery."""
from ..agent_service.analysis import identity
from ..agent_service.charts import chart_svg
from ..agent_service.contracts import ServiceError, instant, prediction, utcnow
from ..agent_service.reporting import render
from ..mail_core.bindings import mcp_profile, profile
from .modes import PROFESSIONAL, require_mode, task_mode

DIALOG = "prediction_review"
DURATIONS = (900, 3600, 86400)


def review_node(graph):
    return next((node["id"] for node in graph["nodes"] if node["data"].get("type") == "delivery"
                 and "review_seconds" in node["data"].get("config", {})), None)


def route(store, policy, selected=None):
    if policy["transport"] == "mcp":
        selected = selected or mcp_profile(store, policy)
        server = store.get("mcp", selected["server_id"])
        tool = selected["tool"]
        if not server["enabled"] or tool not in server["allowed_tools"] or server["effects"].get(tool) != "email":
            raise ServiceError("PERMISSION_DENIED", "MCP 邮件工具授权已撤销")
    else:
        selected = profile(policy)
    return identity([policy["sender"], selected])


def check_route(store, policy, expected, selected=None):
    if route(store, policy, selected) != expected:
        raise ServiceError("MAIL_ENDPOINT_CHANGED", "发件人或投递端点已变化，请跳过并重新运行")


def check_authorization(store, request, runner):
    policy = store.settings()["mail"]
    prediction(request["prediction"])
    if (request["prediction"]["synthetic"] and not policy["allow_synthetic"]
            or not all(address in policy["recipient_allowlist"] for address in request["recipients"])):
        raise ServiceError("PERMISSION_DENIED", "收件人或合成报告的授权已变化，请核对邮件设置")
    check_route(store, policy, runner["route"])


def park(engine, key, data, state, settings, budget, progress):
    request = state["request"]
    policy = settings["mail"]
    p = request["prediction"]
    # A review cannot extend the original prediction's validity or freshness.
    deadline = min(instant(p["valid_until"]).timestamp(), instant(p["generated_at"]).timestamp() + 86400)
    seconds = min(data["config"]["review_seconds"], int(deadline - utcnow().timestamp()))
    if seconds <= 0:
        raise ServiceError("STALE_RESULT", "预测已过期，请重新生成后复核")
    runner = {"node": key, "route": route(engine.store, policy),
              "result": {name: state.get(name) for name in ("analysis", "report_path", "conflicts", "knowledge")}}
    check_authorization(engine.store, request, runner)
    form = {"dialog": DIALOG, "wait_seconds": seconds, "expires_at": deadline, "fields": [],
            "prompt": "请核对预测报告和收件人。跳过或超时将保留报告，不投递邮件。",
            "actions": [{"id": "skip", "label": "仅保留报告", "style": "secondary"},
                        {"id": "revise", "label": "退回修改", "style": "secondary"},
                        {"id": "reject", "label": "拒绝投递", "style": "secondary"},
                        {"id": "send", "label": "确认模拟投递" if policy["transport"] == "file" else "确认发送邮件",
                         "style": "primary"}]}
    progress.reserve_step()
    engine.park_workflow(key, data["label"], form, request, settings, runner, budget, progress)


def preview(engine, tid, owner):
    with engine.lock:
        if not owner or engine.memory.task_owner(tid) != owner:
            raise ServiceError("FORBIDDEN", "仅运行所有者可以查看待复核报告")
        require_mode(task_mode(engine.store.task(tid)), PROFESSIONAL)
        pending = engine.pauses.get(tid)
        if not pending or pending.response is not None or pending.expires <= utcnow().timestamp():
            raise ServiceError("NOT_READY", "此任务当前没有待复核的报告")
        state = engine.pauses.checkpoint(pending)
        if state.get("dialog") != DIALOG:
            raise ServiceError("NOT_READY", "此任务没有预测报告复核步骤")
    analysis = state["runner"]["result"]["analysis"]
    policy = state["settings"]["mail"]
    return {"request_id": pending.request_id, "analysis_id": analysis["analysis_id"],
            "recipients": state["request"]["recipients"], "transport": policy["transport"], "sender": policy["sender"],
            "synthetic": analysis["prediction"]["synthetic"], "report": render(analysis)[0],
            "charts": [{"title": chart["title"], "caption": chart["caption"], "svg": chart_svg(chart)}
                       for chart in analysis.get("charts", [])]}


async def resume(engine, spec, state, budget, progress):
    runner, request = state["runner"], state["request"]
    key, result = runner["node"], runner["result"]
    data = next(node["data"] for node in spec["graph"]["nodes"] if node["id"] == key)
    action = state["answer"]["@action"]
    if state["dialog"] != DIALOG or action not in ("send", "skip", "timeout", "revise", "reject"):
        raise ServiceError("WORKFLOW_CHECKPOINT_INVALID", "预测报告复核记录无效")
    progress.emit("delivery_review", step=key, action=action, analysis_id=result["analysis"]["analysis_id"])
    receipt = None
    if action == "send":
        with progress.step(key, data["label"], count=False, source="复核后的邮件交付"):
            check_authorization(engine.store, request, runner)
            receipt = await deliver(engine, result["analysis"], request, budget, progress, key, expected=runner["route"])
    else:
        reason = {"timeout": "等待复核超时，已保留报告", "skip": "用户选择仅保留报告",
                  "revise": "已退回，保留原报告。请修改输入后重新运行并复核。", "reject": "已拒绝投递，保留原报告"}[action]
        progress.emit("step", step=key, label=data["label"], status="skipped", reason=reason)
    progress.emit("node_result", step=key, label=data["label"], status="completed" if receipt else "skipped",
                  summary={"mail_status": receipt["status"] if receipt else None, "review": action,
                           "analysis_id": result["analysis"]["analysis_id"]})
    return {**result, "children": [], "usage": budget.snapshot(), "mail": receipt}


async def deliver(engine, analysis, request, budget, progress, key, *, expected=None):
    try:
        options = {"expected": expected} if expected else {}
        receipt = await engine.notify_many(analysis, request["recipients"], budget, progress, step=key, **options)
    except ServiceError as exc:
        status = {"MAIL_UNCERTAIN": "uncertain", "CANCELLED": "canceled"}.get(exc.code, "failed")
        progress.emit("mail", step=key, label=exc.message, status=status, code=exc.code)
        raise
    progress.emit("mail", step=key, label=f"邮件状态：{receipt['status']}", status=receipt["status"])
    return receipt
