# Stock-Research-Workbench

[![主分支 CI](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Linux 与 Windows](https://img.shields.io/badge/CI-Linux%20%7C%20Windows-475569)](.github/workflows/ci.yml)
[![MIT 许可证](https://img.shields.io/badge/License-MIT-22c55e)](LICENSE)

[English](README.md) · **简体中文** · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

**在本机完成股票研究与预测复盘。** 你可以用预测生成时已有的资料核对依据，从报告追溯原文，把常用分析步骤保存为可视化流程，到期后再对照实际结果复盘。

[快速开始](#快速开始) · [控制台模式](#控制台模式) · [预测复盘](#预测复盘) · [文档导航](#文档导航) · [开发与验证](#开发与验证)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/workflow-canvas-dark.png">
  <img alt="专业模式中的十个节点串联预测输入、资料校验、分析、图表、报告与可选的邮件交付。选中的主分析节点使用 Mock 模型。" src="docs/assets/workflow-canvas-light.png" width="1440">
</picture>

*内置的「系统分析流程」。选中主分析节点，可以在右侧查看模型、允许使用的工具和分析指令。*

## 快速开始

准备 Git、Python 3.11 或更高版本，以及 [uv](https://docs.astral.sh/uv/getting-started/installation/)。安装依赖后，示例可离线运行，无需 API 密钥、行情账号或邮件服务器。

```shell
git clone https://github.com/Yyk-Lqh/Stock-Research-Workbench.git
cd Stock-Research-Workbench
uv sync --locked
uv run stock-research-workbench --config config/agent-example.toml console --port 8767
```

保持终端运行。如果 `8767` 端口已被占用，修改 `--port` 的值，并把下方本机链接中的端口改成同一个值。

1. 打开[使用指引的「快速上手」](http://127.0.0.1:8767/#overview)，点击 **用示例预测试一遍**。工作台会填入 `DEMO.SZ` 的合成预测，选用本机 Mock 模型。
2. 输入 `请概括预测方向、依据和主要风险`，点击 **发送消息** 开始分析。
3. 完成后点击 **查看报告**，核对合成数据标记、引用的事实和分析限制。之后可以在 **任务记录** 中搜索 `DEMO.SZ`，重新打开这份报告。

换用自己的资料时，请新建分析。在「设置 → 模型服务」配置并测试[本机 Ollama 或 OpenAI 兼容服务](docs/model-services.md)，提交问题前选好本轮模型。

<details>
<summary>在命令行生成报告和模拟邮件</summary>

在仓库根目录执行以下命令，使用未经修改的[示例配置](config/agent-example.toml)。

```shell
uv run stock-research-workbench --config config/agent-example.toml run --send
```

看到 `"analysis_status": "ok"` 后，按 `report` 字段给出的路径打开 `report.html`。报告保存在 `data/agent-local/analysis/` 下，同一目录里还有 `analysis.json` 和 `report.txt`。

示例采用文件投递，`mail.status` 为 `simulated`，邮件只保存为本机 `.eml` 文件。改用[真实邮件配置](docs/mail-and-running.md)后，`--send` 可能实际发信。

</details>

<details>
<summary>从已安装的 wheel 启动</summary>

如果安装的是通过 `uv build --wheel` 构建的包，请在新目录中运行以下命令。

```shell
stock-research-workbench init-config
stock-research-workbench --config workbench.toml run --send
stock-research-workbench --config workbench.toml console --port 8767
```

`init-config` 生成示例配置，遇到同名文件会拒绝覆盖。工作区路径相对于配置文件解析。已有脚本仍可使用 `stock-predict-mailer` 命令。

</details>

## 控制台模式

| 选择模式 | 适合的任务 | 从这里开始 |
| --- | --- | --- |
| **普通模式** | 导入预测或使用已训练模型生成预测，追问研究结论，比较多份报告。 | [研究首页](docs/workbench-48-home.md) · [分析前检查](docs/workbench-48-analysis-check.md) |
| **专业模式** | 在对话中运行模板，编辑流程画布，调试单个节点，或回放已保存的运行记录。 | [工作流手册](docs/professional-workflow.md) · [节点能力表](docs/professional-node-matrix.md) |

**角色分工。** 在「本轮工具」把只读 MCP 行情工具分给本机预测角色，财报工具留给专家按需查询。专家自主查询需要支持 `tool_calls` 的模型。打开报告，逐项核对谁查了哪些资料、结论引用了哪些结果。[配置角色和工具](docs/control-console.md#按轮分派只读工具) · [进入联用教程](http://127.0.0.1:8767/#overview/collaboration)

**把常用步骤做成流程。** 从「系统分析流程」或「股票综合研究」开始。在画布选中节点，点击 **节点说明** 打开对应的[节点手册](http://127.0.0.1:8767/#overview/nodes)，再返回原节点调试、保存版本。[调试与回放](docs/professional-workflow.md#在运行记录中核对实际路径)

## 预测复盘

假设你想判断未来五个交易日的走势。先约定用哪种价格、哪个时区和什么基准评价，等结果出现后再核对。

1. **事前归档。** 分析前勾选「本轮先归档预测，再进行分析」，固定预测与评价口径。可用证据以预测生成时间为截止点。
2. **到期观测。** 从「研究首页 → 预测复盘」打开记录，填写实际值与来源、导入观测，或授权本次日线查询。打开详情不会自动查询行情。
3. **确认评价。** 预览结果，确认后保存回执。预测与基准采用同一批有效观测，合成与真实样本分开统计。

复盘列表和观测预览按上海时间显示。展开详情可核对原始时间与评价时区。

[复盘操作](docs/workbench-48-forecast-review.md) · [导入观测](docs/observation-preview.md) · [评价规则](docs/forecast-evaluation.md)

> [!IMPORTANT]
> 升级前请[备份工作区](docs/workspace-backup.md)。新采纳的日线观测会生成[版本 2 回执](docs/forecast-evaluation.md#评价回执兼容性)，旧程序无法读取。需要回退时，请单独恢复一份升级前的备份。

## 知识库与 RAG

两种模式都能检索已发布的资料，并从引用打开当时使用的文档版本。普通模式每轮都需要明确授权，才会把原文片段发给分析模型。新版本建好索引后才会发布。更新失败时，仍可检索之前发布的版本。

在「文档」里预览[财报、表格与其他分段方式](docs/knowledge-parsing.md)，核对公司、期间、披露和实际可用时刻。在「导入与索引」查看进度、取消或重试。「召回测试」支持联查同一范围内最多四个库、组合过滤、三种检索方式和可选的本机规则重排。普通模式可先预览再逐轮授权，并进一步限定各协作角色可用的库。

用本机 Ollama 生成带引用的回答时，先到「模型服务」测试对话模型。系统用合成片段单独检查知识问答，普通分析另行检查。逐次核对资料接收方并确认授权，生成后打开原引用版本核对事实。

[检索评测与误召样例](docs/knowledge-retrieval-quality.md) · [专家、角色与只读工具](docs/knowledge-modes.md) · [预测时点与风险复核示例](examples/workflows/knowledge-prediction-review.json) · [本轮交付与验收](docs/knowledge-enhancement-delivery.md)

<details>
<summary>用示例文档和流程验证检索与引用</summary>

启动本机 Ollama。在仓库根目录另开终端，使用与控制台相同的配置和密钥启动知识库处理进程。

```shell
ollama pull embeddinggemma:latest
uv run --locked --extra knowledge stock-research-workbench --config config/agent-example.toml knowledge-worker --poll 2
```

1. 打开 **知识库**，将[合成示例文档](examples/workflows/knowledge-rag-sample.txt)添加到默认库，等待处理进程完成索引并发布。
2. 在流程画布导入[示例流程](examples/workflows/knowledge-rag.json)，为 LLM 节点选择 Mock 模型。
3. 输入 `光锥仓位复核`，点击「查看来源定位」核对原文和版本。展开「查看完整输出 JSON」，对照「可核对来源」和 `sources` 的编号。库里只有示例资料时，问 `ZephyrMuonTelescope` 会跳过生成模型，返回空来源列表。

[检索与索引](docs/private-knowledge.md) · [索引迁移](docs/knowledge-cutover-runbook.md) · [示例验收记录](docs/professional-workflow-acceptance.md)

</details>

## 运行流程

预测分析会先校验输入，再生成报告。专业流程也可以从一个文本问题开始。两种模式都能检索已授权的资料。开启邮件投递后，工作台把待发内容保存到发件箱。

[![预测分析、资料发布、工作流、报告投递与到期评价之间的关系](docs/assets/runtime-flow.zh-CN.svg)](docs/runtime-flow.md#chinese)

## 文档导航

控制台面向本机单用户。未设置 `STOCK_PREDICT_MAILER_MASTER_KEY` 时，示例使用开发数据库和本机开发密钥。重新打开加密资料需要原工作区路径和密钥。请用本机文件权限保护索引和文本片段。

专题手册以中文为主。[运行流程说明](docs/runtime-flow.md#chinese)和[贡献指南](CONTRIBUTING.md#chinese)提供中英文版本。

| 想做的事 | 相关资料 |
| --- | --- |
| 查找功能或排查启动问题 | [使用指引目录](docs/console-workbench.md#使用指引) · [控制台设置](docs/control-console.md) · [运行状态](docs/runtime-lifecycle.md) |
| 连接模型和数据 | [分析模型与训练版本](docs/model-services.md) · [离线快照](docs/workbench-44-offline-data.md) · [输入契约](docs/interfaces.md) |
| 核对研究过程 | [报告对比](docs/workbench-48-comparison.md) · [工具调用历史](docs/workbench-37.md) · [对话记忆](docs/conversation-memory.md) |
| 扩展与维护工作台 | [控制台 API](docs/control-api.md) · [插件](docs/workbench-plugins-guide.md) · [邮件](docs/mail-and-running.md) · [备份](docs/workspace-backup.md) |
| 了解项目进展 | [文档索引](docs/README.md#start-and-integrate) · [更新日志](CHANGELOG.md) · [问题反馈](https://github.com/Yyk-Lqh/Stock-Research-Workbench/issues) |

本项目用于研究，不执行交易，也不保证收益。接入外部服务或分享诊断信息前，请阅读[安全策略](SECURITY.md#chinese)。

## 开发与验证

```shell
uv sync --locked --all-extras
uv run ruff check src/stock_predict_mailer src/mcp_server tests scripts
uv run python -m unittest discover -s tests -v
uv run python scripts/build_console.py --check --check-budget
uv run python scripts/build_schema_catalog.py --check
uv run python scripts/build_runtime_diagram.py --check
uv run --locked python scripts/check_installed_wheel.py
```

[CI](.github/workflows/ci.yml) 覆盖 Linux、Windows 和 Python 3.11、3.13。修改控制台模块后，运行 `uv run python scripts/build_console.py` 重新生成前端资源。另见[浏览器复验](docs/professional-workflow.md#本机复跑)和[本地发布检查](docs/workbench-52.md)。

[贡献指南](CONTRIBUTING.md#chinese) · [行为准则](CODE_OF_CONDUCT.md#chinese) · [MIT 许可证](LICENSE)
