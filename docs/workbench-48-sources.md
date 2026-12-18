# 第 48、49、51 阶段续作 · 数据源设置与行情授权

2026-12-18 · 本地分支 `codex/quick-stock-lookup` · 基线 `758eb4f` · [交接](development-handoff.md) · [接口](control-api.md)

## 使用方法

从普通模式的「研究首页」打开「数据源设置」。首页保持原有两次列表读取，打开面板才读取个人工具目录。可按需刷新配置。面板列出工作区行情源顺序、支持的报价和历史收盘价、刷新间隔、上次快照来源与上海时间。模型名称来自工作台已有配置，点击可进入模型服务。查看设置不发起外部连接测试。

- **行情大厅**沿用默认开启的自动刷新。开关按本机浏览器、工作区、身份及普通模式保存。暂停后终止本页快照请求和定时刷新。重新开启后在可见的普通分析工作台恢复。浏览器存储写入失败时恢复原开关并提示。此偏好不修改共享的 `market.json`。
- **本轮分析**显示当前专家、标的和授权状态。通用分析可在已有价格不足时补齐历史收盘价。支持的专家可按需查沪深日线。点击「管理金融工具」进入金融工具目录，点击「核对本轮工具」回工作台按标的授权。「移除本轮行情」仅从当前草稿移除两种行情选择，保留其他工具和输入，不会取消已经提交的任务。
- **撤权**时，在工具中心卸载当前身份的行情工具，或由工作区维护者停用分析行情。已发出的外部请求无法收回。若返回时复核未通过，系统丢弃返回值，不向本轮分析提供该结果。已生成的历史报告仍按原权限回看。

## 原因及修复

|本地提交|主要文件与验证内容|
|---|---|
|`9d2cf0c`|在 `development-roadmap.md` 列出授权、刷新、身份隔离和多尺寸验收条件|
|`e310a22`|`analysis_tools.py` 原先只检查安装行是否存在。复现中卸载又重装后，旧任务仍调用了一次行情工具，返回阶段也没有拒绝结果。为新安装记录生成独立标识，将来源顺序与本次安装绑定。重复安装不变更版本，兼容原有无标识记录|
|`e310a22`|`orchestrator.py` 接收可选的 `market_revision`。`market_context.py`、`expert_tools.py` 和 `workflow_stock.py` 在调用前和接收结果时核对权限，取数前再检查来源列表，避免将旧任务发给新来源。专家路径在记录行情观测之前复核。补充 `tests/test_market_context.py`、`test_expert_installation_tools.py`、`test_market_sources.py` 和 `scripts/check_business_scenarios.py`|
|`a51add4`|原 `market_feed.py` 读取损坏配置时可能回退到默认行情源。安装工具的普通分析改用严格读取，文件缺失沿用默认值，文件损坏、不可读、启用字段类型错误或来源列表无效时阻止授权。保留原大厅展示和专业工作流的配置读取行为|
|`31e45ae`|`web/modules/market-settings.js`、`web/market-settings.css`、`web/index.html` 和 `research-home.js` 新增面板。`market-feed.js` 和 `hall-wall.js` 响应开关、断网和恢复事件，丢弃暂停后才完成解析的快照。`tools-center.js` 与 `composer-controls.js` 按目录版本检查授权，避免仅凭勾选状态继续使用旧工具。更新 `server.py` 的样式注册、`scripts/build_console.py` 和生成的 `web/memory.js`|
|`31e45ae`|`tests/browser_market_settings.js`、`scripts/run_workflow_browser.py` 与 `tests/test_standard_console_runtime.cjs` 覆盖界面跳转、断网、存储异常、工具重装、身份切换、迟到响应及恢复|

## API 与兼容性

`GET /api/memory/tools` 以及安装、卸载后的目录响应新增 `market`。目录返回可展示的来源标签和能力，不回显无效的原始来源值。已安装的两种行情工具增加 `market_revision`。`POST /api/tasks` 普通模式可以带同名字段，必须同时显式选择已安装的行情工具。旧客户端若省略版本，服务端在接收任务时固定当时版本，无法判断用户提交前看到的旧版本。未新增数据库表、业务路由或默认分析授权。

