# 第 26 阶段 · 工具目录、历史性能与 MCP 引用检查

2026-12-14 · 分支 `codex/workbench-1214` · 增量基线 `bb6974a` · [上一轮交接](development-handoff.md)

## 从哪里使用

1. 在「工具中心」搜索或筛选。全量匹配、排序后每页最多显示 36 张卡片。翻页将焦点移回目录标题，退出调用记录后保留筛选和页码。换身份、切换分类、改搜索或排序后从第一页开始。
2. 在「调用记录 → 调用详情」核对数量。普通 MCP 资料补充展示输入项、有效事实和序列点。专家补查按实际保留的事实统计。本地金融工具提供事实数，行情补充提供事实和序列点数量，工作流行情工具按实际参数与收盘序列计数。失败事件、历史缺失项不填零。已采集的零值会显示。计数不说明事实最终是否被报告采用。
3. 在 MCP 工具卡片的「查看详情 → 检查工具引用」查看当前身份的直接绑定、Agent 候选、已保存草稿及启用触发器固定的旧版。当前保存版可定位节点，历史触发版本只供查阅。近期调用只查当前模式下该工具最近五次已结束尝试。查看引用不会连接远程工具、改写图或授予权限。
4. 停用或删除服务仍应检查整个服务。邮件设置、未指定工具的动态检索、尚未写入图的参数编辑不属于单工具明确引用。Agent 候选只说明配置允许，是否真的调用以事件为准。

## 实施与验收

| 编号 | 所属模块 | 问题描述 | 复现步骤 | 影响范围 | 根因 | 修复方案 | 验收标准 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
|26.1|历史查询|统计与空搜索的代价高|生成 3000 个任务后查调用量及不存在的标识|大历史|同一任务被反复解析，过滤靠后|按任务筛选归属与模式，统计限定终态索引，提前排除不匹配标识|与旧版逐条比对，包含失败和重试|已验证|
|26.2|目录|千工具筛选会生成 24000 个子元素|搜索合成工具并翻页|大目录及小屏|完整重建卡片与选项|本地分页、复用选项、合并加载完成时的重绘|末页 28 张，能搜到第 1000 个，翻页不重新读取|已验证|
|26.3|移动端|定位分页条时顶栏遮住按钮|在 375 宽视口切到第 2 页|窄屏|滚动位置未扣除顶栏|标题预留滚动距离，分页条吸顶|逐个检查按钮中心命中目标和横向溢出|已验证|
|26.4|事件|普通工具缺少结构化数量|运行本地金融工具、专家补查及普通 MCP|历史详情|部分数量仅存在于说明文本|完成事件保存可核实的数量，读取时仅接受有界非负整数|零值、旧记录、布尔值、越界及原始载荷隔离|已验证|
|26.5|插件|无法单独核对同服务某个工具的影响|同一服务分别绑定两份草稿|升级与撤权前检查|原有引用范围为整个服务|精确筛选绑定，区分直接与 Agent 候选|同服务不串用、跨身份隔离、排除停用项、保留触发版本|已验证|
|26.6|自动化测试|备用 stdio 工具转人工偶发未等到输入|联合运行重试与人工补充|回归稳定性|原测试固定轮询 100 次且重复读取首页，未记录超时时状态|改用事件游标和单调时钟，测试最多等 15 秒并报告状态|原调用顺序、次数和人工恢复断言不变|已复测，首次超时的具体系统原因未确定|

## 接口与实现范围

- `GET /api/memory/tools/history?binding=demo%3Aprice` 在分页前执行精确匹配，区分大小写。`q` 保留子串检索。新字段 `argument_count`、`fact_count`、`point_count` 均可缺省，不返回原始参数或结果。使用现有事件表，不迁移或回填旧库。
- `GET /api/workflows/impact/mcp/{sid}?tool={name}` 采用原专业模式与身份校验。有效名称长度为 1 到 128 个字母、数字、下划线、点或连字符。单工具响应节点的 `reference` 为 `direct` 或 `agent`。省略查询条件仍返回服务级结果。未知、重复和无效查询条件返回 400。
- 修改控制层的 `execution.py`、`orchestrator.py`、`expert_tools.py`、`finance_tools.py`、`market_context.py`、`workflow_stock.py`、`tool_history.py`、`plugin_impact.py`、`server.py`。前端涉及 `index.html`、`tools.css`、`modules/tools-center.js`、`modules/tool-directory.js`、`tool-activity.js`、`plugin-details.js`、`workflow-links.js`。其余实现文件为两个脚本、两个浏览器场景和四个 Python 测试模块。`git diff --name-status bb6974a HEAD` 可获取完整清单。

## 性能实测

一次性 SQLite 工作区，3000 个任务各带 16 KiB 合成正文及 20 个事件，混合两种身份与模式。同库交替运行 `bb6974a` 与本轮查询，两轮预热后各 12 次，每次核对完整结果相等。下表为中位数，单位毫秒。样本有限，不外推线上高分位延迟。

| 查询 | 修改前 | 修改后 | 观察 |
|---|---:|---:|---|
|首屏 10 条|1.75|1.75|持平|
|游标翻页|1.67|1.77|增加 0.10，样本范围重叠|
|指定任务|1.85|1.81|差异很小|
|调用统计|157.81|94.48|下降约 40%|
|无匹配搜索|76.78|36.99|下降约 52%|

`scripts/benchmark_tool_history.py` 可对当前版本运行 100 与 3000 个任务的独立测试。交替测量明细在本地 `.tmp/results/paired26.json`。单独两次测量在 `history26-before.json` 和 `history26-after.json`，因机器负载不同未用于上表。

