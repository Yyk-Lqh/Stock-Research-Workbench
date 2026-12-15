# 第 36 阶段 · 历史节点调用时间线与 Windows 备份恢复

2026-12-15 · `codex/workbench-1214` · 基线 `06cbc63` · [第 35 阶段](workbench-35.md)

## 如何查看

1. 专业模式打开「工具中心 → 调用记录」，展开调用详情，选择「定位历史节点」。也可从插件详情的近期调用进入。
2. 「节点调用时间线」按发生顺序列出同一任务、同一节点的终态调用。多条时自动展开，单条时默认折叠。带「原记录」的按钮对应最初点开的调用，蓝色按钮指示当前选择。
3. 点另一次尝试，查看它的编号、时间、耗时、错误码和上次调用编号。切换只读本次响应，不重跑节点。节点和任务状态仍表示整次运行的结果。遇到异常出口，可在下方检查哪些下游节点已完成或被跳过。

例如，第一次失败后，回执安排间隔 200 毫秒再试。第二次成功时显示「重试调用成功 · 正常出口」。第二次再次失败时，可能显示「异常出口」，下游的备用查询仍可完成。间隔来自配置，无法据此断言实际等待时长。没有回执时不会补写分流决定。

## 问题与验收

| 编号 | 所属模块 | 问题描述 | 复现步骤 | 影响范围 | 根因 | 修复方案 | 验收标准 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
|36.1|调用历史|失败调用与节点最终成功之间缺少过程|首次失败后重试，打开首次调用|工具和插件历史|原接口只返回选中调用|在授权快照内读取同一节点的终态事件及相邻回执|能分别复核恢复、备用查询、空结果分流，切换不再发请求|本地通过|
|36.2|Agent 与 HTTP|同工具多次调用容易被误认为重试|同轮调用两次或让尝试编号跳号|调用顺序和归因|工具名称、全局事件编号不代表尝试编号|单列 Agent 轮次和顺序，仅按同源同绑定连续编号关联工具和 HTTP 重试|同名节点和其他任务隔离，缺前序时提示，隐藏 HTTP 目标及输入输出|本地通过|
|36.3|长历史|固定取最近记录会漏掉早期选中项|构造 65 条记录，分别选头、中、尾|历史浏览|按最新记录截取无法保证包含选中项|选中项两侧各保留最多 20 条，标记截断|中间取 41 条，边界无误报|本地通过|
|36.4|窄屏|原调用标记独占一行|375 像素宽打开两次尝试|手机模拟视口|行内提示过长|简化为「重试间隔」和「原记录」|桌面与两种窄屏无横向溢出，两个按钮中心均可命中|本地通过|
|36.5|备份恢复|Windows 恢复命令偶发返回 2|循环创建、验证及恢复合成归档|本机恢复|目标不存在时目录重命名偶发 WinError 5，具体占用来源未查明|仅对指定 Windows 错误限次重试，每次仍使用拒绝覆盖的重命名|持续拒绝时退出，竞争目标保留，30 次连续恢复通过|本地通过|

## 文件和接口

- `2df917d` 新增 `control/workflow_call_timeline.py`，修改 `control/tool_history.py` 与 `control/workflow_revision_runs.py`。专业模式 `GET /api/workflows/definitions/{id}/revisions/{revision}/runs/{task}?call={event_id}` 新增 `timeline`。没有 `call` 的查询保持原响应。沿用身份、模式、保存版本、任务及节点检查，未修改数据库结构。[接口字段说明](control-api.md)
- 后端测试涉及 `test_workflow_call_timeline.py`、`test_workflow_tool_recovery.py`、`test_workflow_agent_node.py` 和 `test_workflow_tool_contract.py`。接口初测复现 `KeyError: 'timeline'`，实现后 5 项调用专项、4 项边界测试及 1 项同名节点测试通过。
- `ebf072c` 修改 `web/modules/workflow-call-location.js` 和生成包 `web/memory.js`。浏览器验收涉及 `tests/browser_console_fixture.py`、`browser_tool_recovery.js`、`browser_contract_history.js` 及 `scripts/run_workflow_browser.py`。
- `cbdc59a` 修改 `operations/backup.py` 和 `tests/test_workspace_backup.py`。[Windows 恢复说明](workspace-backup.md)列出重试条件。非 Windows 路径保持不变。未使用覆盖式替换。
- 文档同步到 `docs/README.md`、`control-api.md`、`workspace-backup.md`、`development-roadmap.md`、`development-handoff.md` 和本报告。

## 验收回执