## 运行回执

29 组隔离演练通过，共 229 次请求、1470 条事件和 87 条任务，含 68 条完成、17 条预期取消及 2 条预期失败。第 29 组 `.tmp/scenarios-im5r2x7b/29-sources.json` 的四次提交分别为来源变更后拒绝 400、重装后拒绝 400、明确重新授权后接收 202、新身份未安装时拒绝 400。仅有任务 `9c019ff20e514d7b9005ec645bbf0cb0` 获准运行，记录 25 条事件。模拟源无数据时记录 `MARKET_NO_DATA` 并使用已有资料完成。

浏览器行情场景另有七次合成任务，包括通用分析 `ad328ee4e04a43bcb8ca453b5f4949dd` 和专家补查 `ad6f4029a7de46538cc926915a37f42e`。设置面板场景提交任务零次，恢复开关进入工作台、断网后恢复各一次快照读取。来源名称和模型显示名来自测试配置，行情及模型响应均使用本地夹具。

## 自动检查与截图

- Python 3.11.15 和 3.13.6 各通过 208 项定向测试，分别耗时 190.792 和 211.985 秒。未重跑全项目。
- gstack `/browse` 12 个不同场景通过，共 110 张截图。设置面板在深浅主题下分别验证 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812。检查横向溢出、按钮中心点、焦点返回，另测 320 和 390 宽度的输入工具栏。桌面图 `.tmp/workflow-browser/run-y939f34c/market-settings/sources-light-1366x768.png`，同目录手机图 `sources-dark-375x812.png`。
- Ruff、编译、249 个 JS 文件语法、18 组 CJS、资源预算、结构目录、运行图、命名、仓库卫生、Git 差异和 0.6.0 离线安装通过。本机 `.tmp/验收证据-数据源设置.md` 汇总截图、回执、日志和初次失败记录，临时材料不提交。

## 第 50 阶段性能抽测

按 LF 和未压缩 UTF-8 计，`memory.js` 增加 8214 字节，`index.html` 增加 2239 字节，单独加载的 `tools-center.js` 增加 83 字节，新增 CSS 2640 字节。原资源预算未放宽。

使用同一临时库、两种已安装行情工具和默认来源，比较 `758eb4f` 的目录函数和当前实现。两版交替执行，各预热 2 次再计时 50 次，P95 取第 48 个样本。MCP 配置未执行发现或外部连接。紧凑 JSON 响应从 4333 字节增至 4677 字节。

|本地 MCP 配置数|原中位数 ms|当前中位数 ms|原 P95 ms|当前 P95 ms|
|---|---|---|---|---|
|0|2.832|2.907|4.430|5.081|
|10|5.862|6.098|10.096|8.479|

该测量只覆盖目录函数，未计网络与渲染。同期运行其他测试，单组 P95 波动不能推论线上性能。

## 复测与后续

在独立克隆按[交接](development-handoff.md)准备解释器及 gstack `/browse`。性能脚本仅保存在本机。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_report_comparison test_stock_lookup test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_market_context test_market_sources test_market_feed test_expert_installation_tools test_analysis_tool_activity test_finance_tools test_plugin_lifecycle test_price_tool_example -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case market-settings --case market-context --case research-home --case expert-preparation --case finance-tools --case tool-loading --case tool-runtime --case mode-isolation --case stock-lookup --case standard-composer-320 --case standard-composer-390 --case usage-guide-narrow
node tests/test_standard_console_runtime.cjs
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
& $p .tmp/bench_sources.py
```

尚未验证真实设备、外部服务连通性、生产数据或长时压力。未发送真实邮件，未推送或部署。下一步复用已安装工具和个人调用统计，在普通模式增加常用工具入口，支持查看权限变化原因和返回原草稿。打开详情时不自动选择工具。
