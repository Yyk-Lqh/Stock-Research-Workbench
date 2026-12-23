#!/usr/bin/env python3
"""Run console browser acceptance against disposable gstack fixtures."""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMP = ROOT / ".tmp"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
SUCCESS = ("passed", "completed", "restored")
RUN_ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)
TOOL_DIRECTORY = "tool-directory"


@dataclass(frozen=True)
class Scenario:
    name: str
    script: str
    port: int
    qa: str = ""
    fixture: str = "browser_console_fixture.py"
    options: tuple[str, ...] = ()
    query: str = ""
    prepare: str = ""
    signal: str = "stage"
    success: tuple[str, ...] = SUCCESS
    reload_on_pass: bool = False
    viewport: str = "1600x1000"
    dataset_checks: int = 0


HTTP_FIXTURE = "browser_workflow_http_fixture.py"
CHAT_DELAY = ("--mock-delay", "4")
SEED_KNOWLEDGE = ("--workflow-knowledge-fixtures",)
STOCK = ("--stock-fixture",)
GROUPS = {
    "knowledge": (
        Scenario("kb-general-rag", "browser_knowledge_general_rag.js", 8976, "knowledgeGeneralQA",
                 query="#knowledge", signal="state"),
        Scenario("kb-import-status", "browser_knowledge_import_status.js", 8976, "knowledgeImportStatusQA",
                 query="#knowledge", signal="state"),
        Scenario("kb-recall-status", "browser_knowledge_recall_status.js", 8976, "knowledgeRecallStatusQA",
                 query="#knowledge", signal="state", options=("--knowledge-legacy-review",)),
        Scenario("kb-segments", "browser_knowledge_segmentation.js", 19671, "knowledgeSuiteQA", query="#knowledge"),
        Scenario("kb-companies", "browser_knowledge_company_labels.js", 19672, "knowledgeSuiteQA", query="#knowledge"),
        Scenario("kb-wizard", "browser_knowledge_import_flow.js", 19673, "knowledgeSuiteQA", query="#knowledge"),
        Scenario("kb-wizard-paused", "browser_knowledge_import_flow.js", 19679, "knowledgeSuiteQA",
                 query="#knowledge", options=("--knowledge-worker-paused",)),
        Scenario("kb-sources", "browser_knowledge_import.js", 19674, "knowledgeSuiteQA", query="#knowledge",
                 options=("--knowledge-source-fixtures",)),
        Scenario("kb-late-receipt", "browser_knowledge_import.js", 19675, "knowledgeSuiteQA", query="#knowledge"),
        Scenario("kb-workbench", "browser_knowledge_workbench.js", 19676, "kbWorkbenchQA", query="#knowledge"),
        Scenario("kb-settings", "browser_knowledge_settings.js", 19699, "kbSettingsQA", query="#knowledge"),
        Scenario("kb-expert-comparison", "browser_knowledge_expert_comparison.js", 19696, "comparisonQA",
                 query="#reports", options=("--expert-fixture",)),
        Scenario("kb-recovery", "browser_knowledge_recovery.js", 19697, "kbRecoveryQA",
                 query="#knowledge", options=("--knowledge-fault-port", "19698")),
    ),
    "main": (
        Scenario("canvas-actions", "canvas_actions", 18806, "canvasQA", signal="stage"),
        Scenario("canvas-polling", "canvas_polling", 18802, "workflowCanvasPollingQA", options=("--workflow-trace-fixtures",)),
        Scenario("catalog", "catalog_consistency", 18807),
        Scenario("node-chain", "node_chain", 19780, "workflowChainQA", options=("--node-chain-port", "19781")),
        Scenario("draft-safety", "draft_safety", 19780, "workflowDraftSafetyQA"),
        Scenario("node-editing", "node_editing", 19780, "workflowEditingQA", fixture="browser_node_editing_fixture.py"),
        Scenario("node-ports", "node_ports", 19780, "workflowPortsQA"),
        Scenario("node-views", "node_views", 20439, "workflowNodeViewsQA"),
        Scenario("node-knowledge", "node_knowledge", 19784, "workflowNodeKnowledgeQA", options=SEED_KNOWLEDGE,
                 fixture="browser_node_knowledge_fixture.py"),
        Scenario("node-routes", "node_routes", 20428, "workflowNodeRoutesQA"),
        Scenario("node-review", "node_routes", 20429, "workflowNodeRoutesQA", query="?review=1"),
        Scenario("node-repeat", "node_repeat", 20430, "workflowNodeRepeatQA"),
        Scenario("node-returns", "node_returns", 20431, "workflowNodeReturnsQA"),
        Scenario("node-samples", "node_samples", 20432, "workflowNodeSamplesQA"),
        Scenario("node-transform", "node_transform", 20433, "workflowNodeTransformQA"),
        Scenario("node-sources", "node_sources", 20434, "workflowNodeSourcesQA",
                 fixture=HTTP_FIXTURE, options=("--backup-service",)),
        Scenario("node-trained", "node_trained", 20435, "workflowNodeTrainedQA", query="#settings",
                 options=("--model-service-port", "20436")),
        Scenario("input", "start", 18794, "workflowStartQA", reload_on_pass=True),
        Scenario("lifecycle", "lifecycle", 18794, "workflowLifecycleQA"),
        Scenario("knowledge-multi", "knowledge", 18795, "workflowKnowledgeQA", options=SEED_KNOWLEDGE, query="?knowledge=multi"),
        Scenario("knowledge-single", "knowledge", 18795, "workflowKnowledgeQA", options=SEED_KNOWLEDGE),
        Scenario("prediction-panels", "prediction_panels", 18796, "predictionPanelsQA"),
        Scenario("node-database", "node_database", 20437, "workflowNodeDatabaseQA",
                 fixture="browser_node_database_fixture.py"),
        Scenario("node-prediction", "node_prediction", 20438, "workflowNodePredictionQA",
                 fixture="browser_node_prediction_fixture.py", options=STOCK),
        Scenario("migration", "migration", 18796, "legacyNodesQA"),
        Scenario("upgrade", "node_upgrade", 18796, "workflowUpgradeQA"),
        Scenario("branch", "branch", 18796, "workflowBranchQA"),
        Scenario("llm", "llm", 18864, "workflowLlmQA", options=("--llm-schema-port", "18894"),
                 prepare="sessionStorage.setItem('workflow-llm-schema-port','18894')"),
        Scenario("agent", "agent", 18865, "workflowAgentQA", options=("--agent-provider-port", "18895")),
        Scenario("classifier", "classifier", 18866, "workflowClassifierQA", options=("--classifier-provider-port", "18896")),
        Scenario("model-controls", "model_controls", 19927, "modelControlsQA", options=("--workflow-model-controls",),
                 query="#overview/node-logic/branch", viewport="1440x900"),
        Scenario("model-controls-compact", "model_controls", 19927, "modelControlsQA", options=("--workflow-model-controls",),
                 query="#overview/node-logic/branch", viewport="390x844"),
        Scenario("model-controls-320", "model_controls", 19927, "modelControlsQA", options=("--workflow-model-controls",),
                 query="#overview/node-logic/branch", viewport="320x720"),
    ),
    "extended": (
        Scenario("http", "request_nodes", 20181, "workflowRequestQA", fixture=HTTP_FIXTURE),
        Scenario("code-template", "code_template", 20181, "workflowCodeTemplateQA"),
        Scenario("data", "data_nodes", 20182, "workflowDataNodesQA"),
        Scenario("list", "list_node", 20181, "workflowListQA"),
        Scenario("repeat", "repeat_nodes", 20181, "workflowRepeatQA"),
        Scenario("human-output", "human_output", 20183, "workflowReviewQA"),
        Scenario("subgraph", "subgraph", 20181, "workflowSubgraphQA"),
        Scenario("subgraph-default", "subgraph", 20181, "workflowSubgraphQA", query="?child-default"),
        Scenario("session", "session", 20181, "workflowSessionQA"),
        Scenario("revisions", "revisions", 18851, "workflowRevisionsQA", signal="phase", success=("passed-refresh",)),
        Scenario("chat", "chat", 18773, "workflowChatQA", options=CHAT_DELAY, success=("ready-narrow",)),
        Scenario("recovery", "recovery", 18773, "workflowRecoveryQA", options=CHAT_DELAY),
        Scenario("validation", "validation", 18799, "validationQA"),
    ),
    "entries": (
        Scenario("console-not-found", "", 19907),
        Scenario("standard-composer-320", "browser_standard_composer_narrow.js", 19918, "standardComposerNarrowQA",
                 options=("--mock-delay", "2.4"), query="#analysis", viewport="320x844"),
        Scenario("standard-composer-390", "browser_standard_composer_narrow.js", 19918, "standardComposerNarrowQA",
                 options=("--mock-delay", "2.4"), query="#analysis", viewport="390x844"),
        Scenario("model-services", "browser_model_services.js", 19871, "modelServicesQA", query="#settings",
                 options=("--model-service-port", "19872")),
        Scenario("role-settings", "browser_role_settings.js", 19937, "roleSettingsQA",
                 query="#settings/roles", viewport="1366x768"),
        Scenario("role-settings-compact", "browser_role_settings.js", 19937, "roleSettingsQA",
                 query="#settings/roles", viewport="320x740"),
        Scenario("role-collaboration", "browser_role_collaboration.js", 19938, "roleCollaborationQA",
                 query="#settings/roles", viewport="1366x768"),
        Scenario("usage-guide", "browser_usage_guide.js", 8965, "usageGuideQA", options=("--mock-delay", "1")),
        Scenario("usage-guide-narrow", "browser_usage_guide_narrow.js", 19922, "usageGuideNarrowQA",
                 query="#overview", viewport="390x844"),
        Scenario("usage-guide-catalog", "browser_usage_guide_catalog.js", 19923, "usageCatalogQA",
                 query="#overview/node-market", viewport="1366x768"),
        Scenario("usage-guide-compact", "browser_usage_guide_catalog.js", 19923, "usageCatalogQA",
                 query="#overview/node-market", viewport="320x740"),
        Scenario("node-help", "node_help", 19924, "workflowNodeHelpQA",
                 query="#overview/node-logic/branch", viewport="1366x768"),
        Scenario("node-help-compact", "node_help", 19924, "workflowNodeHelpQA",
                 query="#overview/node-logic/branch", viewport="390x844"),
        Scenario("schedule", "schedule", 18808, "workflowScheduleQA"),
        Scenario("webhook", "webhook", 18809, "workflowWebhookQA"),
        Scenario("github-push", "github", 18810, "workflowGitHubQA"),
        Scenario("github-release", "github", 18810, "workflowGitHubQA", query="?event=release"),
        Scenario("mode-isolation", "browser_mode_isolation.js", 18768, "modeIsolation", signal="state"),
        Scenario("record-recovery", "browser_record_recovery.js", 19869, "recordRecoveryQA",
                 options=("--record-fixtures",), query="#records"),
    ),
    "templates": (
        Scenario("library", "browser_workflow_library.js", 19618, "libraryQA", options=STOCK, query="#workflow-catalog"),
        Scenario("default-templates", "default_templates", 20196, "workflowTemplateQA", options=STOCK, query="#workflow-catalog"),
        Scenario("stock-research", "research", 20188, "researchWorkflowQA", options=STOCK),
        Scenario("stock-qa", "stock", 20188, "stockWorkflowQA", options=STOCK),
        Scenario("stock-stream", "stock", 20192, "stockWorkflowQA", options=("--stock-stream-fixture",), query="?stock-stream#analysis"),
        Scenario("prediction-agent", "prediction_agent", 9328, "workflowAgentQA", options=("--agent-provider-port", "9428", "--agent-prediction")),
    ),
    "tools": (
        Scenario("prediction-analysis", "browser_prediction_analysis.js", 19626, "predictionAnalysisQA",
                 options=STOCK, query="#workflow-catalog"),
        Scenario("prediction-review", "prediction_review", 20198, "predictionReviewQA", options=STOCK),
        Scenario("tool-fields", "tool_fields", 20197, "workflowToolFieldsQA", options=STOCK, query="#tools"),
        Scenario("tool-recovery", "browser_tool_recovery.js", 19614, "recoveryQA",
                 options=("--agent-provider-port", "19615", "--backup-service", "--tool-recovery"), query="#analysis"),
        Scenario("tool-mapping", "browser_tool_mapping.js", 19598, "mappingQA",
                 options=("--agent-provider-port", "19599", "--backup-service"), query="#analysis"),
        Scenario("contract-history", "browser_contract_history.js", 19647, "contractHistoryQA",
                 options=("--agent-provider-port", "19648", "--contract-history"), query="#analysis"),
        Scenario("plugin-details", "browser_plugin_details.js", 19540, "pluginDetailQA",
                 options=("--agent-provider-port", "19541", "--backup-service"), query="#analysis"),
        Scenario(TOOL_DIRECTORY, "browser_tool_directory.js", 19530, "toolDirectoryQA", query="#analysis",
                 options=("--expert-fixture", "--tool-http-port", "19531")),
        Scenario("tool-runtime", "browser_tool_runtime.js", 19550, "toolRuntimeQA", query="#analysis",
                 options=("--expert-fixture", "--tool-http-port", "19551", "--tool-runtime-fixture")),
        Scenario("tool-loading", "browser_tool_loading.js", 8952, "toolLoadingQA", query="#analysis",
                 options=("--agent-provider-port", "8953", "--agent-prediction")),
        Scenario("standard-tools", "browser_standard_tools.js", 8947, "standardToolsQA", query="#analysis"),
        Scenario("expert-preparation", "browser_expert_preparation.js", 18783, "expertPreparationQA", query="#analysis",
                 options=("--expert-fixture",)),
        Scenario("large-directory", "browser_large_directory.js", 19627, "largeDirectoryQA", query="#analysis"),
        Scenario("viewports", "browser_workbench_viewports.js", 19625, "viewportsQA", query="#analysis"),
        Scenario("metrics", "browser_workbench_metrics.js", 19624, "metricsQA", query="#analysis"),
        Scenario("local-plugin", "browser_local_plugin.js", 19542, "localPluginQA", query="#tools"),
        Scenario("theme-gallery", "browser_console_theme_gallery.js", 8948, "themeGalleryQA"),
        Scenario("openapi-mock", "browser_openapi_mock.js", 19621, "openApiMockQA", query="#tools"),
        Scenario("openapi-summary", "browser_openapi_summary.js", 19540, "openApiQA", query="#tools"),
        Scenario("finance-tools", "browser_finance_tools.js", 19560, "financeToolsQA", query="#analysis",
                 options=("--expert-fixture",)),
        Scenario("market-settings", "browser_market_settings.js", 19583, "sourcesQA", query="#home", viewport="375x812",
                 options=("--market-context-fixture", "--expert-fixture")),
        Scenario("analysis-check", "browser_analysis_check.js", 19585, "checkQA", query="#analysis",
                 options=("--market-context-fixture", "--expert-fixture")),
        Scenario("common-tools", "browser_common_tools.js", 19584, "commonQA", query="#home", viewport="375x812"),
        Scenario("forecast-review", "browser_forecast_review.js", 19586, "reviewQA", query="#home",
                 options=("--review-fixtures",)),
        Scenario("review-load-100", "browser_review_load.js", 19594, "loadQA", query="#home",
                 options=("--review-load", "100")),
        Scenario("review-load-1000", "browser_review_load.js", 19595, "loadQA", query="#home",
                 options=("--review-load", "1000")),
        Scenario("research-journey", "browser_research_journey.js", 19589, "researchQA", query="#home",
                 options=("--research-journey", "--mock-delay", "0.5")),
        Scenario("knowledge-time", "browser_knowledge_time.js", 19591, "publicationQA", query="#knowledge"),
        Scenario("joint-review", "browser_joint_review.js", 19592, "jointQA", query="#workflow-catalog"),
        Scenario("workflow-replay", "browser_workflow_replay.js", 19593, "replayQA", query="#workflow-catalog"),
        Scenario("analysis-data-layout", "browser_analysis_data_layout.js", 8991, "analysisDataLayoutQA", signal="state"),
        Scenario("console-checkboxes", "browser_console_checkboxes.js", 8988, "checkboxQA", signal="state"),
        Scenario("market-hall", "browser_hall_flow.js", 20440, "__hallFlow", query="#analysis",
                 signal="state", success=("done",)),
        Scenario("console-rejected-save", "browser_console_rejected_save.js", 19901, "consoleRejectedSaveQA", query="#settings"),
        Scenario("prediction-import", "browser_prediction_import.js", 19881, "predictionImportQA", query="#analysis"),
        Scenario("model-recovery", "browser_model_recovery.js", 19898, "modelRecoveryQA", query="#analysis"),
        Scenario("evaluation-recovery", "browser_forecast_evaluation_recovery.js", 19891, "forecastEvaluationRecoveryQA",
                 options=("--forecast-fixtures",), query="#records"),
        Scenario("forecast-detail-refresh", "browser_forecast_detail_refresh.js", 19895, "forecastDetailRefreshQA",
                 options=("--forecast-fixtures",), query="#records"),
        Scenario("forecast-archive", "browser_forecasts.js", 19587, "archiveQA", query="#analysis",
                 options=("--forecast-fixtures",)),
        Scenario("observation-preview", "browser_observation_preview.js", 19588, "observationQA", query="#analysis",
                 options=("--forecast-fixtures",)),
        Scenario("research-home", "browser_research_home.js", 19579, "homeQA", viewport="375x812"),
        Scenario("stock-lookup", "browser_stock_lookup.js", 19577, "lookupQA", query="#analysis", viewport="375x812"),
        Scenario("report-comparison", "browser_report_comparison.js", 19578, "comparisonQA", query="#reports"),
        Scenario("report-center", "browser_report_center.js", 19576, "reportsQA", query="#reports"),
        Scenario("recent-research", "browser_recent_research.js", 19575, "recentQA", query="#analysis"),
        Scenario("personal-watchlist", "browser_personal_watchlist.js", 19574, "personalWatchQA", query="#analysis"),
        Scenario("market-context", "browser_market_context.js", 19570, "marketContextQA", query="#analysis",
                 options=("--market-context-fixture", "--expert-fixture")),
        Scenario("finance-context-mcp", "browser_finance_context_mcp.js", 19580, "financeContextQA", query="#analysis",
                 options=("--finance-context-port", "19581", "--expert-fixture")),
        Scenario("finance-source-template", "browser_finance_source_template.js", 19590, "financeSourceQA", query="#tools",
                 options=("--expert-fixture",)),
        Scenario("tool-input-preview", "browser_tool_input_preview.js", 19595, "toolInputPreviewQA", query="#analysis",
                 options=("--tool-http-port", "19596", "--expert-fixture")),
    ),
    "desktop": (
        Scenario("desktop-archive", "browser_desktop_archive.js", 19597, "desktopArchiveCheck", query="#analysis",
                 options=("--forecast-fixtures",), viewport="1440x900", dataset_checks=4),
        Scenario("desktop-library", "browser_desktop_library.js", 19598, "desktopLibraryCheck", query="#analysis",
                 options=("--forecast-fixtures",), viewport="1280x720", dataset_checks=5),
        Scenario("desktop-records", "browser_desktop_records.js", 18853, "desktopRecordsTest", query="#analysis",
                 options=("--record-fixtures",), viewport="1280x800", dataset_checks=7),
        Scenario("desktop-intake", "browser_desktop_intake.js", 19599, "desktopIntakeTest", fixture="browser_intake_fixture.py",
                 viewport="1440x900", dataset_checks=8),
    ),
}


