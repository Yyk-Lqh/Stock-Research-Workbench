"""在一次性测试工作区重放业务链路，仅保留固定字段的合成验收回执。"""
import argparse
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from functools import wraps
from pathlib import Path
from unittest.mock import patch

import httpx

if __package__:
    from .business_scenario_receipts import ScenarioReceipt, legacy_projection
else:
    from business_scenario_receipts import ScenarioReceipt, legacy_projection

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
    "37-watchlist-schedule": "test_workflow_trigger_business.TriggerBusinessTests.test_copied_watchlist_runs_once_at_grace_boundary_then_skips_an_expired_day",
    "38-watchlist-basis": "test_workflow_template_integrity.ComparableTemplatesTests.test_watchlist_accepts_aligned_backward_adjustment_only_when_all_three_match",
    "39-joint-review": "test_workflow_joint_review.JointReviewTests.test_two_independent_perspectives_require_owner_and_survive_restart_without_new_calls",
    "40-joint-rejection": "test_workflow_joint_review.JointReviewTests.test_no_consensus_is_published_if_returned_unchecked_or_timed_out",
    "41-joint-failure": "test_workflow_joint_review.JointReviewTests.test_second_model_failure_never_reaches_approval_or_delivers_the_first_opinion",
    "42-trigger-revocation": "test_workflow_trigger_business.TriggerBusinessTests.test_revoking_tool_permission_blocks_both_a_scheduled_slot_and_a_reserved_event",
    "43-subgraph-replay": "test_workflow_replay_integrity.WorkflowIntegrityTests.test_replay_counts_parallel_subgraph_retries_and_recoveries_without_outputs",
    "44-replay-lost-binding": "test_workflow_replay_integrity.WorkflowIntegrityTests.test_matching_import_id_cannot_claim_a_task_after_its_owner_binding_is_lost",
    "45-replay-reassignment": "test_workflow_replay_integrity.WorkflowIntegrityTests.test_matching_revision_cannot_claim_a_task_after_reassignment",
    "46-knowledge-versions": "test_knowledge_point_in_time.KnowledgePointInTimeTests.test_same_day_versions_selected_by_availability_even_if_imported_backwards",
    "47-knowledge-row-time": "test_knowledge_point_in_time.KnowledgePointInTimeTests.test_row_time_excludes_late_and_invalid_values_in_both_retrieval_modes",
    "48-knowledge-deletion": "test_knowledge_point_in_time.KnowledgePointInTimeTests.test_pending_delete_blocks_citation_and_deleting_current_does_not_restore_older_hits",
    "49-knowledge-revalidation": "test_knowledge_point_in_time.KnowledgePointInTimeTests.test_rag_rechecks_before_and_after_generation_and_clears_stale_response",
    "50-retired-attachments": "test_workflow_replay_integrity.WorkflowIntegrityTests.test_retired_file_is_rejected_on_admission_extraction_and_property_lookup",
    "51-task-reassignment": "test_task_submission_integrity.AdmissionTests.test_reassigned_binding_is_hidden_from_reports_and_tools",
    "52-task-no-relaunch": "test_task_submission_integrity.AdmissionTests.test_deleted_or_corrupt_receipt_never_relaunches",
    "53-submission-rollback": "test_task_submission_integrity.AdmissionTests.test_duplicate_claim_rolls_back_task_turn_and_conversation",
    "54-plugin-lifecycle": "test_workbench_plugin_lifecycle.WorkbenchPluginLifecycleTests.test_versioned_openapi_install_review_change_rollback_revoke_and_replay",
    "55-node-document": "test_workflow_node_services.NodeServiceTests.test_document_to_extract_to_code_replays_and_refuses_retired_source",
    "56-node-http": "test_workflow_node_services.NodeServiceTests.test_controlled_http_to_extract_to_template_replays_and_refuses_revoked_target",
    "57-node-recovery": "test_workflow_node_services.NodeServiceTests.test_failed_tool_rechecks_backup_on_approval_and_replays_without_new_calls",
    "58-node-prediction": "test_workflow_node_prediction_chain.PredictionChainTests.test_system_prediction_replays_one_archive_one_report_and_one_simulated_delivery",
    "59-node-checks": "test_workflow_node_prediction_chain.PredictionChainTests.test_six_registered_tools_read_only_authorized_evidence_and_replay_their_results",
    "60-node-upgrade": "test_workflow_node_legacy.LegacyNodeTests.test_upgraded_named_output_preserves_original_run_and_pinned_trigger",
    "61-node-legacy": "test_workflow_node_legacy.LegacyNodeTests.test_unmapped_cards_remain_drafts_until_explicit_replacement_and_reopen",
    "62-node-template": "test_workflow_template_preview.TemplatePreviewTests.test_preview_matches_saved_run_for_loops_aliases_escaping_and_explicit_references",
    "63-node-renderers": "test_workflow_node_renderers.PredictionRendererTests.test_report_revisions_reopen_original_artifacts_without_rerunning_plugins_or_mail",
    "64-node-review-artifacts": "test_workflow_node_renderers.PredictionRendererTests.test_review_and_simulated_delivery_keep_the_same_archived_report_and_charts",
    "65-node-queue": "test_workflow_node_renderers.PredictionRendererTests.test_approval_blocks_stale_pending_mail_without_overwriting_the_queue",
    "66-node-roles": "test_workflow_node_renderers.PredictionRendererTests.test_role_review_keeps_disagreement_failed_evidence_and_uncertainty_out_of_facts",
    "67-node-context": "test_workflow_node_renderers.PredictionRendererTests.test_context_timeout_retries_only_within_policy_and_never_invents_facts",
}