- Python 3.11.15 首轮 174 项有 1 项 CLI 恢复失败，3.13.6 同批 174 项通过。额外记录 Windows 重命名错误，修复前 30 次有 3 次失败，修复后 30 次通过。新增临时拒绝、持续拒绝与目标竞争、其他错误 3 项测试，连同已有竞争保护和命令行恢复共 5 项通过。
- 修复后首次双版本运行期间执行环境连接中断，两份日志记录耗时约 30500 秒。3.11 的两项工具契约测试和 3.13 的一项取消重试测试出现 `httpx.ReadTimeout`。原始记录保留，未修改测试超时。原设置下完整复测，Python 3.11.15 的 177 项全部通过（157.295 秒），3.13.6 的 177 项全部通过（176.522 秒）。两套环境执行同一清单，均含 44 项备份测试。
- Ruff、Python 编译、控制台构建与资源预算、结构目录、运行图、仓库卫生、命名、233 个 JS 文件语法检查、17 组 CJS 测试及 0.6.0 wheel 离线安装通过。
- gstack `/browse` 批次 `run-bx7dzdna` 完成版本、工具恢复、契约历史、插件详情、普通模式工具目录和资源观测共 6 个场景，生成 83 张 PNG。检查 1366×768、390×844 和 375×812 的按钮命中、横向溢出和状态切换。手机用模拟视口，尚未真机验证。
- 本地合成任务 `03947516ba3c4ce191362742c48a1bbd` 的 #48 和 #51 均失败，随后进入异常出口。`670fcbc44ffa46f2a94d07812ca2b7d1` 的 #72 失败后 #75 成功，切换时旧错误码清除。每个弹窗只请求一次调用详情。另验空结果不触发备用工具。
- `.tmp/scenarios-hmfxvh1q` 的 8 组本机业务演练全部通过，共 116 次请求、17 个完成任务、397 条事件。截图、日志、任务回执和复现脚本见本机 `.tmp/验收证据-36.md`。
- 本轮使用独立克隆与隔离服务，未修改 8767、正式配置或主工作区。未接入真实外部服务、付费模型或正式邮件。未推送、部署或发布。

## 性能与范围

| 观测项 | 第 35 阶段 | 第 36 阶段 |
|---|---:|---:|
|资源数 / API 请求数|48 / 16|48 / 16|
|脚本字节|3179336|3181430（增加 2094）|
|样式字节|366289|366289|
|页面加载 / 工具目录（毫秒）|190 / 42|200 / 43|
|历史 / 画布（毫秒）|18 / 26|25 / 32|

浏览器数据是单次样本，未单独计量详情端到端延迟。另用 SQLite 内存库固定目标任务为 60 条合成事件，返回中间 41 条。每组预热 10 次并采样 200 次。全库 60 条时查询中位数 0.737 毫秒，P95 为 0.918 毫秒。全库 60000 条时分别为 0.714 和 0.841 毫秒。该测试只测时间线读取，不含身份校验、节点汇总、磁盘和网络开销。不能据此推断长期性能或超长单任务的耗时。

## 复现与下一步

在独立克隆中运行，`$B` 指向本机 gstack 的 `browse.exe`。两套 Python 使用相同的定向测试清单。

```powershell
$env:TMP=$env:TEMP="$PWD\.tmp"
.venv/Scripts/python -c "import sys,unittest;sys.path.insert(0,'tests');unittest.main(module=None,verbosity=2)" test_workflow_call_timeline test_workflow_tool_recovery test_workflow_agent_node test_tool_history test_workflow_revision_runs test_workflow_revision_impact test_workflow_contracts test_workflow_chat test_workflow_tool_contract test_workflow_dependencies test_workflow_browser_runner test_plugin_impact test_workflow_nodes.VariableWorkflowTests.test_invalid_graphs_save_as_drafts_and_block_both_entry_points test_workflow_nodes.VariableWorkflowTests.test_uncommitted_node_editor_fields_survive_as_a_draft test_mode_isolation test_workspace_backup test_control.ConsoleAPITests.test_parallel_console_assets_arrive_intact_on_cold_load
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B --case revisions --case tool-recovery --case contract-history --case plugin-details --case tool-directory --case metrics
.venv/Scripts/python scripts/check_business_scenarios.py
.venv/Scripts/python scripts/build_console.py --check --check-budget
.venv/Scripts/python scripts/check_installed_wheel.py --offline
```

当前时间线只列出一个节点的调用，跨节点直接跳转尚未实施。第 37 阶段计划按以下顺序实施。

1. 根据保存版本的出口、终态回执和下游任务事件，区分「实际调用」「已跳过」「没有调用证据」。多个入口汇合且无法证明触发来源时，只展示可核实的执行结果。
2. 在同一弹窗里打开备用节点的时间线，返回时保留原选中尝试、已展开的调用详情和筛选条件。沿用每次读取的身份和任务校验。
3. 复用本阶段两条恢复路径。连续失败时检查备用调用可定位且只执行一次，恢复成功时检查备用节点标为跳过。另测空结果、同名节点、删除流程、跨任务事件和窄屏返回。