浏览器仅替换隔离目录响应，加入 1000 个合成工具。初始卡片从 1019 张降到 36 张。筛选后子元素从 24000 个降到 864 个。单次初始等待从 1997 毫秒变为 77 毫秒，同步筛选从 143 毫秒变为 4 毫秒。前者含等待轮询，后者不含后续绘制。普通场景资源数仍为 46，API 请求仍为 16，脚本增加 2150 字节，样式增加 259 字节。目录仍需下载全量数据。

## 本地证据

相对路径以独立克隆为根，临时材料未纳入 Git。网页验收使用 gstack `/browse`。

- `.tmp/workflow-browser/run-z2a15fj5` 与 `run-gab1nwjr` 的 `large-directory`、`metrics` 提供前后观测。分页截图覆盖 375×812、390×844、1366×768、1920×1080。
- `.tmp/workflow-browser/run-tcmkid6w/tool-directory` 包含 `binding-impact.png`、`binding-impact-mobile.png`、`history-1366.png`、`history-390.png` 和 `history-dark.png`。`observations.json` 将五轮输入、任务、回执与模拟服务的实际调用对照。同目录上级 `plugin-details` 覆盖服务变更、版本冲突和替换流程。
- `run-35p8vz1n` 覆盖本地金融工具、行情补充、金融 MCP 和专家准备，`run-ss4i50nq` 覆盖加载、普通模式、本地插件、OpenAPI 模拟和数据源模板。分批次验证，未将重跑累计为新增场景。
- `.tmp/scenarios-_kqx_nyw` 下 8 份独立业务回执共记录 115 次请求、17 个完成任务。含行情、资料引用、预测复核、模拟交付、重试转人工、契约与授权、工作区和身份隔离。数据、模型和邮件均使用受控环境。

## 复跑与范围

本地索引 `.tmp/验收证据-26.md` 链接 13 个已通过的浏览器场景、68 个 PNG 文件、8 份业务回执及测试日志。这些场景来自不同批次。测试遇到过一次草稿标记断言失败。原因是有效图仅传 `draft=true` 且无未提交编辑时，保存逻辑可把它作为正式保存版。夹具现带有待复核编辑，并明确断言草稿标记。

另以 1000 个任务、101000 条事件验收历史索引重建和数据库完整性。12 次重启覆盖跳过 4 次、取消 4 次、超时 3 次、模拟投递 1 次。12 条报告记录均可经游标查回，仅 1 条模拟发件箱记录。见 `.tmp/results/restarts26.log`。

Python 3.11.15、3.13.6 分别通过 106 项专项测试，核对两组用例标识一致，均无跳过。涉及 15 个模块，未重跑上一轮全仓测试。首次 3.11 联合测试中备用转人工超时，单独复测通过，改进等待逻辑后两版联合复测均通过。见 `.tmp/results/tools26-release311.log` 和 `.tmp/results/tools26-release313.log`。

静态核验覆盖 Ruff、Python 编译、223 个 JS/CJS/MJS 语法检查、14 个 Node 测试脚本、控制台构建与体积预算、Schema、运行图、命名与仓库卫生。0.6.0 wheel 经本地缓存离线构建，在独立环境安装并通过控制台资源、命令入口和模拟邮件检查。详见 `static26.log`、`wheel26.log`。

在独立克隆中使用已同步的锁文件环境，`$B` 指向本机 gstack /browse 可执行程序。以下为复跑命令。

```powershell
.venv/Scripts/python -c "import sys,unittest;sys.path.insert(0,'tests');unittest.main(module=None,verbosity=2)" test_tool_history test_finance_tools test_workflow_browser_runner test_expert_installation_tools test_workflow_tool_contract test_workflow_agent_node test_mode_isolation test_market_context test_workflow_stock test_analysis_tool_activity test_analysis_experts test_workflow_tool_recovery test_prediction_tool_chain test_plugin_impact test_workflow_extended_nodes.ExtendedWorkflowTests.test_pause_validate_resume_cancel_and_timeout test_workflow_extended_nodes.ExtendedWorkflowTests.test_human_actions_timeout_and_named_output_references test_workflow_extended_nodes.ExtendedWorkflowTests.test_restart_resumes_same_revision_and_keeps_model_usage_and_replies test_workflow_extended_nodes.ExtendedWorkflowTests.test_recovers_durable_acceptance_before_handoff_and_can_pause_again test_workflow_extended_nodes.ExtendedWorkflowTests.test_wait_deadline_survives_downtime_and_restarted_waits_can_be_canceled
.venv/Scripts/python scripts/benchmark_tool_history.py
.venv/Scripts/python scripts/check_tool_history.py --tasks 1000 --cycles 12
.venv/Scripts/python scripts/check_business_scenarios.py
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B --case tool-directory --case plugin-details --case large-directory --case metrics
.venv/Scripts/python scripts/check_installed_wheel.py --offline
```

## 下一阶段

1. 将预测输入的服务端校验问题关联到具体表单控件。覆盖周期、日历、基准与时间边界，验证修正后可以重新提交且不丢失其他输入。
2. 对比编辑器未提交的参数与保存版，区分即将新增、解除和已有的工具引用。先支持预览，确认前不写回工作流。
3. 对多身份并发、冷启动和低命中率历史检索采集高分位耗时，检查新增索引的写入成本。

本次没有改动正式工作区、8767 服务和真实配置。未连接外部付费模型、未正式发信，未推送、合并或部署。真实外部服务的延迟与返回结构仍待相应环境验证。