def clean(obj):
    """Read-only compatibility projection for the original receipt tests."""
    return legacy_projection(obj)


def forecast_receipt(request, response):
    """Project one response. A full exercise shares one correlation key across its requests."""
    receipt = ScenarioReceipt()
    receipt.request(request, response)
    return receipt.requests[0].get("forecast", {}) if receipt.requests else {}


class _Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.subtests = 0

    def addSubTest(self, test, subtest, err):
        self.subtests += 1
        super().addSubTest(test, subtest, err)


def _observe(receipt, cls, method, name):
    original = getattr(cls, method)

    @wraps(original)
    def observed(*args, **kwargs):
        try:
            value = original(*args, **kwargs)
        except Exception as exc:
            receipt.operation(name, error=exc)
            raise
        receipt.operation(name, value)
        return value

    return patch.object(cls, method, observed)


def collect(case, folder):
    from stock_predict_mailer.control.orchestrator import Orchestrator
    from stock_predict_mailer.control.store import Store
    from stock_predict_mailer.control.workflow_schedule import WorkflowSchedule
    from stock_predict_mailer.private_knowledge.service import Knowledge

    name = case.id()
    if name not in CASES.values():
        raise ValueError("只允许运行已登记的本地演练")
    if folder.exists():
        raise FileExistsError("演练回执已存在")
    receipt = ScenarioReceipt()
    store_task, store_event, send = Store.task, Store.append_event, httpx.Client.send

    def record_store(store, tid, value=None, **options):
        task = store_task(store, tid, value, **options)
        if value is not None:
            receipt.task(task)
        return task

    def record_event(store, tid, value):
        result = store_event(store, tid, value)
        receipt.event(tid, value)
        return result

    def capture(client, request, **options):
        if request.url.host not in ("127.0.0.1", "::1", "localhost") or request.url.port == 8767:
            raise RuntimeError("仅允许临时回环服务")
        response = send(client, request, **options)
        receipt.request(request, response)
        return response

    result = _Result()
    # The unittest traceback, fixture prints and subtest parameters may include
    # request bodies, headers and local paths. Only fixed counters leave this scope.
    with ExitStack() as stack:
        sink = stack.enter_context(open(os.devnull, "w", encoding="utf8"))
        stack.enter_context(redirect_stdout(sink))
        stack.enter_context(redirect_stderr(sink))
        stack.enter_context(patch.object(httpx.Client, "send", capture))
        stack.enter_context(patch.object(Store, "task", record_store))
        stack.enter_context(patch.object(Store, "append_event", record_event))
        stack.enter_context(_observe(receipt, Orchestrator, "submit", "submit"))
        stack.enter_context(_observe(receipt, WorkflowSchedule, "status", "schedule"))
        for method in ("search", "citation", "retire", "delete", "check_hits"):
            stack.enter_context(_observe(receipt, Knowledge, method, method))
        case.run(result)
    counters = {"tests": result.testsRun, "subtests": result.subtests, "errors": len(result.errors),
                "failures": len(result.failures), "skipped": len(result.skipped)}
    provider_requests = getattr(getattr(case, "provider", None), "requests", None)
    if type(provider_requests) is list:
        counters["model_requests"] = len(provider_requests)
    ok = (result.testsRun == 1 and result.wasSuccessful() and not result.skipped and not result.expectedFailures
          and bool(receipt.requests or receipt.runs or receipt.operations))
    evidence = {"schema_version": 2, "synthetic": True, "test": name, "passed": ok, "checks": counters,
                "requests": receipt.requests, "runs": receipt.runs, "operations": receipt.operations}
    payload = json.dumps(evidence, allow_nan=False, ensure_ascii=False, indent=2)
    with folder.open("x", encoding="utf8") as stream:
        stream.write(payload)
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=CASES, help="仅复测指定场景，可重复指定。默认运行全部场景")
    selected = parser.parse_args(argv).case or list(CASES)
    sys.path.insert(0, str(ROOT / "tests"))
    (ROOT / ".tmp").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=ROOT / ".tmp", prefix="scenarios-"))
    print("合成数据验收记录", folder.relative_to(ROOT).as_posix(), flush=True)
    results = []
    for label in dict.fromkeys(selected):
        name = CASES[label]
        suite = unittest.defaultTestLoader.loadTestsFromName(name)
        case, = suite
        ok = case.id() == name and collect(case, folder / (label + ".json"))
        results.append(ok)
        print(label, "通过" if ok else "未通过", flush=True)
    print(f"合成业务演练 {sum(results)} / {len(results)} 组通过", flush=True)
    return int(not all(results))


if __name__ == "__main__":
    raise SystemExit(main())
