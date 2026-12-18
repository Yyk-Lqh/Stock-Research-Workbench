# 48、49、51 · 同一证券的历史报告对比

2026-12-18 · `codex/quick-stock-lookup` · 基线 `579d9a3` · [交接](development-handoff.md) · [接口](control-api.md)

## 使用方法

从报告中心点击证券代码，或从快速股票查询、自选股与最近研究进入该证券的历史报告。至少有两份报告时，点「选作对比」设定左列，再点另一份的「与此对比」。加载更多时保留选择，点「取消对比」或刷新可清除选择。关闭对比窗口后焦点回到第二份报告，方便继续更换对照对象。

「交换左右」只改变显示顺序。「查看原报告」打开对应任务的沙箱预览。高亮表示字段不同，提示条解释为何不宜直接比较。时间均按上海时间显示。报告里的 `analysis.generated_at` 沿用上游预测时间，另列任务更新时间。分析模型展示保存的名称，来源标记只表示是否声明为合成数据，不确认来源真实性。过期预测允许历史回看，不据此计算收益或预测准确率。

## 实现和修复

|提交|问题及处理|
|---|---|
|`a5c4f9b`|原历史列表只支持逐份查看，新增查询在基线返回 404。记录顺序、归属、可比条件和验收计划|
|`08af619`|新增 `control/report_comparison.py` 和 `GET /api/tasks/compare`。在同一只读快照中按 ID 检索，复用本人普通模式已完成主报告条件。校验归属后再核对证券代码。仅返回指定字段。见 `tests/test_report_comparison.py`、`scripts/check_business_scenarios.py` 和 `control/server.py`|
|`cf8db85`|新增 `web/modules/report-comparison.js`、`web/report-comparison.css`，调整报告中心、最近研究、`index.html` 和静态资源注册，更新 `scripts/build_console.py` 及生成的 `web/memory.js`。新增 `tests/browser_report_comparison.js`。首轮检查按 DOM 顺序误选了下层历史窗口，`scripts/run_workflow_browser.py` 改为优先定位打开的对比窗口，再检查溢出和操作中心点|

## 业务与测试

27 组隔离演练全部通过，共记录 217 次请求、1427 条事件、85 条任务，其中 66 次完成、17 次预期取消、2 次预期失败。第 27 组 `.tmp/scenarios-6uykgayd/27-compare.json` 保存两份 600519.SH 合成报告。

|任务|预测方向|上游模型|事件数|
|---|---|---|---|
|`1aea45a78d33488ea8a6891b50618904`|上涨|fixture-0|18|
|`6ee52adaba7d47b0903afdaedd46c963`|持平|fixture-1|18|

对照期间禁止提交任务。读取顺序、方向和模型与原记录一致，预览成功。切换到其他身份后同一查询返回 404。

- Python 3.11.15 和 3.13.6 各通过 157 项定向测试，分别耗时 153.696 和 169.192 秒。包含 6 项对照测试，覆盖混合来源、数值零、异常旧字段、时区等价、同号不同市场、权限与删除。未重跑全项目。
- gstack /browse 最终 9 个场景全部通过，共保留 91 张截图。对照场景准备 7 份报告，第七份 `5863f234cae04767b92ca1fbda3bf399` 与第一页之外的首份 `7ef8de3a4fb645a0922156316ecd87c4` 进行比较。模拟 503 重试、交换列后回看首份、关闭恢复焦点、删除后拒绝、刷新清除、切换身份丢弃迟到响应均通过，提交总数仍为 7。
- 对比窗口检查深浅两种主题，覆盖 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812。截图见 `.tmp/workflow-browser/run-qrg64ym3/report-comparison/comparison-light-1366x768.png` 和同目录的 `comparison-dark-375x812.png`。手机尺寸为模拟视口，未测真机。
- Ruff、编译、245 个 JS 文件语法、18 组 CJS、构建与资源预算、结构目录、运行图、命名、仓库卫生、Git 差异和 0.6.0 离线安装通过。本机索引为 `.tmp/验收证据-历史报告对比.md`。日志、截图、合成记录及本机性能脚本未提交。

## 查询成本与边界

相对 `579d9a3`，LF 换行下未压缩的 memory.js 增加 6929 字节，index.html 增加 1282 字节，独立 CSS 新增 2379 字节。未放宽现有资产预算，未新增数据表或索引。

在临时工作区使用 Python 3.11.15 按 100 个代码循环创建同一身份的模拟记录，每份含 2 KiB 文本。按任务 ID 对照相距较远的两份同标的记录。每组预热两次、测量 50 次，P95 为第 48 个样本。并行运行其他测试，单位为毫秒。

|任务数|中位数|P95|
|---|---|---|
|1000|1.474|1.759|
|5000|1.502|2.290|
|20000|1.356|2.095|

以上是对照函数的首次测量，不包含历史列表扫描、网络传输、页面渲染或真实模型。未使用生产数据、发送邮件、推送或部署。下一步按[路线](development-roadmap.md)整合普通模式研究首页。

## 复测

在独立克隆按[交接](development-handoff.md)准备解释器、临时目录和 gstack /browse。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_report_comparison test_stock_lookup test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_market_context -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case report-comparison --case report-center --case recent-research --case personal-watchlist --case stock-lookup --case mode-isolation --case usage-guide --case usage-guide-narrow --case record-recovery
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
$env:PYTHONPATH="$PWD;$env:PYTHONPATH"
& $p .tmp/bench_comparison.py
```
