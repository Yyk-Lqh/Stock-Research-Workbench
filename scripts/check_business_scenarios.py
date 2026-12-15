"""在一次性测试工作区重放业务链路，保留合成任务及脱敏回执。"""
import json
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
    "08-owners": "test_mode_isolation.ModeIsolationTests.test_workflow_trigger_settings_and_replay_are_scoped_to_owner_and_mode",
}


def clean(obj):
    if isinstance(obj, list):
        return [clean(item) for item in obj]
    if isinstance(obj, dict):
        return {key: clean(value) for key, value in obj.items()
                if not any(part in key.lower() for part in ("secret", "token", "password", "key", "cookie", "authorization", "reasoning_content"))}
    return obj


def collect(case, folder):
    calls, runs = [], {}
    original = httpx.Client.send

    def capture(client, request, **options):
        response = original(client, request, **options)
        path = request.url.path
        if request.url.host != "127.0.0.1" or not path.startswith(("/api/tasks", "/api/workflows/", "/api/mcp/")):
            return response
        item = {"port": request.url.port, "path": path, "method": request.method, "status": response.status_code, "mode": request.headers.get("X-Analysis-Mode")}
        if request.method == "POST" and (path == "/api/tasks" or path.endswith(("/runs", "/continue"))):
            item["input"] = request.read().decode("utf8")
            item["input"] = json.loads(item["input"])
        if request.method != "GET" or not response.is_success:
            calls.append(item)
        if response.status_code == 202 and not path.endswith("/continue"):
            item["id"] = response.json().get("id")
        if path.startswith("/api/tasks/") and path.count("/") == 3 and request.method == "GET" and response.is_success:
            task = response.json()
            if task.get("status", {}).get("state") in ("completed", "failed", "canceled"):
                tid = task["id"]
                if tid not in runs:
                    events = []
                    server = getattr(case, "servers", {}).get(request.url.port, case.server)
                    while chunk := server.store.events(tid, events[-1]["seq"] if events else 0):
                        events.extend(chunk)
                    runs[tid] = {"state": task["status"]["state"], "events": events, "result": task.get("artifacts"),
                                 "nodes": [event for event in events if event["kind"] == "node_result"]}
        return response

    with patch.object(httpx.Client, "send", capture):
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
