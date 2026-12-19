"""在一次性测试工作区重放业务链路，保留合成任务及脱敏回执。"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "01-market": "test_workflow_tool_contract.WorkflowToolContractTests.test_stock_projection_chart_and_workspace_shutdown",
    "02-research": "test_workflow_research.ResearchWorkflowTests.test_full_research_resumes_merges_evidence_and_replays_chart",
    "03-07-review": "test_prediction_analysis.PredictionAnalysisTests.test_copy_review_restart_and_history_keep_paired_sample_and_one_delivery",
    "04-recovery": "test_workflow_tool_recovery.ToolRecoveryTests.test_retry_then_backup_and_manual_supplement_once",
    "05-06-permissions": "test_workflow_tool_contract.WorkflowToolContractTests.test_stdio_discover_review_debug_run_revoke_restore_and_endpoint_change",
    "08-workspaces": "test_mode_isolation.ModeIsolationTests.test_two_live_workspaces_scope_models_knowledge_tasks_and_history",
    "08-modes": "test_mode_isolation.ModeIsolationTests.test_conversations_and_tasks_enforce_mode_and_keep_global_history",
    "09-readonly-get": "test_openapi_get.GetWorkflowTests.test_get_from_workflow_agent_history_and_revocation",
    "10-execution-chain": "test_workflow_tool_recovery.ToolRecoveryTests.test_exhausted_then_real_backup_only",
    "11-cancel": "test_workflow_chat.WorkflowChatTests.test_cancel_retry_and_legacy_version_matching",
    "12-backup": "test_workspace_backup.BackupTests.test_concurrent_predictions_history_and_quiesced_backup",
    "13-roles": "test_control.OrchestrationTests.test_parallel_children_share_budget_keep_context_and_merge_in_plan_order",
    "14-cancel-roles": "test_control.OrchestrationTests.test_cancel_drains_parallel_children_and_skips_merge",
    "15-role-tools": "test_role_tools.RoleToolTests.test_parallel_scoped_facts_and_merge",
    "16-role-limit": "test_role_tools.RoleToolTests.test_one_role_exhausted_other_roles_and_merge_still_run",
    "17-role-timeout": "test_role_tools.RoleToolTests.test_role_timeout_covers_mcp_and_does_not_discard_sibling",
    "18-cancel-workers": "test_role_tools.RoleToolTests.test_concurrent_cancellation_drains_all_workers_and_reopens_slots",
    "19-contract-approval": "test_workflow_dependencies.DependencyTests.test_changed_contract_preserves_pending_approval_until_restored",
    "20-knowledge-cutoff": "test_forecast_tasks.TaskFlowTests.test_prediction_uses_only_the_document_available_at_issue",
    "21-industry": "test_workflow_library.TemplateLibraryTests.test_industry_template_copy_receipt_and_history",
    "22-daily-review": "test_workflow_library.TemplateLibraryTests.test_daily_review_copy_coverage_and_replay",
    "23-watchlist": "test_personal_watchlist.WatchlistTests.test_restart_conflict_and_isolation",
    "24-research": "test_recent_research.RecentResearchTests.test_report_replay_conversation_removal_and_fallback",
    "31-analysis-check": "test_expert_installation_tools.ExpertInstallationTests.test_preview_uses_the_same_contract_as_submission_without_discovering_or_calling",
    "30-common-tools": "test_tool_history.ToolHistoryTests.test_common_tools_receipts",
    "29-sources": "test_market_sources.MarketSourceTests.test_source_receipts",
    "28-home": "test_report_center.ReportCenterTests.test_research_home_receipts",
    "27-compare": "test_report_comparison.ComparisonTests.test_comparison_receipts",
    "26-stock": "test_stock_lookup.StockLookupTests.test_lookup_receipts",
    "25-reports": "test_report_center.ReportCenterTests.test_report_archive_receipts",
    "32-forecast-queue": "test_forecast_journey.ForecastJourneyTests.test_personal_queue",
    "33-observation": "test_forecast_journey.ForecastJourneyTests.test_structured_observation",
    "34-forecast-access": "test_forecast_journey.ForecastJourneyTests.test_replays_and_access",
    "35-forecast-stats": "test_forecast_journey.ForecastJourneyTests.test_paired_statistics",
    "36-market-observation": "test_market_observation.MarketObservationTests.test_approved_day_only_preview_confirm_and_replay",
    "08-owners": "test_mode_isolation.ModeIsolationTests.test_workflow_trigger_settings_and_replay_are_scoped_to_owner_and_mode",
}


PRIVATE = ("secret", "token", "password", "key", "cookie", "authorization", "reasoning_content",
           "recipient", "preview_id", "candidate_id", "_path", "__rendered_content", "owner")
ADDRESS = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+")


def clean(obj):
    if isinstance(obj, (list, tuple)):
        return [clean(item) for item in obj]
    if isinstance(obj, dict):
        return {key: clean(value) for key, value in obj.items()
                if not any(part in key.lower() for part in PRIVATE)}
    if isinstance(obj, str) and "@" in obj:
        return ADDRESS.sub("[地址已隐藏]", obj)
    return obj


def forecast_receipt(request, response):
    """Retain the matched IDs and scores without logging observation input or credentials."""
    if not response.is_success:
        return {"error": response.json()["error"]["code"]}
    body = response.json()
    if request.url.path == "/api/forecasts":
        return {"filter": dict(request.url.params), "result": body}
    fields = ("state", "persisted", "forecast_id", "forecast_record_id", "observation_id", "as_of", "metrics",
              "quality", "collected_at", "fallback")
    receipt = {key: body[key] for key in fields if key in body}
    if "record" in body:
        receipt["forecast_id"] = body["record"]["forecast_id"]
        receipt["evaluation_ids"] = [row["evaluation_id"] for row in body["evaluations"]]
    if "evaluation" in body:
        receipt.update({key: body["evaluation"][key] for key in ("evaluation_id", "evaluated_at", "metrics")})
    return receipt


def collect(case, folder):
    from stock_predict_mailer.control.store import Store

    calls, runs, stores = [], {}, {}
    store_task = Store.task

    def record_store(store, tid, value=None, **options):
        task = store_task(store, tid, value, **options)
        if value is not None:
            stores[tid] = store
        return task
    original = httpx.Client.send

    def capture(client, request, **options):
        response = original(client, request, **options)
        path = request.url.path
        tool_read = path == "/api/memory/tools/history" and request.method == "GET"
        preview = path == "/api/memory/tools/preview" and request.method == "POST"
        forecast = path == "/api/forecasts" or path.startswith("/api/tasks/") and path.endswith((
            "/forecast", "/forecast/preview", "/forecast/evaluate", "/forecast/market-observation"))
        if request.url.host != "127.0.0.1" or not (forecast or preview or tool_read or path.startswith((
                "/api/tasks", "/api/workflows/", "/api/mcp/", "/api/memory/watchlist"))):
            return response
        item = {"port": request.url.port, "path": path, "method": request.method, "status": response.status_code, "mode": request.headers.get("X-Analysis-Mode")}
        if request.method == "POST" and (path == "/api/tasks" or path.endswith(("/runs", "/continue"))):
            item["input"] = request.read().decode("utf8")
            item["input"] = json.loads(item["input"])
        if preview and response.is_success:
            item["checks"] = response.json()["checks"]
        if tool_read and response.is_success:
            item["filter"] = dict(request.url.params)
            item["history"] = response.json()
        if path == "/api/memory/watchlist" and response.is_success:
            item["watchlist"] = response.json()
        summaries = ("/api/tasks/research", "/api/tasks/reports", "/api/tasks/stock", "/api/tasks/compare")
        if path in summaries and response.is_success:
            item[path.rsplit("/", 1)[-1]] = response.json()
        if forecast:
            item["forecast"] = forecast_receipt(request, response)
        if forecast or tool_read or request.method != "GET" or not response.is_success or path in ("/api/memory/watchlist", *summaries) or path.endswith("/report"):
            calls.append(item)
        if response.status_code == 202 and not path.endswith("/continue"):
            item["id"] = response.json().get("id")
        if path.startswith("/api/tasks/") and path.count("/") == 3 and request.method == "GET" and response.is_success:
            task = response.json()
            if task.get("status", {}).get("state") in ("completed", "failed", "canceled"):
                tid = task["id"]
                if tid not in runs:
                    events = []
                    server = getattr(case, "servers", {}).get(request.url.port, getattr(case, "server", None))
                    store = stores.get(tid) or server.store
                    while chunk := store.events(tid, events[-1]["seq"] if events else 0):
                        events.extend(chunk)
                    runs[tid] = {"state": task["status"]["state"], "events": events, "result": task.get("artifacts"),
                                 "nodes": [event for event in events if event["kind"] == "node_result"]}
        return response

    def collect_stored_tasks():
        for tid, store in list(stores.items()):
            task = store_task(store, tid)
            events = store.events(tid)
            runs[tid] = {"state": task["status"]["state"], "events": events, "result": task.get("artifacts"),
                         "nodes": [event for event in events if event["kind"] == "step"]}

    if case.id().startswith(("test_control.OrchestrationTests.", "test_role_tools.RoleToolTests.", "test_forecast_tasks.TaskFlowTests.")):
        setup = case.setUp

        def prepare():
            setup()
            case.addCleanup(collect_stored_tasks)

        case.setUp = prepare
    with patch.object(httpx.Client, "send", capture), patch.object(Store, "task", record_store):
        result = unittest.TextTestRunner(verbosity=2).run(case)
    ok = result.wasSuccessful() and not result.skipped
    evidence = {"synthetic": True, "test": case.id(), "passed": ok, "requests": calls, "runs": runs}
    folder.write_text(json.dumps(clean(evidence), ensure_ascii=False, indent=2), encoding="utf8")
    return ok


def main():
    sys.path.insert(0, str(ROOT / "tests"))
    (ROOT / ".tmp").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=ROOT / ".tmp", prefix="scenarios-"))
    print("合成数据验收记录", folder, flush=True)
    results = []
    for label, name in CASES.items():
        suite = unittest.defaultTestLoader.loadTestsFromName(name)
        case, = suite
        results.append(collect(case, folder / (label + ".json")))
    return int(not all(results))


if __name__ == "__main__":
    raise SystemExit(main())
