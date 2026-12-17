# 48、51 · 最近研究与历史报告

2026-12-17 · `codex/workbench-phase37` · 基线 52a8e72 · [交接](development-handoff.md) · [接口](control-api.md)

## 使用方法

- 普通模式打开「分析资料」→「最近研究」。每个标的显示最近一份完成的报告、上游模型版本、合成标记、分析状态及报告总数。同一标的有多份报告时，点击「全部报告」。返回列表时保留已加载内容和滚动位置。加载下一页失败可重试。
- 在「自选股」中点击某一行的「历史报告」，只查看该证券的记录。没有记录时给出提示。关闭历史窗口可回到原清单。
- 点击「查看报告」预览或下载。预览保留当前草稿、分析会话和工具选择。原会话已删除、该轮已有后续消息或任务没有会话时，仍可回看报告。
- 「继续分析」会核对原会话当前任务及最后一轮。若已有更新，先刷新列表。打开原会话时恢复其草稿与原报告，焦点回到输入框。请核对预测有效期和授权后再发送。不会自动提交任务或开启投递。

## 问题与实现

通用任务记录允许读取工作区内部分未绑定身份的任务。按会话取最后一条还可能遗漏同一会话之前研究过的证券。先翻页再分组则可能在多页重复显示同一证券。个人研究查询从归属表开始，只选本人普通模式已完成主任务的分析结果，按报告内的预测标的归并。沪、深、北代码接受大小写和市场前后缀，其他名称精确匹配。按更新时间与行号稳定排序后翻页。界面默认每页 6 项。

任务完成与分析结果状态分别显示。模拟浏览器场景中报告为降级状态，列表同步提示。单独预览报告时沿用受限的报告框架，切换身份或模式会关闭窗口，迟到的查询响应不会重新显示旧内容。

|提交|主要文件和改动|
|---|---|
|d6cf70c|docs/development-roadmap.md 记录个人范围、归并顺序与验收条件|
|9e8a26c|control/recent_research.py、server.py、personal_watchlist.py 增加只读查询，共用代码规范化。tests/test_recent_research.py 和 scripts/check_business_scenarios.py 验证归属、分页和删除回退|
|f6ae011|增加分析状态及模型版本。web/index.html、web/modules 下的 recent-research.js、analysis-input.js、workspace.js、memory.js、workflow-chat.js 接入列表、报告与会话。更新 scripts/build_console.py、构建产物 web/memory.js、scripts/run_workflow_browser.py 和 tests/browser_recent_research.js|
|28d6ad4|通过 personal-watchlist.js 和 recent-research.js 连接个人清单与历史报告，更新指南、构建产物以及 browser_personal_watchlist.js、browser_recent_research.js|

新增 `GET /api/tasks/research`，需要有效个人密钥和明确的普通模式。可用 `subject` 读取单标的历史，`before` 继续分页，`limit` 为 1 至 50。沿用原报告与会话查询，不改数据库结构。列表不返回投递地址、会话消息和报告正文。

## 业务回执

隔离目录 `.tmp/scenarios-o2qwag6x/24-research.json` 记录两次合成分析，每次 18 个事件。回看期间禁止重新提交任务。

|场景|结果|
|---|---|
|第一份报告 fd9bd069f0104b9cb3242beb6f1af558|归入 600519.SH，当前轮可以继续|
|同一会话再次研究 d8881291f1b343aa8e48728ab31aae3c|列表只出现一个标的，共两份报告，早期记录仅回看|
|删除原会话|报告仍归本人，第一份报告读取返回 200，不再提供继续入口|
|删除第二份任务|列表回退到第一份，总数变为 1|
|切换身份|其他身份列表为空，按原 ID 直接读取报告返回 403|

浏览器另创建 9 份合成任务，实际提交次数为 9。只读预览读取 `4ad6697b72814a3f9c7890134550b758`，第九份任务用于模拟另一窗口更新。旧入口被拒绝后刷新，从自选股进入最新会话。验证了翻页时模拟 503 后重试、原草稿不变、不会自动发信、切换身份后忽略迟到响应。

## 本机验收

- Python 3.11.15 和 3.13.6 分别通过 135 项定向测试，耗时 121.115 和 136.747 秒。增加状态字段后另复测各 14 项，均通过，计入前述范围。未重跑全项目。
- 24 组隔离业务演练通过，共 80 条任务记录，含子任务、预期失败和取消。gstack /browse 首批 7 个场景、增加自选股入口后 3 个场景，去重为 8 个。保留每个场景最后一次通过的 40 张截图。
- 最近研究、历史列表、报告预览均检查 1600×1000、1366×768、390×844、375×812 的宽度与主要操作可达性。移动端使用模拟视口。桌面与窄屏图在 `.tmp/workflow-browser/run-l7n7hyi7/recent-research/recent-list-1366x768.png` 和同目录 `recent-history-375x812.png`。完整索引在 `.tmp/验收证据-最近研究.md`，本地证据不提交。
- Ruff、编译、239 个脚本语法检查、18 组 CJS、构建与资源预算、结构目录、运行图、命名、仓库卫生和 0.6.0 离线 wheel 安装通过。

## 查询成本

对比 52a8e72，LF 换行下未压缩的 memory.js 增加 7721 字节，index.html 增加 1065 字节。Windows x64、Python 3.11.15、SQLite 3.53.1。在临时工作区重复使用合成报告，按 100 个代码循环生成独立任务，不绑定会话。每个规模各预热 2 次、测量 20 次，P95 为升序第 19 个样本。同期有回归测试。以下为首次建立的存储层基线，每页 6 项，不含会话解密、网络或页面渲染。

|任务数|归并首页中位数，毫秒|首页 P95|单标的历史中位数，毫秒|历史 P95|
|---|---|---|---|---|
|10|1.23|1.34|1.19|1.34|
|100|3.13|4.35|2.55|3.80|
|1,000|19.03|21.24|13.58|16.07|
|5,000|97.13|107.28|56.38|63.13|

## 复测

按[交接说明](development-handoff.md)设置解释器、临时目录、PYTHONPATH 和 gstack /browse 路径。性能脚本与样本见本机证据索引。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case recent-research --case personal-watchlist --case usage-guide --case usage-guide-narrow --case mode-isolation --case record-recovery --case standard-tools --case market-context
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
```

## 边界与后续

暂不收录无有效标的、未绑定个人身份及专业流程的结果。分页期间若数据变化，刷新可重新校准列表。大规模归并仍需扫描本人候选任务并解析结果。未验证真机、生产数据、外部模型与长时并发。未修改原服务或远端。

下一步建设普通模式独立报告中心，优先提供标的、日期和报告状态筛选，保留返回位置，并在更大归档下测量查询延迟。
