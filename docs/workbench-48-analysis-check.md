# 第 48、49、51 阶段续作 · 普通模式分析前检查

2026-12-19 · 本地分支 `codex/quick-stock-lookup` · 基线 `f52d015` · 功能提交 `42cba9d` · [开发交接](development-handoff.md)

## 使用与结果

普通模式下，从对话栏「＋ → 分析前检查」或「分析资料 → 分析前检查」打开。面板一次列出草稿中的多项问题。点击「去修正」会打开对应资料并定位原字段。无法直接编辑的输入回到原始 JSON。「选模型」和「查工具」打开已有菜单，用户自行调整。关闭检查后保留原会话、输入和工具选择。

|显示|含义和操作|
|---|---|
|需修正|预测过期、周期或置信度错误、事实缺项、归档定义不完整、缺少模型或原授权失效等。按提示修改后再检查|
|待核对|目录或参数预检暂不可用、外部主 Agent 尚未测试、收件授权仍需确认等。可重新检查，保留草稿|
|可选|可以补充客观事实或选择工具。未选择工具时不读取工具目录|
|已核对|本次检查未发现该项错误。模型只看已有配置，未测试连通性|

检查不会保存授权、切换模型、发送邮件或创建分析任务。检查完成后仍需自行发送。任务接收时服务端独立校验，费用、并发容量、资料的完整契约和实际执行结果以服务端为准。

## 发现与修复

周期为零时资料栏仍可能显示已准备。原资料栏、桌面摘要和发送流程分别判断字段，只有发送时检查了部分边界。另有一类预测虽仍在有效期内，生成时间却已超过服务端允许的 24 小时。行情工具即使名称不变，重装后的安装版本也可能与草稿授权不符。

|提交|修改文件及职责|
|---|---|
|`1adbedf`|`docs/development-roadmap.md` 先列出只读约束、校验范围和回归条件|
|`8610613`|`tests/test_expert_installation_tools.py` 验证拒绝额外草稿字段且任务表为空。`scripts/check_business_scenarios.py` 记录第 31 组预检响应|
|`42cba9d`|`web/modules/analysis-input.js`、`desktop-workbench.js` 与 `web/app.js` 共用资料校验和定位。检查 1 至 365 的整数周期、生成时间、有效期、事实标的、观测顺序和收件格式。沿用原会话预测时保持原输入，事实逐项核对并先定位首条有问题的记录|
|`42cba9d`|`analysis-check.js`、`composer-controls.js`、`role-tools.js`、`forecasts.js` 和 `knowledge.js` 分离只读检查与提交动作，复用模型可用性、归档、知识库、角色分工及工具校验。`workspace.js` 在离开或切换身份时清空面板，忽略迟到响应|
|`42cba9d`|`web/index.html`、`analysis-check.css`、`server.py` 和 `scripts/build_console.py` 新增入口、指引及样式，重建 `web/memory.js`。`scripts/run_workflow_browser.py`、`tests/browser_analysis_check.js`、`browser_tool_input_preview.js` 覆盖界面与服务端联验|

## 接口与业务回执

没有新增业务 API 或数据库结构。选择工具后才读取 `GET /api/memory/tools` 核对安装状态与行情版本。所选可用 MCP 工具需核对参数时，`POST /api/memory/tools/preview` 只传 `subject`、`generated_at`，仅显示选中工具的结果。该预检读取已复核契约，不连接 MCP 服务。模型检查使用当前工作台已有配置。过期判断依赖浏览器时间，系统时钟偏差可能影响本地提示。

31 组隔离演练通过，记录 282 次请求、1545 条事件和 90 条任务，含 71 条完成、17 条预期取消及 2 条预期失败。第 31 组 `.tmp/scenarios-tb07ikbi/31-analysis-check.json` 共 8 次预检，其中 5 次返回 200，含未复核、参数匹配、标的受限、缺失截止时间和另一身份的空结果。附带额外字段返回 400，缺少身份或使用专业模式各返回 403。创建任务零次。

浏览器联验在标的不匹配时同时检查面板提示和提交拒绝。修正为合成标的 `600519.SH` 后手动提交，任务 `6721ba047db04a90a24ddfcdb9628a11` 完成，回环工具 `china_equity` 仅实际调用一次。模拟模型名称来自测试配置，全程未调用真实付费模型。

## 自动检查与截图

- Python 3.11.15、3.13.6 各通过 265 项定向测试，用时 320.667 秒、372.887 秒。最后调整桌面摘要后各复测其中 12 项，均通过。未重跑全项目。
- gstack `/browse` 最终通过 18 个浏览器场景，共 181 张截图。首轮测试环境默认在专业画布，未找到普通模式入口。场景改为先核对专业模式下弹窗不可打开，再显式切到普通模式。保留首次失败回执。
- 弹窗按深浅主题各覆盖 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812，检查滚动、横向溢出和可见按钮中心的可点击性。另测 320、390 宽度输入栏。移动端均为模拟视口。
- 本机 `.tmp/验收证据-分析前检查.md` 汇总日志、回执和截图。桌面图 `.tmp/workflow-browser/run-8i0gcs5b/analysis-check/check-light-1280x720.png`，移动图同目录 `check-dark-375x812.png`。
- Ruff、编译、253 个 JS 文件语法、18 组 CJS、预算、结构目录、运行图、命名、仓库卫生和 Git 差异检查通过。首次离线构建受 uv 缓存权限限制，获准读取缓存后重新构建，0.6.0 离线安装和资源校验通过。

## 第 50 阶段性能抽测

相对 `f52d015`，按 LF 和未压缩 UTF-8 计，`memory.js` 增加 10555 字节、`app.js` 增加 35 字节、`index.html` 增加 923 字节，新增样式 1466 字节。原有资源预算保持不变。

本机 Node 脚本读取 `analysis-input.js` 中的检查函数，使用模拟字段。每档预热 10 次再测 100 次，计入解析草稿和校验，不含网络或渲染。

|合成事实条数|中位耗时（毫秒）|P95（毫秒）|
|---|---|---|
|0|0.0023|0.0038|
|10|0.0133|0.0318|
|100|0.0816|0.1955|
|1000|0.7584|1.1235|

浏览器另记录从点击资料入口到检查结果写入页面并恢复检查按钮的时间。13 次抽测的中位耗时 8.7 毫秒，范围 7.5 至 34.7 毫秒。样本混合正常和异常草稿，包含部分回环目录查询，不代表线上速度。

## 复测与下一步

按[交接](development-handoff.md)准备环境。最后的测量脚本仅保存在本机。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_report_comparison test_stock_lookup test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_market_context test_market_sources test_market_feed test_expert_installation_tools test_analysis_tool_activity test_finance_tools test_plugin_lifecycle test_price_tool_example test_tool_history test_role_tools test_forecast_tasks -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case analysis-check --case tool-input-preview --case market-settings --case market-context --case research-home --case expert-preparation --case finance-tools --case tool-loading --case tool-runtime --case mode-isolation --case stock-lookup --case standard-composer-320 --case standard-composer-390 --case usage-guide-narrow --case tool-directory --case common-tools --case usage-guide --case standard-tools
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
node .tmp/bench-analysis-check.cjs
```

检查范围限于可从当前资料和已有配置判断的条件，真实设备、外部连通性、生产数据和长时负载未验证。未发送真实邮件、推送或部署。下一步把当前用户的预测归档和待观测筛选接到研究首页，支持回看原报告及已评价结果，进入时不自动填报观测值。