def find_browse(path: Path | None) -> Path:
    if path is not None:
        if path.is_file():
            return path.resolve()
        raise RuntimeError(f"gstack executable does not exist: {path}")
    if command := shutil.which("browse"):
        return Path(command).resolve()
    filename = "browse.exe" if os.name == "nt" else "browse"
    for base in (ROOT, Path.home()):
        for folder in (".agents", ".Codex"):
            candidate = base / folder / "skills" / "gstack" / "browse" / "dist" / filename
            if candidate.is_file():
                return candidate.resolve()
    raise RuntimeError("Could not find gstack /browse. Pass the installed executable with --browse.")


def browser_command(browse: Path, env: dict, *args: str) -> str:
    result = subprocess.run([browse, *args], cwd=ROOT, env=env, text=True, encoding="utf-8", errors="replace",
                            capture_output=True, timeout=35, creationflags=NO_WINDOW)
    if result.returncode:
        raise RuntimeError(f"gstack {args[0]} exited {result.returncode}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def read_object(raw: str) -> dict:
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise RuntimeError("Browser script did not return a JSON object")
    return result


def wait_ready(process: subprocess.Popen, description: str, ready):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{description} exited with status {process.returncode}; see its log")
        if ready():
            return
        time.sleep(.1)
    raise RuntimeError(f"{description} did not become ready; see its log")


def wait_console_fixture(process, origin, options, read_log):
    """Check each disk-heavy setup batch, then require the actual server on the requested port."""
    if "--review-load" in options:
        total = int(options[options.index("--review-load") + 1])
        if total not in (100, 1000):
            raise ValueError("Unknown review load size")
        for done in range(100, total + 1, 100):
            marker = f"Review archives prepared: {done}/{total}"
            wait_ready(process, marker, lambda marker=marker: marker in read_log().splitlines())
    wait_ready(process, "Console fixture", lambda: f"Disposable browser fixture: {origin} " in read_log())


def terminate_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, creationflags=NO_WINDOW)
        else:
            process.kill()
    process.wait(timeout=10)


