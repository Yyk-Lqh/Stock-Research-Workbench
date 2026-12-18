# 第 48、49、51 阶段续作 · 普通模式研究首页

2026-12-18 · 本地分支 `codex/quick-stock-lookup` · 基线 `7002d73` · [交接](development-handoff.md) · [开发路线](development-roadmap.md)

## 已实现并验证

从侧栏「研究首页」或 `#home` 进入普通模式。启动时若地址已指定页面，沿用该页面。专业模式保留原入口。普通模式没有指定页面时，已有会话、任务、待处理请求或草稿优先回到分析工作台，空白状态进入首页。

- 输入带市场的证券代码直接查询本人研究记录。只输入六位数字时先选市场。自选股显示总数和最近添加的六只，点击代码进入查询。从查询窗口新建分析会保留原草稿，在新会话预填代码，需手动提交。
- 最近报告按更新时间列出五份，显示上海时间、来源标记、模型版本和分析状态。点「查看报告」才加载沙箱预览。可进入报告中心或按标的浏览历史。
- 无报告时可进入首次分析指引。模型入口跳转到模型服务，本轮行情入口打开工作台工具。首页只显示已有配置、授权和快照提示。报告和自选分别请求，读取失败时可独立重试。切换身份后清空内容并忽略原身份的迟到响应。

## 问题、根因和修改

|本地提交|问题与修改|
|---|---|
|`a9cebdc`|原入口分散在工作台、侧栏和报告中心。`docs/development-roadmap.md` 记录导航、草稿保护与验收范围|
|`426251f`|原回执没有连贯核对首页两份列表和报告归属。`tests/test_report_center.py` 和 `scripts/check_business_scenarios.py` 加入第 28 组|
|`dc5b3b2`|`web/index.html`、`web/research-home.css`、`web/modules/research-home.js` 增加首页，隐藏手机上重复的工作区标题。`control/server.py` 注册样式，`scripts/build_console.py` 更新资源清单，重建 `web/memory.js`|
|`dc5b3b2`|关闭页面会保存空白表单。仅判断存储键是否存在会误入分析页。`navigation.js`、`workspace.js`、`console-guide.js` 和首页模块核对实际输入及恢复位置。`memory.js` 模块处理切换身份，`composer-controls.js` 读取现有授权，`personal-watchlist.js`、`stock-lookup.js` 处理首页查询及返回|
|`dc5b3b2`|`tests/browser_research_home.js` 和 `scripts/run_workflow_browser.py` 补充浏览器回归。增加自选股失败重试后脚本仍按重试前的计数检查刷新，误报重复请求。将两类计数均改为刷新前取值，保留每类只增一次的断言并复测通过|

业务 API、数据表和索引均未变更。首页新增的两次读取为 `GET /api/tasks/reports?limit=5` 与 `GET /api/memory/watchlist`。复用 `GET /api/tasks/stock`、报告预览、自选写入及会话接口，无首页轮询。打开分析工作台后沿用原有行情大厅行为。

## 回执和验收

28 组本地合成演练全部通过，共 225 次请求、1445 条事件、86 条任务，其中完成 67 条、预期取消 17 条、预期失败 2 条。第 28 组 `.tmp/scenarios-q7jy0pd1/28-home.json` 中，600519.SH 任务 `9fc6bd38f5a449a8a67a75b23dda28cc` 记录 18 条事件。添加自选、读取报告和自选、打开原报告成功。切换到另一身份后两份列表均为空，直接查看原报告返回 403。

- Python 3.11.15 和 3.13.6 各通过 158 项定向测试，分别耗时 160.006 和 188.578 秒。未重跑全项目。
- gstack /browse 组合回归首轮 11 项通过、首页计数断言失败。修复脚本后首页和历史报告对比均通过，合计 13 个不同场景通过，保留通过场景截图 135 张。浏览器首页仅准备三份合成报告，预览最近任务 `6fe4606677804a519bf9fc33473f9f0f`。回退、刷新、输入保护、两类 503、切换身份和延迟响应通过。任务提交数保持三次，首页行情请求为零。
- 空白、已有记录和深色状态各测 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812。核对横向溢出、可见控件中心点和手机导航焦点。模拟视口，未测真机。桌面截图 `.tmp/workflow-browser/run-tm_ks_l2/research-home/home-ready-1366x768.png`，同目录手机截图 `home-dark-375x812.png`。
- Ruff、编译、247 个 JS 文件语法、18 组 CJS、构建和体积预算、结构目录、运行图、仓库卫生、命名、Git 差异及 0.6.0 离线安装通过。本机索引 `.tmp/验收证据-研究首页.md` 汇总截图、日志、测量和回执。临时材料未提交。

## 第 50 阶段性能抽测

相对 `7002d73`，以 LF 和未压缩 UTF-8 计，`memory.js` 增加 10220 字节，`index.html` 增加 3744 字节，新增 CSS 4416 字节。未放宽已有预算。浏览器连续点击两次刷新时，两份列表分别只请求一次。本机一次观测到两份列表就绪共 94 毫秒，包含测试脚本的 80 毫秒轮询间隔。

临时库中用 100 个证券代码循环生成带 2 KiB 备注的普通任务，并添加 100 只自选。分别计时两项后端函数，预热两次后各测 50 次，P95 取第 48 个样本，单位为毫秒。测试同时运行其他检查。下列结果不含网络和渲染。

|任务数|最近五份中位数|P95|自选中位数|P95|
|---|---|---|---|---|
|1000|2.192|3.107|2.026|2.862|
|5000|2.059|2.836|1.392|1.843|
|20000|1.966|3.004|1.376|2.342|

## 复测和下一步

在独立克隆按[交接](development-handoff.md)准备解释器和 gstack /browse。最后一条性能脚本仅保存在本机。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_report_comparison test_stock_lookup test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_market_context -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case research-home --case stock-lookup --case report-center --case recent-research --case personal-watchlist --case mode-isolation --case usage-guide --case usage-guide-narrow --case standard-composer-320 --case standard-composer-390 --case market-context --case record-recovery --case report-comparison
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
$env:PYTHONPATH="$PWD;$env:PYTHONPATH"
& $p .tmp/bench_home.py
```

本轮只验证本机隔离环境。未使用生产数据、真实外部行情或付费模型，未发送邮件、推送或部署。下一步梳理普通模式的数据源设置，验证切换标的、撤销授权、权限失效和离线恢复。自动取得行业成分、交易日历、真机和长时压力验证仍待推进。
