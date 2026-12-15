# 第 35 阶段 · 从调用记录定位历史工作流节点

2026-12-15 · `codex/workbench-1214` · 基线 `ce5a9d7` · [第 34 阶段](workbench-34.md)

## 使用方法

1. 在专业模式打开「工具中心 → 调用记录」。可按工具、时间、任务、流程或步骤筛选。展开一条「调用详情」，点「定位历史节点」。服务或插件详情的「近期调用」也提供入口。
2. 先核对保存版本、任务号、节点名称和 ID。再查看调用编号、尝试序号、时间、耗时和结果。Agent 回执有记录时会显示轮次和节点内调用序号。
3. 检查上游和下游的状态、直接连线及显式参数解析结果。关闭窗口可以继续查看先前的筛选结果，当前画布及未提交参数保持不变。

同一节点第一次尝试失败，重试后成功时，打开失败的调用仍会显示「第 1 次尝试 · 失败」和「节点已完成」。即使多个节点有相同名称和相同工具，调用也按原任务的事件编号与节点 ID 区分。参数读取证据来自该任务的节点结果，无法仅凭这份记录认定某次尝试读取或发送了哪些参数。

## 问题与验收

| 编号 | 所属模块 | 问题描述 | 复现步骤 | 影响范围 | 根因 | 修复方案 | 验收标准 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
|35.1|调用历史|同节点多次尝试无法精确定位|两个同名节点使用同一工具，首次失败后重试|工具、Agent 及插件历史|任务与节点标识可重复|提供单次终态事件编号，按原任务精确查找|三条调用分别返回正确节点、序号和结果|通过|
|35.2|流程版本|流程改版后旧节点可能已移除|保存新版并移除第二个节点，再查旧调用|历史复核|只打开当前流程无法还原旧结构|核对身份、专业模式、流程、保存版本、任务、事件及节点|仍能查看旧节点，跨任务、跨身份和已删除流程均拒绝|通过|
|35.3|证据说明|单次失败容易与节点最终结果混淆|选择首次失败的调用，检查下游节点|重试、跳过与参数映射|事件与节点结果统计范围不同|分别显示调用、节点和任务状态，区分邻接关系与实际读取|失败尝试与最终成功并列展示，无来源记录时不推断|通过|
|35.4|工具中心|查看调用后容易丢失筛选和编辑上下文|按任务筛选、定位、关闭、重试后提前关闭|工具历史、服务详情及画布草稿|过去只能跳到任务页|新增独立只读窗口并在关闭时取消请求|保留筛选、展开状态、服务详情及本机编辑，迟到响应不重开窗口|通过|

## 代码和接口

- `07c1bd2` 更新 `tool_history.py` 与 `workflow_revision_runs.py`，复用同一套事件字段筛选和 Agent 回执匹配。`test_tool_history.py`、`test_workflow_tool_contract.py` 覆盖重复调用、同名节点、撤权、旧版及身份隔离。
- `ceb4ec4` 在 `test_workflow_revision_runs.py` 验证同一版本下其他任务的事件、运行中事件、缺失节点和错误查询参数。
- `42cf2b1` 新增 `workflow-call-location.js`，调整 `tool-history.js`、`tool-activity.js`、`plugin-details.js`、`workflow-chat.js`、`workflow-revision-runs.js`、`build_console.py` 及生成包 `memory.js`。浏览器验收涉及 `browser_contract_history.js`、`browser_plugin_details.js`、`browser_tool_directory.js`、`run_workflow_browser.py`。
- [接口说明](control-api.md)中，专业模式 `GET /api/memory/tools/history` 的可定位记录新增 `event_id` 字符串。`GET /api/workflows/definitions/{id}/revisions/{revision}/runs/{task}?call={event_id}` 在只读快照内返回 `revision`、`run`、`call`、`location`。原单任务查询不带 `call` 时响应结构不变，无数据库迁移。
- 历史读取沿用当前身份和任务归属检查。执行权限撤回后，本人仍能核对可见历史。接口不返回原始参数、工具响应或节点配置，不重新调用服务。缺少定位标识时保留「查看任务」，无法核对时不跳到最新版。
- 本轮在独立克隆本地提交，未修改原工作区、8767 服务或正式配置，未发起付费调用、正式投递、推送、部署或发布。

## 验收证据

- 初始测试复现了缺少 `event_id`。接入新查询时发现事件列顺序与历史列表不一致导致定位返回 404，统一列顺序后通过。权限与定位专项 13 项通过，另有跨任务和非终态事件测试通过。
- Python 3.11 的 145 项定向回归首轮通过。Python 3.13 首轮有 1 项错误，加密备份恢复在临时目录重命名时收到 Windows 拒绝访问（WinError 5）。独立复测恢复和防覆盖 2 项通过。在原环境连续 5 次恢复及完整 145 项重跑均通过。未确认首次错误的根因，未改动备份逻辑或降低防覆盖要求。原始失败日志和复测结果均保留。
- Ruff、编译、资源预算、结构目录、运行图、仓库卫生、命名、233 个脚本语法检查、17 组 CJS 测试和 0.6.0 wheel 离线安装通过。
- gstack `/browse` 批次 `run-g3ipnpya` 的版本记录、契约历史、插件详情、普通模式工具目录、资源观测 5 个场景通过，生成 70 张 PNG。1366×768、390×844、375×812 检查详情布局、上下游显示和关闭按钮命中。手机为模拟视口，尚未做真机触控测试。
- 本地 stdio 工具准备任务 `e518f9426d52496da69d1c6938c37116`，事件 `8` 对应保存版本 `d6bf1bdd94cb`。后续累计保存至 21 版，旧调用仍指向当时版本。另测服务停用、503 重试、请求返回前关闭、草稿保留与普通模式隐藏入口。未进行真实外部服务验证。
- `.tmp/scenarios-7roek4m2` 的 8 组业务演练全部通过，含 116 次请求、17 个完成任务、397 条事件。本机日志与截图索引见 `.tmp/验收证据-35.md`。
- 资源场景与上阶段同为 48 个资源和 16 个 API 请求。脚本 3179336 字节，增加 4891 字节。样式 366289 字节，保持不变。单次加载 190 毫秒、目录 42 毫秒、历史 18 毫秒、画布 26 毫秒。手动定位额外执行一次 GET，资源场景未单独测量此请求，不能据此推断长期性能。

## 核心复现命令

在独立克隆中运行，`$B` 指向本机 gstack 的 `browse.exe`。

```powershell
.venv/Scripts/python -m unittest discover -s tests -p test_tool_history.py -v
.venv/Scripts/python -m unittest discover -s tests -p test_workflow_tool_contract.py -v
.venv/Scripts/python -m unittest discover -s tests -p test_workflow_revision_runs.py -v
.venv/Scripts/python scripts/build_console.py --check --check-budget
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B --case revisions --case contract-history --case plugin-details --case tool-directory --case metrics
.venv/Scripts/python scripts/check_business_scenarios.py
.venv/Scripts/python scripts/check_installed_wheel.py --offline
```

## 下一阶段

在历史窗口按时间对照同一节点的多次尝试，显示失败、重试与恢复过程。区分 Agent 正常多轮调用与同一次调用的重试。明确标出缺失的尝试记录，保持查看时不发起新任务。