def stop_fixture(process: subprocess.Popen) -> None:
    process.stdin.close()
    try:
        process.wait(timeout=12)
    except subprocess.TimeoutExpired:
        terminate_process(process)
        raise RuntimeError("Fixture failed to stop gracefully; see fixture.log") from None


def capture_tool_stage(browser, stage, folder):
    if stage == "directory":
        installed = '[data-tools-tab="installed"]'
        browser("js", f"document.querySelector('{installed}').focus()")
        browser("press", "ArrowRight")
        browser("wait", '[data-tools-tab="analysis"][aria-selected="true"]')
        browser("press", "ArrowLeft")
        browser("wait", installed + '[aria-selected="true"]')
        for width, label, expected in ((1600, "desktop", 3), (820, "tablet", 2), (390, "narrow", 1)):
            browser("viewport", f"{width}x950")
            columns = browser("js", "getComputedStyle(document.querySelector('#tools-resource-grid')).gridTemplateColumns.split(' ').length")
            if columns != str(expected):
                raise RuntimeError(f"Tool directory at {width}px: expected {expected} columns, got {columns}")
            browser("screenshot", str(folder / f"{label}.png"))
        for width in (1920, 1366, 1024, 768, 320):
            browser("viewport", f"{width}x950")
            if browser("js", "document.documentElement.scrollWidth > innerWidth + 1") == "true":
                raise RuntimeError(f"Tool directory overflows at {width}px")
            browser("screenshot", str(folder / f"directory-{width}.png"))
        browser("viewport", "1600x1000")
        browser("click", "#theme-toggle")
        browser("wait", 'html[data-theme="dark"]')
        browser("screenshot", str(folder / "dark.png"))
        browser("click", "#theme-toggle")
        browser("wait", 'html[data-theme="light"]')
    elif stage == "binding-impact":
        browser("viewport", "390x844")
        fits = browser("js", """(() => {
          const el = document.querySelector('dialog.pd-dialog[open]');
          const box = el.getBoundingClientRect();
          return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight &&
            el.scrollWidth <= el.clientWidth && el.querySelector('.pd-refs').scrollWidth <= el.clientWidth;
        })()""".replace("\n", " "))
        if fits != "true":
            raise RuntimeError("Tool references overflow on mobile")
        browser("screenshot", "--viewport", str(folder / "binding-impact-mobile.png"))
        browser("viewport", "1600x1000")
        browser("screenshot", "--viewport", str(folder / "binding-impact.png"))
        return
    elif stage == "history":
        for width, height in ((1920, 1080), (1366, 768), (1024, 820), (390, 900)):
            browser("viewport", f"{width}x{height}")
            fits = browser("js", """(() => {
              const panel = document.getElementById('tool-history');
              return panel.clientWidth > 0 && panel.scrollWidth <= panel.clientWidth + 1 &&
                document.documentElement.scrollWidth <= innerWidth + 1;
            })()""".replace("\n", " "))
            if fits != "true":
                raise RuntimeError(f"History is hidden or overflows at {width}px")
            browser("screenshot", str(folder / f"history-{width}.png"))
        browser("viewport", "1600x1000")
        browser("click", "#theme-toggle")
        browser("wait", 'html[data-theme="dark"]')
        browser("screenshot", str(folder / "history-dark.png"))
        browser("click", "#theme-toggle")
        browser("wait", 'html[data-theme="light"]')
    elif stage == "selection":
        browser("press", "Escape")
        if browser("js", "document.activeElement.id") != "composer-tools":
            raise RuntimeError("Closing ordinary tool selection with Escape did not return focus")
        browser("click", "#composer-tools")
        browser("wait", "#composer-popover .composer-tool-choices label:first-child input")
    browser("screenshot", str(folder / f"{stage}.png"))


def verify_tool_observations(result, trace):
    """Compare the browser's five rounds with independent model and MCP observations."""
    expected = [
        (("closes",), ("returned",)),
        (("closes", "fundamentals"), ("returned", "returned")),
        ((), ()),
        (("closes",), ("returned",)),
        (("closes",), ("not_called",)),
    ]
    requests, receipts = result["requests"], result["receipts"]
    models, calls = trace["model_requests"], trace["mcp_calls"]
    if len(requests) != len(expected) or len(receipts) != len(expected) or len(models) != 6 or len(calls) != 4:
        raise RuntimeError("Expected five submitted rounds, six model requests and four MCP calls")
    timeline = [(item["kind"], item["index"]) for item in trace["timeline"]]
    rounds = [
        [("mcp", 0), ("model", 0)],
        [("mcp", 1), ("mcp", 2), ("model", 1)],
        [("model", 2)],
        [("model", 3), ("mcp", 3), ("model", 4)],
        [("model", 5)],
    ]
    if timeline != [event for round_events in rounds for event in round_events]:
        raise RuntimeError("Model and MCP events do not match the five browser rounds in order")
    if len({model["model"] for model in models}) != 1:
        raise RuntimeError("Ordinary and expert rounds did not use the same model fixture")
    subjects = [request["prediction"]["subject"] for request in requests]
    observations = []
    for index, ((names, statuses), request, receipt, events) in enumerate(zip(expected, requests, receipts, rounds, strict=True)):
        bindings = request["tools"]
        selected = tuple(binding.rsplit(":", 1)[-1] for binding in bindings)
        results = receipt["receipts"]
        if (request.get("tool_selection") != "installed" or selected != names
                or [item["id"] for item in receipt["selected"]] != bindings
                or [item["binding"] for item in results] != bindings
                or tuple(item["status"] for item in results) != statuses):
            raise RuntimeError(f"Tool selection and report do not agree for browser round {index + 1}")
        invoked = [calls[number] for kind, number in events if kind == "mcp"]
        expected_calls = [{"tool": name, "arguments": {"subject": subjects[index]}}
                          for name, status in zip(names, statuses, strict=True) if status == "returned"]
        if invoked != expected_calls:
            raise RuntimeError(f"MCP arguments or selected tools differ in browser round {index + 1}")
        declarations = []
        for kind, number in events:
            if kind != "model":
                continue
            model = models[number]
            data = json.loads(model["messages"][-1]["content"])["data"]
            if data["prediction"]["subject"] != subjects[index]:
                raise RuntimeError(f"Model received a different subject in browser round {index + 1}")
            tools = model.get("tools", [])
            if number in (3, 5):
                specs = [item["function"] for item in tools]
                if len(specs) != 1 or specs[0]["name"] != "context_1" or not specs[0]["description"].endswith(names[0]):
                    raise RuntimeError("Expert model did not receive exactly the selected context tool")
                schema = specs[0]["parameters"]
                if (schema["properties"] != {"subject": {"type": "string", "enum": [subjects[index]]}}
                        or schema["required"] != ["subject"] or schema["additionalProperties"] is not False):
                    raise RuntimeError("Expert tool declaration did not constrain arguments to the selected subject")
            elif tools:
                raise RuntimeError(f"Unexpected tool declarations for model request {number + 1}")
            if number == 4 and not any(
                item["id"] == "expert-tool:1" and item["status"] == "returned" for item in data.get("tool_evidence", [])
            ):
                raise RuntimeError("The expert follow-up did not receive the returned tool evidence")
            declarations.append(tools)
        citations = {ref for finding in receipt.get("references") or [] for ref in finding}
        if ("expert-tool:1" in citations) != (index == 3):
            raise RuntimeError(f"Expert tool citation does not match observed evidence in browser round {index + 1}")
        observations.append({"task": receipt["id"], "selection": bindings, "receipts": results,
                             "model_declarations": declarations, "mcp_calls": invoked, "citations": sorted(citations)})
    return {"model": models[0]["model"], "rounds": observations}


def verify_role_observations(task, calls):
    """Compare the actual model inputs with the round's delegated and expert reads."""
    assigned = task["role_tools"]
    expert = task["expert"] != "general"
    remaining = [key for key in task["chosen"] if key not in assigned.values()] if expert else []
    facts = {row["binding"]: row["evidence_ids"] for row in task["receipts"]
             if row.get("role") and row["status"] == "returned"}
    expected = {role: facts[key] for role, key in assigned.items() if key in facts}
    expected.update(main=[], merge=[item["id"] for item in task["facts"]])
    declarations = []
    observed = {}
    for call in calls:
        row = json.loads(call["messages"][-1]["content"])
        data = row["data"]
        if data["prediction"]["generated_at"] != task["cutoff"]:
            continue
        role = "merge" if "peer_results" in data else row["role"]
        if task.get("knowledge_scopes"):
            material = data.get("source_material", {}).get("results", [])
            if ([item["library_id"] for item in material] != task["knowledge_scopes"].get(role)
                    or "FutureEvidenceExcluded" in str(call)):
                raise RuntimeError(f"Unexpected knowledge exposure in the {role} request")
        if ("question" in data) != (expert and row["role"] == "main"):
            raise RuntimeError("Expert instructions reached the wrong role")
        if call.get("tools"):
            if role != "main" or data["facts"] or data.get("tool_evidence"):
                raise RuntimeError("Unexpected tool decision in a role or review request")
            declarations.append([item["function"]["description"].split()[-1] for item in call["tools"]])
            continue
        if role in observed:
            raise RuntimeError(f"Duplicate model request for {role}")
        observed[role] = [item["id"] for item in data["facts"]]
        tools = [item["binding"] for item in data.get("tool_evidence", [])]
        if tools != (remaining if row["role"] == "main" else []):
            raise RuntimeError("Expert evidence missing or exposed to a child")
    if observed != expected or declarations != ([[key.split(":")[1] for key in remaining]] if remaining else []):
        raise RuntimeError("Unexpected evidence scope or tool declarations in the local model requests")


