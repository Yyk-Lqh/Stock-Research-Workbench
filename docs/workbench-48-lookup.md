# 48、49、51 · 普通模式快速股票查询

2026-12-17 · `codex/quick-stock-lookup` · 基线 `f86def3` · [交接](development-handoff.md) · [接口](control-api.md)

## 入口与行为

普通模式从侧栏点击放大镜「快速股票查询」。输入 `SH600519` 或 `600519.SH`。仅输入六位数字时，需要选择上海、深圳或北京。查询只匹配本人的普通模式主报告，按市场区分同号证券。格式通过不代表证券实际上市。

- 结果显示标准代码、市场、自选状态和报告份数。已有报告时提供最近更新时间、来源标记、分析状态及上游模型。可预览最新报告，或打开历史列表选择原会话。旧轮仍可回看。
- 「加入自选」沿用带版本的个人清单。多窗口修改冲突时提示重新查询。编辑输入即清除旧结果，取消未完成的读取。切换模式或身份时关闭窗口。
- 「新建分析」先保存当前草稿，创建空白会话，只预填代码。历史续接也要先保留草稿。存储失败时留在原会话。查询不会发起预测、行情请求或邮件投递。新会话使用原有模板规则，行情授权与邮件开关需重新确认。

## 问题、实现与提交

|提交|问题和改动|
|---|---|
|`6e2d705`|用户仅有证券代码时需分别打开多个入口，先记录查询范围和验收条件|
|`10a5cf8`|原接口测试返回 404。`control/server.py` 和 `recent_research.py` 新增 `GET /api/tasks/stock`，复用证券代码归一和精确历史查询。只返回本人该标的自选状态、版本及最新报告摘要。`tests/test_stock_lookup.py` 和 `scripts/check_business_scenarios.py` 提供权限及业务演练|
|`c031871`|以往读取自选和历史使用可写连接及应用写锁。`personal_watchlist.py`、`recent_research.py` 改用独立只读连接，清单修改保留事务。测试禁止查询函数打开写连接。无表结构变更|
|`c0be7ca`|新增 `web/modules/stock-lookup.js`、`web/stock-lookup.css` 和查询窗口，调整导航、身份、普通分析与最近研究模块。`app.js` 原先吞掉存储异常，现返回保存状态，`workspace.js` 在切换前处理失败。更新静态资源、构建清单、生成的 `memory.js` 和浏览器场景|
|`f0790ef`|`scripts/run_workflow_browser.py` 和 `tests/browser_stock_lookup.js` 扩展十种视口、深浅主题和焦点验证。首次测试默认进入专业画布，已显式切换普通模式，再从窄屏抽屉进入并验证专业模式隐藏入口|

## 验收证据

- Python 3.11.15 与 3.13.6 各通过 151 项定向回归，耗时 124.361 秒、139.311 秒，包含 5 个查询测试。此前各 150 项与之重叠。未重跑整个项目。
- 26 组隔离业务演练通过。记录 212 次请求、1391 条事件和 83 条任务，其中 64 次完成、17 次预期取消、2 次预期失败。第 26 组 `.tmp/scenarios-zyz7wg82/26-stock.json` 中唯一的合成分析 `247c0f8c779e49efb9766ec97ce5a4d4` 产生 18 条事件。后续禁止提交任务，查到报告、加入自选、重新查询与预览均成功。切换身份后无历史和自选状态。
- gstack /browse 通过 12 个不同场景。重复场景按最后一次通过取证，共 83 张截图。查询场景仅准备两份模拟报告，任务提交始终为 2 次。预览命中 `fd4086bc61d84334b61053c1c152017c`。覆盖版本冲突、模拟 503、存储失败时的新建与续接保护、切换代码与身份后的迟到响应，以及新会话草稿、邮件和行情工具状态。
- 查询窗口分别在 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812 检查空结果、已有报告和深色主题。自动检查窗口宽度和可见按钮、输入框、选择框中心可达性。实际截图在 `.tmp/workflow-browser/run-gedln52k/stock-lookup/`，包括 `lookup-found-1366x768.png` 和 `lookup-dark-375x812.png`。移动端为模拟视口。
- Ruff、编译、243 个 JS 文件语法、18 组 CJS、构建与资源预算、结构目录、运行图、命名、仓库卫生、Git 差异及 0.6.0 离线安装通过。截图、日志、性能脚本和回执见 `.tmp/验收证据-快速股票查询.md`，均留在本机。

## 成本与边界

相对 `f86def3` 按 LF 未压缩字节计，`memory.js` 增加 7033，`index.html` 增加 2381，`app.js` 长度不变，新增样式 1368。查询使用一次 HTTP 请求，后台分别读取报告和自选清单。清单版本保护后续写入，两次读取不构成原子快照。

Python 3.11.15 临时库，单身份、100 个证券代码循环、每份报告附 2 KiB 合成文本、无绑定会话。每个规模分别预热两次，测量 20 次，P95 为升序第 19 个样本。单位为毫秒。同期还有其他回归运行。

|任务数|命中中位数|命中 P95|未命中中位数|未命中 P95|
|---|---|---|---|---|
|1000|13.440|15.763|13.316|17.639|
|5000|53.539|66.481|52.615|57.710|
|20000|217.128|226.018|210.271|220.097|

这是新查询的存储层基线，不包含网络、渲染或会话解密。精确计数会扫描本人候选记录，后续可验证按身份与证券建立索引的成本。未连接生产数据、真实模型或外部行情，未部署。本轮仅本地提交。下一步见[同一证券的两份报告对照](development-roadmap.md)。

## 复测

在独立克隆按[交接说明](development-handoff.md)设置解释器、临时目录、PYTHONPATH 和 gstack /browse 路径。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_stock_lookup test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_market_context -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case stock-lookup --case report-center --case recent-research --case personal-watchlist --case usage-guide --case usage-guide-narrow --case mode-isolation --case record-recovery --case standard-tools --case market-context --case standard-composer-320 --case standard-composer-390
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
$env:PYTHONPATH="$PWD;$env:PYTHONPATH"
& $p .tmp/bench_lookup.py
```
