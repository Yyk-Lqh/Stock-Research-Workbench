# Stock-Research-Workbench

[![CI on main](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Linux and Windows](https://img.shields.io/badge/CI-Linux%20%7C%20Windows-475569)](.github/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/License-MIT-22c55e)](LICENSE)

**English** · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

**A local workbench for stock research and forecast review.** Check a forecast against the evidence available when it was made. Trace reports to their sources, build repeatable visual workflows, and compare forecasts with actual outcomes.

[Quick start](#quick-start) · [Console modes](#console-modes) · [Forecast review](#forecast-review) · [Documentation](#documentation) · [Development](#development)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-canvas-dark.png">
  <img alt="Professional workflow with ten connected nodes, from forecast input and validation to analysis, charts, a report and optional email. The selected analysis node uses a Mock model." src="docs/assets/workflow-canvas-light.png" width="1440">
</picture>

*The built-in System Analysis workflow. Select the main analysis node to inspect its model, allowed tools and instructions.*

## Quick start

Install Git, Python 3.11 or later and [uv](https://docs.astral.sh/uv/getting-started/installation/). Once the dependencies are installed, the sample runs offline without an API key, a market data account or an email server.

```shell
git clone https://github.com/Yyk-Lqh/Stock-Research-Workbench.git
cd Stock-Research-Workbench
uv sync --locked
uv run stock-research-workbench --config config/agent-example.toml console --port 8767
```

Keep the terminal open. The console uses Chinese labels. If port `8767` is busy, change `--port` and use that port in the local links below.

1. Open [Quick start in the console](http://127.0.0.1:8767/#overview) and click **用示例预测试一遍**. This fills in a synthetic `DEMO.SZ` forecast and selects a local Mock model.
2. Enter `请概括预测方向、依据和主要风险` (summarize the forecast, evidence and risks). Click **发送消息** (Send) to start the run.
3. Click **查看报告** (View report). Look for the synthetic data label, the cited evidence and the limitations. You can reopen the report by searching for `DEMO.SZ` in **任务记录** (Task history).

To try your own data, start a new analysis. In **设置 → 模型服务** (Settings → Models), configure and test [Ollama or an OpenAI-compatible service](docs/model-services.md). Select the model before submitting the next question.

<details>
<summary>Run a command-line demo and inspect the output</summary>

From the repository root, use the unmodified [example configuration](config/agent-example.toml).

```shell
uv run stock-research-workbench --config config/agent-example.toml run --send
```

The command prints `"analysis_status": "ok"` and a `report` path. Open `report.html` at that path. The same directory under `data/agent-local/analysis/` contains `analysis.json` and `report.txt`.

With the example's file transport, `mail.status` is `simulated` and the message stays on disk as an `.eml` file. With a [live mail configuration](docs/mail-and-running.md), `--send` can deliver real email.

</details>

<details>
<summary>Start from an installed wheel</summary>

If you installed a wheel built with `uv build --wheel`, run these commands in a new directory.

```shell
stock-research-workbench init-config
stock-research-workbench --config workbench.toml run --send
stock-research-workbench --config workbench.toml console --port 8767
```

`init-config` creates a sample configuration and refuses to overwrite an existing file. Workspace paths resolve relative to the configuration file. Existing scripts can continue to call `stock-predict-mailer`.

</details>

## Console modes

| Choose | When you want to | Where to start |
| --- | --- | --- |
| **Standard** · 普通模式 | Import a forecast or use a trained model. Ask follow-up questions and compare reports. | [Research home](docs/workbench-48-home.md) · [Analysis checklist](docs/workbench-48-analysis-check.md) |
| **Professional** · 专业模式 | Run a template in chat, edit a graph, debug one node or replay a saved run. | [Workflow guide](docs/professional-workflow.md) · [Node reference](docs/professional-node-matrix.md) |

**Split the research.** Assign a read-only MCP price tool to a local role for one run. Let an expert query filings as needed using a model with `tool_calls` support. The report shows who queried each source and which results were cited. [Set up roles and tools](docs/control-console.md#按轮分派只读工具) · [Open the in-app walkthrough](http://127.0.0.1:8767/#overview/collaboration)

**Build a reusable workflow.** Start with **系统分析流程** (System Analysis) or **股票综合研究** (Stock Research). On the canvas, **节点说明** opens the matching [node manual](http://127.0.0.1:8767/#overview/nodes). Return to the same node, test the flow, then save a version. [Debugging and replay](docs/professional-workflow.md#在运行记录中核对实际路径)

## Forecast review

For a five-trading-day forecast, decide which price, time zone and baseline to use **before** the outcome is known.

1. Select **本轮先归档预测，再进行分析** to **archive** the forecast and evaluation rules before analysis. The forecast generation time sets the cutoff for evidence.
2. **Record the outcome** in **研究首页 → 预测复盘** (Forecast review) when the forecast is due. Enter a value and source, import an observation, or authorize a daily price lookup for this request. Opening a record alone does not fetch prices.
3. **Preview** the evaluation and confirm to save a receipt. Compare the forecast and baseline on the same eligible observations. Synthetic and real samples stay separate.

The review list and observation preview show Shanghai time. Expand a record to check the original timestamps and evaluation time zone.

[Review a forecast](docs/workbench-48-forecast-review.md) · [Import observations](docs/observation-preview.md) · [Scoring rules](docs/forecast-evaluation.md)

> [!IMPORTANT]
> [Back up the workspace](docs/workspace-backup.md) before upgrading. Older builds cannot read [version 2 receipts](docs/forecast-evaluation.md#评价回执兼容性) from newly accepted daily prices. For rollback, restore a separate copy of the pre-upgrade backup.

## Knowledge and RAG

Both modes can retrieve published documents and open the exact version behind a citation. In Standard mode, sharing excerpts with the analysis model requires permission for that request. The worker publishes a new document version only after indexing succeeds. If an update fails, the previous version remains searchable.

Preview [financial statements, tables and other document types](docs/knowledge-parsing.md) before importing. Check the issuer, reporting period, disclosure time and actual availability. The job list shows progress and lets you cancel or retry. Search up to four libraries in the same access scope, combine metadata filters and choose keyword, vector or automatic retrieval. An optional local reranker works without another model. In Standard mode you can preview the evidence and narrow access for each role.

In **模型服务** (Models), test a local Ollama chat model before asking for a cited answer. The connection test uses a synthetic excerpt. Cited answers and forecast analysis have separate checks. Confirm who will receive the excerpts for each answer, then open the cited version to check the facts.

[Retrieval benchmarks and false positives](docs/knowledge-retrieval-quality.md) · [Experts, roles and read-only tools](docs/knowledge-modes.md) · [Forecast cutoff and risk review example](examples/workflows/knowledge-prediction-review.json) · [Upgrade and verification report (Chinese)](docs/knowledge-enhancement-delivery.md)

<details>
<summary>Try retrieval with a sample document and workflow</summary>

Start Ollama locally. In a second terminal at the repository root, run the worker with the same configuration and key as the console.

```shell
ollama pull embeddinggemma:latest
uv run --locked --extra knowledge stock-research-workbench --config config/agent-example.toml knowledge-worker --poll 2
```

1. In **知识库** (Knowledge), add the [synthetic document](examples/workflows/knowledge-rag-sample.txt) to the default library. Wait for the worker to publish its index.
2. Import the [sample workflow](examples/workflows/knowledge-rag.json) on the canvas and select Mock for the LLM node.
3. Ask `光锥仓位复核`. Use **查看来源定位** to check the text and version. Expand **查看完整输出 JSON** to compare the IDs under `可核对来源` with `sources`. In a library containing only the sample, `ZephyrMuonTelescope` returns an empty list and skips the LLM.

[Retrieval and indexing](docs/private-knowledge.md) · [Index migration](docs/knowledge-cutover-runbook.md) · [Example verification](docs/professional-workflow-acceptance.md)

</details>

## Runtime flow

A forecast run validates the inputs and writes a report. A workflow can also start from a text question. Both modes can retrieve authorized sources. If you request email delivery, the workbench queues a copy in a persistent outbox.

[![How forecasts, document publication, workflows, delivery and later evaluation connect](docs/assets/runtime-flow.en.svg)](docs/runtime-flow.md)

## Documentation

The console runs on the local machine for a single user. The sample uses a development database and local key when `STOCK_PREDICT_MAILER_MASTER_KEY` is unset. Keep the original workspace path and key to reopen encrypted data. Protect local indexes and excerpts with file permissions.

Most detailed guides are in Chinese. The [runtime overview](docs/runtime-flow.md) and [contribution guide](CONTRIBUTING.md) are bilingual.

| Task | Resources |
| --- | --- |
| Find a feature or troubleshoot startup | [Guide chapters](docs/console-workbench.md#使用指引) · [Console setup](docs/control-console.md) · [Service status](docs/runtime-lifecycle.md) |
| Connect models and data | [Analysis and trained models](docs/model-services.md) · [Offline data](docs/workbench-44-offline-data.md) · [Input contracts](docs/interfaces.md) |
| Inspect a research run | [Report comparison](docs/workbench-48-comparison.md) · [Tool history](docs/workbench-37.md) · [Conversation memory](docs/conversation-memory.md) |
| Extend and operate the workbench | [Console API](docs/control-api.md) · [Plugins](docs/workbench-plugins-guide.md) · [Mail](docs/mail-and-running.md) · [Backup](docs/workspace-backup.md) |
| Follow the project | [Documentation index](docs/README.md#start-and-integrate) · [Changelog](CHANGELOG.md) · [Report an issue](https://github.com/Yyk-Lqh/Stock-Research-Workbench/issues) |

This is a research tool. It does not place trades or guarantee returns. Review the [security policy](SECURITY.md) before connecting external services or sharing diagnostic output.

## Development

```shell
uv sync --locked --all-extras
uv run ruff check src/stock_predict_mailer src/mcp_server tests scripts
uv run python -m unittest discover -s tests -v
uv run python scripts/build_console.py --check --check-budget
uv run python scripts/build_schema_catalog.py --check
uv run python scripts/build_runtime_diagram.py --check
uv run --locked python scripts/check_installed_wheel.py
```

[CI](.github/workflows/ci.yml) runs on Linux and Windows with Python 3.11 and 3.13. After editing the console modules, regenerate the bundle with `uv run python scripts/build_console.py`. See [browser checks](docs/professional-workflow.md#本机复跑) and [local release checks](docs/workbench-52.md).

[Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [MIT license](LICENSE)
