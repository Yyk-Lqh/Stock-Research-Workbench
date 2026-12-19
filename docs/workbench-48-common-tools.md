# 第 48、49、51 阶段续作 · 普通模式常用工具

2026-12-19 · 本地分支 `codex/quick-stock-lookup` · 基线 `099d82a` · 功能提交 `659eb4b` · [开发交接](development-handoff.md)

## 已实现并验证

普通模式进入「研究首页 → 常用工具」。默认按最近一次调用事件的写入顺序展示。切到「使用次数」按次数降序，同次数保留最近使用顺序。「已安装」也列出尚未调用的工具。可按名称、来源或标识搜索，支持全半角和大小写归一。每次列出八项，点击「加载更多」后焦点移到新加载的第一项。

展开工具可看来源、使用条件和最近三次调用的上海时间、状态及已有的耗时和错误码。离开首页或切换身份会关闭并清空面板。更换工具后，上一项迟到的结果不会覆盖当前详情。

- 点击「在工作台查看」会重新读取个人安装目录，按工具标识精确定位，编辑搜索词后恢复普通搜索。保留会话、原输入和其他已选工具。此操作不勾选工具、不授权、不提交。
- 未安装的工具仍可回看已有记录。「管理工具」进入工具中心。「返回分析工作台」直接回到草稿。
- 目录失败时，历史工具标记为待核对。统计失败时仍可看已安装列表。目录、统计和单项历史支持分别重试。

## 问题、原因与改动

|提交|问题与改动|
|---|---|
|`f158a8d`|个人调用统计原先分散在工具目录和历史页，首页缺少按使用情况查找工具的入口。`docs/development-roadmap.md` 记录验收顺序和权限边界|
|`650e9ec`|`tests/test_tool_history.py` 验证相似标识、执行中事件、时间偏差、卸载后回看与模式和身份隔离。`scripts/check_business_scenarios.py` 增加第 30 组回执|
|`659eb4b`|`web/index.html`、`web/modules/common-tools.js`、`research-home.js` 接入按需读取、筛选、展开和清理。`composer-controls.js` 复用现有不可用原因，避免仅依赖名称定位到同名工具|
|`659eb4b`|首轮截图发现弹窗继承全站页脚的 68 像素上外边距，较矮窗口需滚动才能看到底部按钮。`web/common-tools.css` 在弹窗内重置间距。`server.py` 注册样式，`scripts/build_console.py` 添加模块及样式预算，重建 `web/memory.js`|
|`659eb4b`|`tests/browser_common_tools.js` 和 `scripts/run_workflow_browser.py` 增加只读检查、失败恢复、同名工具、长列表、键盘焦点、契约待复核、草稿及迟到响应验收|

## 接口与统计口径

没有新增业务 API 或数据库迁移。首页初次打开没有新增数据请求。打开面板时并行读取 `GET /api/memory/tools` 和 `GET /api/memory/tools/history?view=usage`。展开时再请求 `GET /api/memory/tools/history?binding=stock%3Aprice_performance&limit=3`，按完整标识匹配后取最近三条。

统计按当前身份及普通模式隔离，记录已结束的调用尝试，含失败与重试，执行中事件不计数。接口最多返回最近使用的 2000 个不同标识，超过上限时提示截断。次数排序限于返回集合。目录中已不存在的金融工具和符合已知标识格式的 MCP 工具可从历史还原为只读条目。其他非目录动作不会自动成为可选工具。

## 业务回执

30 组本地合成演练通过，记录 277 次请求、1545 条事件和 90 条任务，其中 71 条完成、17 条预期取消、2 条预期失败。第 30 组 `.tmp/scenarios-psbep_co/30-common-tools.json` 记录三次任务提交 202 和五次历史读取 200。

|测试任务|工具与结果|
|---|---|
|`d805929b189e4f2da5bbb20afcd146ba`、`996bb47883854cf18867fd92a367781e`|收益与回撤调用两次，卸载后仍能按从新到旧的顺序回看这两条|
|`d7a54c02934e4888b3a798c7edc87d85`|均线与价格区间调用一次，排在最近使用首位|

切换专业模式或更换身份后，原统计不可见。另一次浏览器演练先创建三条测试任务，随后监测常用工具查看与定位期间的写请求，结果为零。任务编号和读取明细在 `.tmp/workflow-browser/run-dbfxn97g/common-tools/result.json`。

## 自动检查和截图

- Python 3.11.15 和 3.13.6 各通过 218 项定向测试，分别用时 222.695 秒、244.837 秒。未重跑全部项目测试。
- gstack `/browse` 通过 14 个场景，保留 156 张截图。常用工具在深浅主题各测 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812。另测 320 和 390 宽度输入栏。移动端均为浏览器模拟。
- 本机 `.tmp/验收证据-常用工具.md` 汇总日志、回执和截图。桌面 `.tmp/workflow-browser/run-dbfxn97g/common-tools/common-light-1280x720.png`，同目录移动视口 `common-dark-375x812.png`。其他 13 个场景保存在 `.tmp/workflow-browser/run-0qz3vx2o`。
- Ruff、编译、251 个 JS 文件语法、18 组 CJS、资源预算、结构目录、运行图、命名、仓库卫生、Git 差异、0.6.0 离线安装通过。

## 第 50 阶段性能抽测

相对 `099d82a`，按未压缩 UTF-8 和 LF 统计，`memory.js` 增加 9750 字节，`index.html` 增加 1740 字节，新样式 3348 字节。保留原有预算限制。

本机临时数据库按每任务 20 条事件生成，含不同身份、模式及步骤。调用 `tool_history.page`，每种查询预热两次再测 20 次。明细按 `demo:tool7` 精确取三条。后端查询实现未变。

|事件数|统计中位数 / P95（毫秒）|明细中位数 / P95（毫秒）|
|---|---|---|
|5000|7.63 / 9.00|2.05 / 3.67|
|60000|111.74 / 133.72|1.99 / 2.47|

同期运行其他测试。此测量不含网络传输和渲染，不能据此推断线上响应时间。

## 复测与下一步

按[交接](development-handoff.md)设置解释器、路径及 gstack `/browse`。最后一条性能脚本保存在本机临时目录。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_report_comparison test_stock_lookup test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_market_context test_market_sources test_market_feed test_expert_installation_tools test_analysis_tool_activity test_finance_tools test_plugin_lifecycle test_price_tool_example test_tool_history -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case market-settings --case market-context --case research-home --case expert-preparation --case finance-tools --case tool-loading --case tool-runtime --case mode-isolation --case stock-lookup --case standard-composer-320 --case standard-composer-390 --case usage-guide-narrow --case tool-directory --case common-tools
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
& $p .tmp/bench_common.py
```

尚未实施统一的分析前检查。下一轮复用现有预测有效期、模型配置、工具授权和参数预检，区分阻止发送的问题与可选资料缺口，并提供返回相应输入的入口。暂未验证真机或长时负载。外部服务、生产数据、发送邮件、远端写入和部署均未执行。