def check_console_not_found(browser, origin: str, folder: Path) -> dict:
    def wait_for_page(selector):
        deadline = time.monotonic() + 10
        last = "selector missing"
        while time.monotonic() < deadline:
            try:
                if browser("js", f"Boolean(document.querySelector({json.dumps(selector)}))") == "true":
                    return
            except RuntimeError as exc:
                # A top-level redirect can replace the execution context mid-command.
                last = str(exc)
            time.sleep(.1)
        raise RuntimeError(f"Console page did not reach {selector}: {last}")

    def missing_page():
        wait_for_page("main.not-found")
        result = read_object(browser("js", """JSON.stringify({
          path: location.pathname,
          status: performance.getEntriesByType('navigation')[0].responseStatus,
          heading: document.querySelector('main h1').textContent,
          home: document.querySelector('.return-home').getAttribute('href'),
          fits: document.documentElement.scrollWidth === innerWidth
        })"""))
        if (result["status"], result["heading"], result["home"], result["fits"]) != (404, "Page Not Found", "/", True):
            raise RuntimeError(f"Missing console page did not provide a usable recovery link: {result}")
        return result

    browser("viewport", "1440x900")
    browser("goto", origin + "/#removed-workbench-page")
    bookmark = missing_page()
    if bookmark["path"] != "/404":
        raise RuntimeError(f"Unknown console bookmark did not open /404: {bookmark}")
    browser("screenshot", str(folder / "desktop.png"))
    browser("goto", origin + "/removed/workbench-page")
    missing_path = missing_page()

    browser("goto", origin + "/#overview/retired-chapter")
    wait_for_page('body[data-view="overview"]')
    guide = browser("js", "location.hash")
    if guide != "#overview":
        raise RuntimeError(f"Retired guide chapter did not open the guide index: {guide}")
    browser("goto", origin + "/#models")
    wait_for_page('body[data-view="settings"]')
    alias = browser("js", "location.hash")
    if alias != "#settings/models":
        raise RuntimeError(f"Legacy model bookmark did not reopen model settings: {alias}")

    browser("viewport", "390x844")
    browser("js", "location.hash = 'removed-workbench-page'")
    missing_page()
    browser("back")
    wait_for_page('body[data-view="settings"]')
    restored = browser("js", "location.hash")
    if restored != alias:
        raise RuntimeError(f"Browser Back did not restore model settings: {restored}")
    browser("forward")
    narrow = missing_page()
    browser("press", "Tab")
    focus = browser("js", "document.activeElement.matches('.return-home:focus-visible')")
    if focus != "true":
        raise RuntimeError("Tab did not focus the return link on the 404 page")
    browser("screenshot", str(folder / "narrow-keyboard.png"))
    browser("press", "Enter")
    wait_for_page("#main-content")
    home = read_object(browser("js", """JSON.stringify({
      path: location.pathname,
      status: performance.getEntriesByType('navigation')[0].responseStatus
    })"""))
    if home != {"path": "/", "status": 200}:
        raise RuntimeError(f"Return Home did not reopen the console: {home}")
    return {"bookmark": bookmark, "missing_path": missing_path, "guide": guide, "alias": alias,
            "browser_back": restored, "narrow": narrow, "keyboard_focus": True, "home": home}


def desktop_checks(scenario, browser):
    """The original desktop scripts publish their assertions on the document body."""
    deadline = time.monotonic() + 145
    while time.monotonic() < deadline:
        result = read_object(browser("js", f"document.body.dataset.{scenario.qa} || '{{}}'"))
        if not result:
            time.sleep(.18)
            continue
        if "error" in result:
            raise RuntimeError(f"{scenario.name}: {result['error']}")
        checks = result.get("checks")
        if (not isinstance(checks, list) or len(checks) != scenario.dataset_checks
                or not all(isinstance(item, str) and item.strip() for item in checks)
                or len(set(checks)) != len(checks)):
            raise RuntimeError(f"{scenario.name}: 桌面验收回执缺失、重复或格式错误")
        return {"stage": "passed", "checks": checks}
    raise RuntimeError(f"{scenario.name}: 等待桌面验收回执超时")


def check_node_views(browser, folder: Path) -> dict:
    sizes = ("1600x1000", "375x812", "1024x768", "768x1024", "1280x720",
             "1920x1080", "1440x900", "1366x768", "430x932", "390x844")
    stages = ("canvas", "library", "input", "llm", "branch", "iteration", "debug", "runtime")
    summary = read_object(browser("js", "window.startNodeViews().then(JSON.stringify)"))
    checked = 0
    for theme in ("light", "dark"):
        for size in sizes:
            browser("viewport", size)
            for stage in stages:
                name = f"{stage}-{theme}-{size}"
                call = f"window.checkNodeView('{stage}','{theme}').then(JSON.stringify)"
                try:
                    result = read_object(browser("js", call))
                finally:
                    browser("screenshot", "--viewport", str(folder / f"{name}.png"))
                save_json(folder / f"{name}.json", result)
                if (result["stage"] != stage or result["theme"] != theme or result["issues"]
                        or f"{result['width']}x{result['height']}" != size):
                    raise RuntimeError(f"{name} 不可用 {result}")
                checked += 1
            print(f"node-views {theme} {size} passed", flush=True)
    return {**summary, "checks": checked, "viewports": len(sizes), "stages": stages, "themes": 2}


def knowledge_layout(browser, folder, stage):
    """Exercise the same populated pane under both themes at each supported viewport."""
    views = []
    for size in ("1920x1080", "1440x900", "1366x768", "1280x720", "1024x768", "390x844"):
        browser("viewport", size)
        for theme in ("light", "dark"):
            name = f"{stage}-{size}-{theme}"
            metrics = read_object(browser("js", f"window.kbMeasure({json.dumps(theme)}).then(JSON.stringify)"))
            browser("screenshot", "--viewport", str(folder / f"{name}.png"))
            if metrics.get("size") != size or metrics.get("theme") != theme or not metrics.get("controls"):
                raise RuntimeError(f"Invalid knowledge viewport {name}: {metrics}")
            views.append({"name": name, **metrics})
            save_json(folder / f"{stage}-layout.json", views)
    browser("viewport", "1600x1000")
    browser("js", "applyTheme('light',{animate:false})")
    issues = [(view["name"], view["issues"]) for view in views if view["issues"]]
    if issues:
        raise RuntimeError(f"Knowledge layout failure: {issues[:3]}")


def run_checks(scenario: Scenario, origin: str, folder: Path, browse: Path, env: dict) -> dict:
    def browser(*args):
        return browser_command(browse, env, *args)

    script = scenario.script if scenario.script.endswith(".js") else f"browser_workflow_{scenario.script}.js"
    browser("viewport", scenario.viewport)
    # Clear the preceding test's origin state on a static asset, before the console initializes.
    browser("goto", origin + "/style.css")
    browser("js", "localStorage.clear(); sessionStorage.clear();")
    if scenario.name == "console-not-found":
        return check_console_not_found(browser, origin, folder)
    if scenario.name == "finance-source-template":
        from datetime import timedelta

        from mcp_server.finance_context import demo_data

        dataset = demo_data()
        # Use a quote already available at the sample prediction's exact time.
        dataset.quotes[0].observed_at -= timedelta(minutes=30)
        dataset.quotes[0].available_at -= timedelta(minutes=30)
        dataset.namespace = "source-template"
        dataset.quotes[0].close = 105.75
        source = folder / "股票 资料.json"
        broken = folder / "无效格式.json"
        source.write_text(dataset.model_dump_json(), encoding="utf-8")
        broken.write_text('{"synthetic": true}', encoding="utf-8")
        paths = json.dumps({"good": str(source), "bad": str(broken)})
        browser("js", f"sessionStorage.setItem('finance-source-fixture', {json.dumps(paths)});")
    browser("goto", origin + "/" + scenario.query)
    browser("wait", "--networkidle")
    if scenario.name in ("tool-fields", "prediction-review", TOOL_DIRECTORY) or scenario.qa == "modelControlsQA":
        web = ROOT / "src" / "stock_predict_mailer" / "control" / "web"
        paths = ["memory.js", "modules/tools-center.js", "modules/tool-directory.js", "workflow-tool-fields.js",
                 "workflow-tools.css", "tools.css", "prediction-review.js", "tool-history.js", "tool-history.css", "tool-activity.js", "openapi-mock.js", "app.js"]
        if scenario.qa == "modelControlsQA":
            paths = ["memory.js", "modules/model-directory.js", "workflow-model-controls.js", "workflow-model-controls.css", "app.js"]
        expected = {Path(path).name: hashlib.sha256((web / path).read_bytes()).hexdigest() for path in paths}
        browser("js", """window.qaAssets = async names => {
          const urls = [...document.scripts, ...document.querySelectorAll('link[rel=stylesheet]')].map(el => el.src || el.href);
          const actual = {};
          for (const name of names) {
            const url = urls.find(item => item && new URL(item).pathname === '/' + name);
            if (!url || !performance.getEntriesByName(url).length) continue;
            const bytes = await (await fetch(url, {cache:'no-store'})).arrayBuffer();
            const hash = await crypto.subtle.digest('SHA-256',bytes);
            actual[name] = Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2,'0')).join('');
          }
          return JSON.stringify(actual);
        }""".replace("\n", " "))
        digest = browser("js", "window.qaAssets(" + json.dumps(list(expected)) + ")")
        actual = read_object(digest)
        save_json(folder / "assets.json", actual)
        if actual != expected:
            raise RuntimeError("工作流浏览器加载的资源与本地构建不一致")
    if scenario.prepare:
        browser("js", scenario.prepare)

    def launch_checks():
        if scenario.name in ("prediction-panels", "prediction-analysis", "upgrade", "canvas-actions",
                             "node-routes", "node-editing", "node-views"):
            browser("eval", "tests/browser_workflow_geometry.js")
        browser("eval", "tests/" + script)
        if scenario.qa == "knowledgeSuiteQA":
            if scenario.name == "kb-sources":
                browser("eval", "tests/browser_knowledge_cutover.js")
            browser("eval", "tests/browser_knowledge_runner.js")
            browser("js", f"window.runKnowledgeFixture({json.dumps(scenario.name)})")

    launch_checks()
    if scenario.name == "node-views":
        return check_node_views(browser, folder)
    if scenario.dataset_checks:
        result = desktop_checks(scenario, browser)
        view = read_object(browser("js", "JSON.stringify({width:innerWidth,height:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth})"))
        if f"{view['width']}x{view['height']}" != scenario.viewport or view["overflow"] > 1:
            raise RuntimeError(f"{scenario.name}: 桌面视口或页面宽度异常 {view}")
        result["viewport"] = view
        browser("screenshot", "--viewport", str(folder / f"desktop-{scenario.viewport}.png"))
        # A full-page capture of an already scrolled intake page paints the
        # sticky header across the middle of the form.
        if scenario.name == "desktop-intake":
            browser("js", "window.scrollTo({top:0,behavior:'instant'})")
        return result
    if not scenario.qa:
        result = read_object(browser("js", "window.checkWorkflowCatalog()"))
        if result.get("registered") is not True:
            raise RuntimeError(f"Catalog comparison failed: {result}")
        return result

    last = ""
    reloaded = False
    signal = scenario.qa.removesuffix("QA") + "Continue"
    review_layout = scenario.name in ("forecast-review", "research-journey", "knowledge-time", "joint-review", "workflow-replay")
    extended = review_layout or scenario.name in ("viewports", "prediction-analysis", "finance-context-mcp",
                                                 "review-load-100", "review-load-1000")
    deadline = time.monotonic() + (1800 if scenario.qa == "kbWorkbenchQA" else 480 if extended else 145)
    while time.monotonic() < deadline:
        result = read_object(browser("js", f"JSON.stringify(window.{scenario.qa} || {{}})"))
        stage = result.get(scenario.signal, "")
        if not isinstance(stage, str):
            raise RuntimeError(f"Invalid scenario stage: {stage!r}")
        if stage and stage != last:
            last = stage
            if stage == "failed":
                raise RuntimeError(json.dumps(result, ensure_ascii=False))
            if scenario.name == "revisions" and stage == "preview":
                browser("screenshot", str(folder / "revision-preview.png"))
                restored = read_object(browser("js", "window.finishWorkflowRevisionQA().then(JSON.stringify)"))
                if restored.get("phase") != "passed":
                    raise RuntimeError("Revision restore failed")
                stage = "reload"
            if stage == "reload" or (scenario.reload_on_pass and stage == "passed" and not reloaded):
                browser("screenshot", str(folder / "before-reload.png"))
                browser("reload")
                browser("wait", "--networkidle")
                launch_checks()
                reloaded = True
            elif stage in scenario.success:
                if stage == "ready-narrow":
                    browser("screenshot", str(folder / "desktop.png"))
                    browser("viewport", "760x920")
                    narrow = read_object(browser("js", "window.workflowChatNarrow().then(JSON.stringify)"))
                    if not (narrow.get("viewport") == 760 and narrow.get("sent") and
                            all(narrow.get(check) is True for check in ("flow", "history", "report"))):
                        raise RuntimeError(f"Narrow workflow chat checks failed: {narrow}")
                    result["narrow"] = narrow
                return result
            elif stage != "starting" and (stage != "running" or scenario.name == "chat"):
                if not re.fullmatch(r"[A-Za-z0-9_-]+", stage):
                    raise RuntimeError(f"Invalid screenshot stage: {stage!r}")
                if review_layout:
                    sizes = ("1920x1080", "1600x1000", "1440x900", "1366x768", "1280x720", "1024x768",
                             "768x1024", "430x932", "390x844", "375x812", "320x740")
                    for size in sizes:
                        browser("viewport", size)
                        layout = read_object(browser("js", "window.measureReview()"))
                        save_json(folder / f"{stage}-{size}.json", layout)
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                        if layout["overflow"] > 1 or layout["blocked"] or not layout["controls"]:
                            raise RuntimeError(f"{stage} {size} 页面操作异常 {layout}")
                    browser("viewport", "1600x1000")
                elif scenario.name == "viewports" or (scenario.name == "prediction-analysis" and stage in (
                    "templates", "basis", "calendar", "basis-error", "material-editor", "material-error",
                    "inputs", "approval", "history",
                )):
                    viewports = ("1366x768", "1440x900", "1600x1000", "1920x1080", "2560x1440",
                                 "1280x800", "1280x720", "1024x768", "768x1024", "430x932", "390x844", "375x812")
                    for size in viewports:
                        browser("viewport", size)
                        layout = read_object(browser("js", "window.measureViewport()"))
                        save_json(folder / f"{stage}-{size}.json", layout)
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                        if layout["overflow"] > 1 or not layout["visible"]:
                            raise RuntimeError(f"{stage} {size} 布局异常 {layout}")
                    browser("viewport", "1600x1000")
                    if scenario.name == "prediction-analysis":
                        browser("screenshot", str(folder / f"{stage}.png"))
                elif scenario.name == "large-directory" and stage == "page":
                    for size in ("1366x768", "1920x1080", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const nav = document.getElementById('tools-pages');
                            document.getElementById('tools-resource-title').scrollIntoView({block:'start'});
                            const clear = [...nav.querySelectorAll('button')].every(button => {
                                const box = button.getBoundingClientRect();
                                return document.elementFromPoint(box.x+box.width/2,box.y+box.height/2) === button;
                            });
                            return clear && nav.offsetWidth && nav.scrollWidth <= nav.clientWidth+1 &&
                              document.documentElement.scrollWidth <= innerWidth+1;
                        })()""".replace("\n"," "))
                        if fits != "true":
                            raise RuntimeError(f"目录分页在 {size} 溢出")
                        browser("screenshot", "--viewport", str(folder / f"page-{size}.png"))
                    browser("viewport", "1600x1000")
                elif scenario.name == TOOL_DIRECTORY:
                    capture_tool_stage(browser, stage, folder)
                elif scenario.name == "node-editing" and stage in ("escape-message", "escape-schema", "escape-prompt"):
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("press", "Escape")
                elif scenario.qa == "modelControlsQA" and stage == "keyboard-slider":
                    browser("press", "ArrowRight")
                elif scenario.name == "node-ports" and stage in ("insert-template", "insert-branch", "insert-again", "copy-group"):
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("press", "Control+d" if stage == "copy-group" else "Enter")
                elif stage == "model-services-mobile":
                    browser("viewport", "390x844")
                    if browser("js", "document.documentElement.scrollWidth <= innerWidth") != "true":
                        raise RuntimeError("The model directory exceeds the narrow viewport")
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "ticker-corrected" and scenario.name == "market-context":
                    browser("screenshot", "--viewport", str(folder / "ticker-corrected-375x812.png"))
                    browser("viewport", "1600x1000")
                elif stage in ("check-light", "check-dark", "common-light", "common-dark", "sources-light", "sources-dark", "home-empty", "home-ready", "home-dark", "comparison-light", "comparison-dark", "lookup-empty", "lookup-found", "lookup-dark", "reports-page", "reports-filtered", "recent-list", "recent-history", "recent-report", "personal-list", "personal-filled", "find-node", "local-get", "call-chain", "debug-run", "close-alert", "watchlist", "industry-input", "industry-report", "daily-input", "daily-report", "ticker-entry",
                               "role-grants", "role-assignment", "role-report", "role-limits", "role-usage", "role-timeout", "role-evidence",
                               "role-expert-assignment", "role-expert-report"):
                    sizes = ("1600x1000", "1366x768", "390x844", "375x812")
                    if stage in ("role-limits", "role-evidence"):
                        sizes += ("1920x1080", "1440x900", "1280x720", "1024x768", "768x1024", "430x932", "320x740")
                    if stage in ("call-chain", "check-light", "check-dark", "common-light", "common-dark", "sources-light", "sources-dark", "home-empty", "home-ready", "home-dark", "comparison-light", "comparison-dark", "lookup-empty", "lookup-found", "lookup-dark"):
                        sizes += ("1920x1080", "1440x900", "1280x720", "1024x768", "768x1024", "430x932")
                    for size in sizes:
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const layer=document.querySelector('#comparison-dialog[open]') ||
                                [...document.querySelectorAll('dialog[open]')].at(-1) || document.documentElement;
                            if (layer.scrollWidth > layer.clientWidth+1) return false;
                            if (window.sourcesQA || window.commonQA || window.checkQA) {
                                const controls=[...layer.querySelectorAll('button,input')].filter(el=>el.checkVisibility());
                                const expected=window.checkQA?'check-dialog':window.commonQA?'common-dialog':'sources-dialog';
                                const fits=layer.id===expected && controls.length>=6 && controls.every(el=>{
                                    el.scrollIntoView({block:'nearest',behavior:'instant'});
                                    const r=el.getBoundingClientRect();
                                    return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                        el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                });
                                layer.scrollTop=0;
                                return fits;
                            }
                            if (window.homeQA) {
                                const targets = [...document.querySelectorAll('[data-view-pane="home"] button,#home-code')]
                                    .filter(el=>el.checkVisibility());
                                return targets.length>=8 && targets.every(el=>{
                                    const r=el.getBoundingClientRect(), y=r.y+r.height/2;
                                    return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                        (y>=innerHeight || y<0 || el.contains(document.elementFromPoint(r.x+r.width/2,y)));
                                });
                            }
                            if (window.comparisonQA) {
                                const table = document.getElementById('comparison-table');
                                const controls = layer.querySelectorAll('button:not([hidden])');
                                return layer.id==='comparison-dialog' && table.scrollWidth<=table.clientWidth+1 &&
                                    controls.length===4 && [...controls].every(el=>{
                                        const r=el.getBoundingClientRect();
                                        return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                            el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                    });
                            }
                            if (window.lookupQA) {
                                const targets = [...layer.querySelectorAll('button, input, select')].filter(el => el.checkVisibility());
                                return layer.id==='lookup-dialog' && targets.length>=5 && targets.every(el=>{
                                    const r=el.getBoundingClientRect();
                                    return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                        el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                });
                            }
                            if (window.reportsQA) {
                                const targets = document.querySelectorAll('#reports-refresh, #reports-form button, .report-entry:first-child button');
                                return targets.length >= 4 && [...targets].every(el => {
                                    const r=el.getBoundingClientRect();
                                    return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                        el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                });
                            }
                            if (window.recentQA) {
                                const target = layer.querySelector('iframe.wfchat-report, [data-research-id] button');
                                if (!target) return false;
                                const r=target.getBoundingClientRect();
                                return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                    target.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                            }
                            if (window.personalWatchQA) {
                                const targets=window.personalWatchQA.stage==='personal-list' ?
                                    [...layer.querySelectorAll('button,input')] : [document.getElementById('p-subject')];
                                return targets.length>0 && targets.every(el=>{
                                    const r=el.getBoundingClientRect();
                                    return r.width>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                        el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                });
                            }
                            const peer = window.libraryQA?.stage;
                            if (peer?.startsWith('daily-')) {
                                const input=peer==='daily-input';
                                const info=layer.querySelector(input?'textarea[name=quotes]':'.breadth-bar');
                                if (!info || info.scrollWidth>info.clientWidth+1) return false;
                                info.scrollIntoView({block:'center',behavior:'instant'});
                                const r=info.getBoundingClientRect();
                                return r.width>0 && r.height>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                    info.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                            }
                            if (peer?.startsWith('industry-')) {
                                const info = layer.querySelector(peer==='industry-input'?'textarea[name=samples]':'.wfchat-answer');
                                if (!info) return false;
                                info.scrollIntoView({block:'center',behavior:'instant'});
                                const r=info.getBoundingClientRect();
                                return r.width>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                    info.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                            }
                            const stage = window.financeContextQA?.stage?.replace('role-expert-', 'role-');
                            if (stage?.startsWith('role-')) {
                                if (stage==='role-evidence'){
                                    const host=document.getElementById('sec-agent-review');
                                    const controls=[...host.querySelectorAll('summary')];
                                    const fits=controls.length>=4 && controls.every(el=>{
                                        el.scrollIntoView({block:'center',behavior:'instant'});
                                        const r=el.getBoundingClientRect();
                                        return r.width>0 && r.right<=innerWidth+1 && r.left>=0 &&
                                            el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                    });
                                    host.querySelector('[data-review-step="risk"] summary').scrollIntoView({block:'center',behavior:'instant'});
                                    return fits && host.scrollWidth<=host.clientWidth+1;
                                }
                                const usage = ['role-usage','role-timeout'].includes(stage);
                                const el = stage === 'role-limits' ? document.querySelector('#role-prediction-max_calls').closest('.role-limits') :
                                    usage ? document.querySelector('#sec-usage') :
                                    stage === 'role-report' ? document.querySelector('#report details[open]:has(.source-excerpt)') :
                                    stage === 'role-grants' ? document.querySelector('[data-role-binding]:checked') :
                                    document.querySelector('[data-assign-tool]');
                                if (!el) return false;
                                if (stage !== 'role-assignment') el.scrollIntoView({block:'center',behavior:'instant'});
                                const targets = stage === 'role-limits' ? el.querySelectorAll('input') :
                                    usage ? [...el.querySelectorAll('dd')].slice(-2) :
                                    stage === 'role-assignment' ? document.querySelectorAll('[data-assign-tool]') :
                                    stage === 'role-report' ? el.querySelectorAll('.source-excerpt p') : [el];
                                return targets.length > 0 && [...targets].every(node => {
                                    const r=node.getBoundingClientRect();
                                    return r.width > 0 && node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                                });
                            }
                            const b=document.querySelector('[data-chain-back],[data-edit-ticker]');
                            if (!b) return true;
                            const r=b.getBoundingClientRect();
                            return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===b;
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"弹窗溢出或返回操作不可达 {stage} {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                    browser("viewport", "375x812" if stage in ("call-chain", "ticker-entry") else "1600x1000")
                elif stage in ("call-timeline", "call-recovered") and scenario.name == "tool-recovery":
                    for size in ("1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const dialog=document.querySelector('dialog.workflow-call-location[open]');
                            const list=dialog.querySelector('.call-timeline');
                            list.scrollIntoView({block:'center'});
                            return list.open && dialog.scrollWidth<=dialog.clientWidth+1 &&
                                list.scrollWidth<=list.clientWidth+1 && [...list.querySelectorAll('button')].every(btn=>{
                                    const r=btn.getBoundingClientRect();
                                    return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===btn;
                                });
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"调用时间线溢出或尝试按钮不可达 {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "recovery-debug" and scenario.name == "tool-recovery":
                    browser("screenshot", str(folder / "recovery-debug.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const dialog = document.querySelector("dialog.workflow-run-dialog[open]");
                        const box = dialog.getBoundingClientRect();
                        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight &&
                          dialog.scrollWidth <= dialog.clientWidth;
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("Tool recovery dialog exceeds narrow viewport")
                    browser("screenshot", str(folder / "recovery-debug-narrow.png"))
                    browser("viewport", "1600x1000")
                elif stage in ("mapping-preview", "mapping-chain", "mapping-compare") and scenario.name == "tool-mapping":
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const dialog = document.querySelector("dialog.workflow-run-dialog[open],dialog.tt-dialog[open]");
                        const box = dialog.getBoundingClientRect();
                        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight &&
                          dialog.scrollWidth <= dialog.clientWidth;
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("Mapping preview exceeds narrow viewport")
                    browser("screenshot", str(folder / f"{stage}-narrow.png"))
                    browser("viewport", "1600x1000")
                elif stage in ("paths", "run-paths") and scenario.name == "revisions":
                    for size in ("1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const path=document.querySelector('.revision-path[open]');
                            const dialog=path.closest('dialog');
                            path.scrollIntoView({block:'center'});
                            const box=path.getBoundingClientRect(), rect=dialog.getBoundingClientRect();
                            const controls=[path.querySelector('select'),path.querySelector('[data-node=report]'),
                                ...path.querySelectorAll('.revision-node button')];
                            return box.left>=0 && box.right<=innerWidth && rect.right<=innerWidth &&
                                path.scrollWidth<=path.clientWidth+1 && dialog.scrollWidth<=dialog.clientWidth+1 &&
                                controls.every(control=>{
                                    const r=control.getBoundingClientRect();
                                    return r.top>=rect.top && r.bottom<=rect.bottom &&
                                        document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===control;
                                });
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"路径出口或节点定位不可达 {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                        if stage == "run-paths":
                            reachable = browser("js", """(() => {
                                const host=document.querySelector('.revision-runs');
                                host.scrollIntoView({block:'center'});
                                const select=host.querySelector('select');
                                const r=select.getBoundingClientRect();
                                return select.value && host.scrollWidth<=host.clientWidth+1 &&
                                    document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===select;
                            })()""".replace("\n", " "))
                            if reachable != "true":
                                raise RuntimeError(f"目标版本任务选择不可达 {size}")
                            browser("screenshot", "--viewport", str(folder / f"run-picker-{size}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "call-location" and scenario.name == "contract-history":
                    for size in ("1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const dialog=document.querySelector('dialog.workflow-call-location[open]');
                            const r=dialog.getBoundingClientRect();
                            const close=dialog.querySelector('header button'), box=close.getBoundingClientRect();
                            return r.left>=0 && r.right<=innerWidth && r.bottom<=innerHeight &&
                                dialog.scrollWidth<=dialog.clientWidth+1 && dialog.querySelectorAll('.revision-target').length===2 &&
                                document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)===close;
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"历史节点详情溢出或关闭按钮不可达 {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "citation-document":
                    for size in ("1600x1000", "1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const info=document.querySelector('#knowledge-detail [data-publication=precise]');
                            if (!info) return false;
                            info.scrollIntoView({block:'center',behavior:'instant'});
                            const r=info.getBoundingClientRect();
                            return r.width>0 && r.left>=0 && r.right<=innerWidth+1 && info.scrollWidth<=info.clientWidth+1 &&
                                info.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                        })()""".replace("\n", " "))
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                        if fits != "true":
                            raise RuntimeError(f"引用文档时间不可见 {size}")
                    browser("viewport", "1600x1000")
                elif stage in ("upgrade-impact", "export-impact", "rollback-impact"):
                    for size in ("1600x1000", "1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const label=document.querySelector('dialog[open] [data-contract-state=changed],dialog[open] [data-export-impact]');
                            const dialog=label.closest('dialog');
                            const button=label.closest('.pd-flow')?.querySelector('button') || dialog.querySelector('button[type=submit]');
                            button.scrollIntoView({block:'center',behavior:'instant'});
                            return dialog.scrollWidth <= dialog.clientWidth+1 && [label,button].every(node=>{
                                const r=node.getBoundingClientRect();
                                return r.width>0 && r.left>=0 && r.right<=innerWidth+1 &&
                                    node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
                            });
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"升级影响或操作按钮不可达 {stage} {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "saved-comparison" and scenario.name == "contract-history":
                    for size in ("1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const dialog=document.querySelector('dialog.workflow-chat-dialog[open]');
                            const panel=dialog.querySelector('.revision-pair');
                            const fields=panel.querySelector('.wl-check details');
                            dialog.scrollTop=0;
                            const button=panel.querySelector('.primary');
                            const box=button.getBoundingClientRect();
                            return fields.open && dialog.scrollWidth<=dialog.clientWidth+1 &&
                                panel.scrollWidth<=panel.clientWidth+1 && dialog.getBoundingClientRect().right<=innerWidth &&
                                document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)===button;
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"版本对照溢出或操作不可达 {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                        fits = browser("js", """(() => {
                            const box=document.querySelector('.revision-impact');
                            box.scrollIntoView({block:'center'});
                            const rect=box.getBoundingClientRect();
                            const dialog=box.closest('dialog').getBoundingClientRect();
                            return rect.top>=dialog.top && rect.bottom<=dialog.bottom &&
                                rect.left>=0 && rect.right<=innerWidth && box.scrollWidth<=box.clientWidth+1;
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"下游影响未完整显示 {size}")
                        browser("screenshot", "--viewport", str(folder / f"saved-impact-{size}.png"))
                        if size == "375x812":
                            browser("js", "document.querySelector('.revision-tool').scrollIntoView({block:'center'})")
                            browser("screenshot", "--viewport", str(folder / "saved-fields-375x812.png"))
                    browser("viewport", "1600x1000")
                elif stage == "field-diff" and scenario.name == "contract-history":
                    for size in ("1366x768", "390x844", "375x812"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const dialog=document.querySelector('dialog.workflow-issues[open]');
                            const diff=dialog.querySelector('.wl-check details');
                            diff.scrollIntoView({block:'center'});
                            const rect=diff.getBoundingClientRect();
                            return diff.open && rect.top>=0 && rect.bottom<=innerHeight &&
                                dialog.scrollWidth<=dialog.clientWidth+1 && diff.scrollWidth<=diff.clientWidth+1;
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"工具字段变化未完整显示 {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                        reachable = browser("js", """(() => {
                            const button=document.querySelector('.wl-choice .primary:not(:disabled)');
                            button.scrollIntoView({block:'center'});
                            const r=button.getBoundingClientRect();
                            return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===button;
                        })()""".replace("\n", " "))
                        if reachable != "true":
                            raise RuntimeError(f"工具字段变化确认按钮不可达 {size}")
                    browser("viewport", "1600x1000")
                elif stage in ("draft-bindings", "contract-drift", "contract-rebind") and scenario.name == "plugin-details":
                    for size in ("1366x768", "390x844"):
                        browser("viewport", size)
                        fits = browser("js", """(() => {
                            const dialog=document.querySelector('dialog.workflow-issues[open]');
                            const list=dialog.querySelector('.binding-preview');
                            return list.open && list.scrollWidth <= list.clientWidth + 1 &&
                                dialog.scrollWidth <= dialog.clientWidth + 1 && dialog.getBoundingClientRect().right <= innerWidth;
                        })()""".replace("\n", " "))
                        if fits != "true":
                            raise RuntimeError(f"工具引用预览溢出 {size}")
                        if stage == "contract-rebind":
                            reachable = browser("js", """(() => {
                                const box=document.querySelector('dialog.workflow-issues[open] .wl-choice');
                                const button=box.querySelector('.primary:not(:disabled)');
                                button.scrollIntoView({block:'nearest'});
                                const rect=button.getBoundingClientRect();
                                return document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2)===button &&
                                    box.textContent.includes('旧版指纹');
                            })()""".replace("\n", " "))
                            if reachable != "true":
                                raise RuntimeError(f"重新绑定确认按钮不可达 {size}")
                        browser("screenshot", "--viewport", str(folder / f"{stage}-{size}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "impact" and scenario.name == "plugin-details":
                    browser("screenshot", str(folder / "impact.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const dialog = document.querySelector("dialog.pd-dialog[open]");
                        const box = dialog.getBoundingClientRect();
                        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight &&
                          [...dialog.querySelectorAll(".pd-body,footer")].every(el=>el.scrollWidth<=el.clientWidth);
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("Plugin impact dialog exceeds narrow viewport")
                    browser("screenshot", str(folder / "impact-narrow.png"))
                    browser("viewport", "1600x1000")
                elif stage in ("dependencies-blocked", "replace-tool"):
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const dialog = document.querySelector("dialog.workflow-issues[open]");
                        const box = dialog.getBoundingClientRect();
                        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight &&
                          dialog.scrollWidth <= dialog.clientWidth;
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("Dependency list exceeds narrow viewport")
                    browser("screenshot", str(folder / ("dependencies-narrow.png" if stage == "dependencies-blocked" else "replace-tool-narrow.png")))
                    browser("viewport", "1600x1000")
                elif stage == "failure-retry":
                    browser("screenshot", str(folder / "failure-retry.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const dialog = document.querySelector('dialog[aria-label="确认重试此版本"][open]');
                        const box = dialog.getBoundingClientRect();
                        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight &&
                          dialog.scrollWidth <= dialog.clientWidth;
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("Retry dialog exceeds narrow viewport")
                    browser("screenshot", str(folder / "failure-retry-narrow.png"))
                    browser("viewport", "1600x1000")
                elif stage == "template-picker":
                    browser("screenshot", str(folder / "template-picker.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const box = document.querySelector('dialog[aria-label="默认流程模板"][open]').getBoundingClientRect();
                        return box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight;
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("The workflow template picker exceeds the narrow viewport")
                    browser("press", "Tab")
                    focused = browser("js", "Boolean(document.activeElement.closest('[data-template]'))")
                    if focused.strip() != "true":
                        raise RuntimeError("Keyboard focus did not move from search to a template action")
                    browser("press", "Shift+Tab")
                    browser("screenshot", str(folder / "template-picker-narrow.png"))
                    browser("viewport", "1600x1000")
                elif stage == "template-run-input":
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "390x844")
                    fits = browser("js", """(() => {
                        const field = document.getElementById('workflow-chat-input-symbol').getBoundingClientRect();
                        return field.width > 0 && field.left >= 0 && field.right <= innerWidth &&
                            field.top >= 0 && field.bottom <= innerHeight;
                    })()""")
                    if fits.strip() != "true":
                        raise RuntimeError("The required ticker field is outside the narrow viewport")
                    browser("screenshot", str(folder / "template-run-input-narrow.png"))
                    browser("viewport", "1600x1000")
                elif stage == "canvas-narrow":
                    browser("viewport", "390x844")
                    narrow = read_object(browser("js", "window.checkResearchCanvasNarrow().then(JSON.stringify)"))
                    if not all(narrow.get(check) is True for check in ("fits", "hasMessage", "isolated")):
                        raise RuntimeError(f"Narrow canvas checks failed: {narrow}")
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "review-narrow":
                    browser("viewport", "390x844")
                    if browser("js", """(() => {
                      const dlg = document.querySelector('dialog.prediction-review[open]');
                      return dlg && dlg.scrollWidth <= dlg.clientWidth + 1 &&
                        [...dlg.querySelectorAll('button[data-action]')].every(el => el.getBoundingClientRect().right <= innerWidth);
                    })()""") != "true":
                        raise RuntimeError("复核窗口超出窄屏宽度")
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "1600x1000")
                elif stage == "mcp-save-failed" and scenario.name == "standard-tools":
                    for size in ("1600x1000", "1280x720", "768x1024", "390x844", "320x640"):
                        browser("viewport", size)
                        visible = browser("js", """(() => {
                            const dlg=document.querySelector('.tools-dialog-mcp[open]');
                            const foot=dlg.querySelector('footer'), status=foot.querySelector('[role=status]');
                            foot.scrollIntoView({block:'center',behavior:'instant'});
                            const frame=dlg.getBoundingClientRect(), form=foot.closest('form');
                            return document.activeElement===status && form.scrollWidth<=form.clientWidth+1 &&
                                status.textContent.includes('模拟保存错误') &&
                                [status,...foot.querySelectorAll('button')].every(el=>{
                                    const rect=el.getBoundingClientRect();
                                    return rect.width>0 && rect.height>0 && rect.top>=frame.top && rect.bottom<=frame.bottom &&
                                        rect.left>=frame.left && rect.right<=frame.right;
                                });
                        })()""")
                        if visible.strip() != "true":
                            raise RuntimeError(f"{size} MCP 保存失败提示或操作区不可见")
                        browser("screenshot", str(folder / f"{stage}-{size}.png"))
                    browser("viewport", "1600x1000")
                elif scenario.qa == "kbWorkbenchQA" and stage.startswith("single-column-"):
                    if stage == "single-column-start":
                        browser("viewport", "390x844")
                    elif stage == "single-column-tablet":
                        browser("viewport", "1024x768")
                    elif stage == "single-column-end":
                        browser("viewport", "1600x1000")
                    else:
                        browser("screenshot", "--viewport", str(folder / f"{stage}.png"))
                elif scenario.qa == "kbWorkbenchQA" and result.get("layout"):
                    knowledge_layout(browser, folder, stage)
                elif stage == "finance-source-narrow":
                    browser("viewport", "390x844")
                    fitted = browser("js", "document.querySelector('.tools-dialog-finance-source').getBoundingClientRect().width < innerWidth")
                    if fitted.strip() != "true":
                        raise RuntimeError("The financial source dialog exceeds the narrow viewport")
                    browser("screenshot", str(folder / f"{stage}.png"))
                    browser("viewport", "1600x1000")
                else:
                    browser("screenshot", str(folder / f"{stage}.png"))
                browser("js", f"window.{signal}={json.dumps(stage)}")
        time.sleep(.18)
    raise RuntimeError(f"Scenario timed out at {last or 'initialization'}")


def fixture_ports(scenario: Scenario) -> list[int]:
    """Include fixed provider ports shared by otherwise independent cases."""
    ports = {scenario.port}
    ports.update(int(value) for name, value in pairwise(scenario.options) if name.endswith("-port"))
    return sorted(ports - {0})


@contextmanager
def reserve_ports(scenario: Scenario, *, timeout=180):
    """Prevent concurrent runs of this checkout from sharing Windows loopback listeners."""
    from stock_predict_mailer.lock_files import open_lock_file

    directory = TEMP / "workflow-browser" / "ports"
    directory.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    # Lock in port order. Closing the descriptors releases all locks, even on
    # interruption or partial acquisition. No PID files or stale lock deletion.
    with ExitStack() as claims:
        for port in fixture_ports(scenario):
            handle = claims.enter_context(open_lock_file(directory / f"{port}.lock"))
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"验收端口 {port} 仍由其他浏览器场景使用，未启动 {scenario.name}") from exc
                    time.sleep(.2)
        yield


def run_scenario(scenario: Scenario, folder: Path, browse: Path, env: dict) -> dict:
    folder.mkdir()
    log = folder / "fixture.log"
    screenshot = folder / "final.png"
    origin = f"http://127.0.0.1:{scenario.port}"
    trace_path = folder / ("model-and-market.json" if scenario.name == "market-context" else "model-and-mcp.json")
    traced = scenario.name in (TOOL_DIRECTORY, "finance-context-mcp", "market-context", "tool-input-preview")
    options = scenario.options + (("--tool-evidence", str(trace_path)) if traced else ())
    if scenario.name in ("model-services", "node-trained"):
        options += ("--model-service-evidence", str(folder / "model-requests.json"))
    if scenario.name == "node-chain":
        options += ("--node-chain-evidence", str(folder / "model-observations.json"))
    if scenario.name == "joint-review":
        options += ("--joint-evidence", str(folder / "joint-evidence.json"))
    if scenario.name == "workflow-replay":
        options += ("--replay-fixture",)
    with reserve_ports(scenario), log.open("wb") as output:
        fixture = subprocess.Popen([sys.executable, "-u", "tests/" + scenario.fixture, "--port", str(scenario.port),
                                    "--stop-on-stdin-eof", *options], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                   stdout=output, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        opened = False
        failure = None
        try:
            wait_console_fixture(fixture, origin, options, lambda: log.read_text(encoding="utf-8", errors="replace"))
            opened = True
            result = run_checks(scenario, origin, folder, browse, env)
            browser_command(browse, env, "screenshot", str(screenshot))
        except RUN_ERRORS as exc:
            failure = exc
            if opened:
                try:
                    browser_command(browse, env, "screenshot", str(folder / "failed.png"))
                except RUN_ERRORS:
                    pass
            raise
        except KeyboardInterrupt as exc:
            failure = exc
            raise
        finally:
            try:
                stop_fixture(fixture)
            except RUN_ERRORS as exc:
                if isinstance(failure, KeyboardInterrupt):
                    print(f"Fixture cleanup: {exc}", file=sys.stderr)
                elif failure is not None:
                    raise RuntimeError(f"{failure}\nFixture cleanup: {exc}") from failure
                else:
                    raise
    if fixture.returncode:
        raise RuntimeError(f"Console fixture exited with status {fixture.returncode}; see fixture.log")
    if scenario.name == "node-chain":
        result["observed"] = read_object((folder / "model-observations.json").read_text(encoding="utf-8"))
        if result["observed"] != {"synthetic": True, "requests": 3, "matched": [True, True, True]}:
            raise RuntimeError("模型调用次数、实际消息、参数或结构化字段与首链不一致")
    if scenario.name == "joint-review":
        expected = {"synthetic": True, "calls": 8, "roles": {"研究": 4, "风控": 4},
                    "same_evidence": True, "independent": True, "no_tools": True}
        result["observed"] = read_object((folder / "joint-evidence.json").read_text(encoding="utf-8"))
        if result["observed"] != expected:
            raise RuntimeError("联合复核模型调用次数、角色或证据边界异常")
    if scenario.name == TOOL_DIRECTORY:
        save_json(folder / "browser-rounds.json", result)
        try:
            observations = verify_tool_observations(result, read_object(trace_path.read_text(encoding="utf-8")))
        except (KeyError, TypeError, IndexError) as exc:
            raise RuntimeError(f"Tool evidence has missing or invalid fields: {exc}") from exc
        save_json(folder / "observations.json", observations)
        result["observations"] = "observations.json"
    if scenario.name == "finance-context-mcp":
        trace = read_object(trace_path.read_text(encoding="utf-8"))
        offset = 0
        for task in result["tasks"]:
            end = offset + len(task["chosen"])
            actual = trace["mcp_calls"][offset:end]
            expected = result["expected_calls"][offset:end]
            if task.get("role_tools"):  # Only parallel role calls may finish out of selection order.
                verify_role_observations(task, trace["model_requests"])
                actual.sort(key=lambda call: call["tool"])
                expected.sort(key=lambda call: call["tool"])
            if actual != expected:
                raise RuntimeError(f"Local financial MCP calls differ for task {task['id']}: {actual}")
            offset = end
        if offset != len(trace["mcp_calls"]) or offset != len(result["expected_calls"]):
            raise RuntimeError("Unexpected number of local financial MCP calls")
        model_tools = [tool["function"] for call in trace["model_requests"] for tool in call.get("tools", [])]
        if not model_tools or any(set(tool["parameters"]["properties"]) != {"subject"} for tool in model_tools):
            raise RuntimeError("The model's tool declarations must stay subject-only")
        result["trace"] = trace_path.name
    if scenario.name == "tool-input-preview":
        trace = read_object(trace_path.read_text(encoding="utf-8"))
        if trace["mcp_calls"] != result["expected_calls"]:
            raise RuntimeError("MCP tool ran during preview or received arguments from the wrong round")
        result["trace"] = trace_path.name
    if scenario.name == "market-context":
        trace = read_object(trace_path.read_text(encoding="utf-8"))
        expected = []
        for task in result["tasks"]:
            request = task["request"]
            code, exchange = request["subject"].lower().split(".")
            expected.extend({"symbol": exchange + code, "as_of": request["generated_at"]} for item in task["activity"]
                            if item["binding"] in ("stock:daily_bars", "stock:market_context") and item["attempts"] == 1)
        if trace["market_calls"] != expected:
            raise RuntimeError("Actual market calls differ from the task subjects, cutoffs or dispatch receipts")
        result["trace"] = trace_path.name
    screenshot.rename(folder / "passed.png")
    return result


def save_json(path: Path, result) -> None:
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def stop_browser(browse: Path, env: dict, state: Path, daemon: subprocess.Popen | None) -> None:
    error = None
    try:
        if state.is_file():
            try:
                browser_command(browse, env, "stop")
            except RUN_ERRORS as exc:
                # Some daemon versions close the connection before acknowledging stop.
                if state.is_file():
                    error = exc
    finally:
        if daemon and daemon.poll() is None:
            try:
                daemon.wait(timeout=5)
            except subprocess.TimeoutExpired:
                terminate_process(daemon)
                if error is None:
                    error = RuntimeError("gstack daemon did not stop gracefully")
    if error is not None:
        raise error
    if state.is_file():
        raise RuntimeError("gstack state remained after stop; see daemon.log")


def run_suite(scenarios: list[Scenario], browse: Path | None, folder: Path) -> int:
    state = folder / "browse.json"
    env = {**os.environ, "BROWSE_STATE_FILE": str(state), "BROWSE_PARENT_PID": "0", "BROWSE_NO_AUTOSTART": "0", "GSTACK_HOME": str(folder / "gstack"),
           "CHROMIUM_PROFILE": str(folder / "chromium"), "TMP": str(TEMP), "TEMP": str(TEMP), "TMPDIR": str(TEMP),
           "NO_PROXY": "127.0.0.1,localhost", "PYTHONIOENCODING": "utf-8"}
    env["no_proxy"] = env["NO_PROXY"]
    results = {scenario.name: {"status": "not_run"} for scenario in scenarios}
    errors = []
    phase = "startup"
    interrupted = False
    gstack = None
    daemon = None
    try:
        gstack = find_browse(browse)
        # Some Windows gstack releases ship this separate Node daemon.
        server = gstack.with_name("server-node.mjs")
        with (folder / "daemon.log").open("wb") as daemon_log:
            if os.name == "nt" and server.is_file():
                # Node cannot spawn npm's Windows .cmd shim as a native Bun process.
                if not shutil.which("bun.exe") and (shim := shutil.which("bun.cmd")):
                    bun = Path(shim).parent / "node_modules" / "bun" / "bin" / "bun.exe"
                    if bun.is_file():
                        env["PATH"] = str(bun.parent) + os.pathsep + env["PATH"]
                daemon = subprocess.Popen(["node", server], cwd=ROOT, env=env, stdout=daemon_log, stderr=subprocess.STDOUT,
                                          creationflags=NO_WINDOW)
                wait_ready(daemon, "gstack daemon", state.is_file)
            browser_command(gstack, env, "viewport", "1600x1000")
            phase = "run"
            env["BROWSE_NO_AUTOSTART"] = "1"
            for scenario in scenarios:
                case = folder / scenario.name
                try:
                    result = {"status": "passed", "evidence": run_scenario(scenario, case, gstack, env)}
                except RUN_ERRORS as exc:
                    result = {"status": "failed", "error": str(exc)}
                except KeyboardInterrupt:
                    result = {"status": "interrupted"}
                    interrupted = True
                results[scenario.name] = result
                if case.is_dir():
                    save_json(case / "result.json", result)
                print(f"{scenario.name}: {result['status']}" + (f" · {result['error']}" if "error" in result else ""), flush=True)
                if interrupted:
                    break
    except RUN_ERRORS as exc:
        errors.append({"phase": phase, "message": str(exc)})
        print(f"Workflow browser {phase}: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        if gstack is not None:
            try:
                stop_browser(gstack, env, state, daemon)
            except RUN_ERRORS as exc:
                errors.append({"phase": "cleanup", "message": str(exc)})
                print(f"gstack cleanup: {exc}", file=sys.stderr)
            except KeyboardInterrupt:
                interrupted = True
        counts = dict.fromkeys(("passed", "failed", "interrupted", "not_run"), 0)
        for result in results.values():
            counts[result["status"]] += 1
        status = "interrupted" if interrupted else "failed" if errors or counts["passed"] != len(scenarios) else "passed"
        code = {"passed": 0, "failed": 1, "interrupted": 130}[status]
        save_json(folder / "summary.json", results)
        save_json(folder / "run.json", {"status": status, "exit_code": code, "counts": counts, "errors": errors})
    return code


def main() -> int:
    names = [scenario.name for group in GROUPS.values() for scenario in group]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browse", type=Path, help="Path to the installed gstack executable")
    parser.add_argument("--group", choices=GROUPS, help="Run a single group")
    parser.add_argument("--case", choices=names, action="append", help="Run selected scenarios (repeatable)")
    parser.add_argument("--list", action="store_true", help="List scenarios without starting gstack")
    parser.add_argument("--knowledge-layout", action="store_true", help="Capture six viewport sizes in two themes in kb-workbench")
    parser.add_argument("--knowledge-ollama", action="store_true",
                        help="Use local Ollama embeddings for kb-workbench (synthetic documents only)")
    args = parser.parse_args()
    scenarios = [scenario for name, group in GROUPS.items() if not args.group or name == args.group for scenario in group
                 if not args.case or scenario.name in args.case]
    if not scenarios or args.case and set(args.case) - {scenario.name for scenario in scenarios}:
        parser.error("Selected cases must belong to the selected group")
    if args.knowledge_layout or args.knowledge_ollama:
        if "kb-workbench" not in {s.name for s in scenarios}:
            parser.error("Select --case kb-workbench to run the knowledge acceptance options")
        flags = json.dumps({"layout": args.knowledge_layout, "ollama": args.knowledge_ollama})
        scenarios = [replace(s, options=("--knowledge-embeddings",) if args.knowledge_ollama else (),
                             prepare=f"window.kbRunFlags={flags}") if s.name == "kb-workbench" else s for s in scenarios]
    if args.list:
        print("\n".join(scenario.name for scenario in scenarios))
        return 0
    try:
        outputs = TEMP / "workflow-browser"
        outputs.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix="run-", dir=outputs))
        print(f"Evidence: {folder}", flush=True)
        return run_suite(scenarios, args.browse, folder)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Workflow browser acceptance: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
