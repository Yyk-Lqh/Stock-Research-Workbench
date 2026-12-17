# 48、50、51 · 普通模式报告中心

2026-12-17 · `codex/workbench-phase37` · 基线 c4e2f59 · [交接](development-handoff.md) · [接口](control-api.md)

## 使用与范围

- 从侧栏或使用指南打开「报告中心」，也可直接打开 `#reports`。从专业模式进入会切换到普通模式。每页默认 10 份，按更新时间倒序展示本人已完成的主报告，同一证券可有多份。
- 组合使用证券代码、标的关键词、上海起止日期和分析状态。日期含首尾两天。结果显示合成标记、上游模型、上海时间和分析状态。仅统计当前页。分页失败保留上一页并可重试，重置可回到无筛选的首页。
- 「查看报告」在沙箱中预览，去除脚本，下载使用服务端原始 HTML。「继续分析」仅对原会话的最新轮次开放，进入前重新核对任务及最后一轮。打开报告和续接会话均不提交新任务或发信。
- 本标签页按工作区和个人身份保存已应用的筛选条件、分页游标与滚动位置。切换身份或离开页面时撤销读取，迟到响应不能回填。存储不可用时仍可查询。每页独立读取，期间如有任务删除或新增，可重置到首页重新查询。

## 问题、修改与提交

1. `03656e1` 记录查询、页面、性能和隔离验收计划。基线下 `GET /api/tasks/reports` 返回 404。最近研究会归并同标的，普通任务记录又包含其他类型的任务，二者均不能直接提供逐份个人报告查询。
2. `677037f` 在 `control/recent_research.py` 和 `server.py` 增加[报告接口](control-api.md)，要求明确的普通模式和有效个人身份。先筛选再按时间及行号翻页。只读取当前页对应的原会话末轮。`modes.py` 修复旧任务归属恢复时直接解析损坏 JSON 导致的启动失败，保留损坏数据。补充 `tests/test_report_center.py` 与 `scripts/check_business_scenarios.py`。
3. `04dc247` 新增 `web/modules/report-center.js`、`web/report-center.css`，调整 `index.html`、`app.js`、导航、会话和身份切换模块，更新静态资源注册与 `scripts/build_console.py`，重新生成 `web/memory.js`。375 像素宽时刷新按钮曾被挤成两行，已禁止收缩并加大窄屏操作区。`scripts/run_workflow_browser.py` 和 `tests/browser_report_center.js` 检查视口与主要按钮可达性。
4. `6ec94d4` 解决 `UNKNOWN_SCHEMA_OBJECTS`。首次放在 `memory.py` 的动态索引未被离线目录生成器提取。迁入 `control/store.py` 并使用静态定义，更新 `scripts/build_schema_catalog.py`、`operations/schema_catalog.json` 和 `tests/test_schema_planning.py`。基础任务库结构版本 3，已有上一版索引的库只需补建 `personal_report_time`。通过当前结构识别、只读演练、旧数据与损坏记录复测。未增加数据表。`scripts/benchmark_report_center.py` 对比索引与扫描，校验每轮结果相同，另测空结果和建索引成本。
5. `8b8498d` 补充下载验证。测试截取浏览器交接前的 Blob，核对文件名、链接和原 HTML 内容，未向用户下载目录写文件。

## 业务回执与浏览器证据

本轮完整重跑 25 组隔离演练均通过，206 次记录请求、1373 条事件、82 条任务记录，含 63 次完成、17 次预期取消、2 次预期失败。第 25 组见 `.tmp/scenarios-d475m40q/25-reports.json`。

|运行或操作|结果|
|---|---|
|`e6a38e73f85c41ceba5deb0f9cdf5733`|首次研究 600519.SH，18 条事件，旧轮可回看|
|`bb049f185c784aa386382a1e288d5915`|同会话再次研究，18 条事件，第一页可续接，第二页旧轮无会话入口|
|查询与授权|筛选正常返回两页，降级结果为空，读取原报告成功，其他身份列表为空，直接访问原报告返回 403|

gstack /browse 完成 8 个不同场景，另对报告中心补跑下载检查。每个场景取最后一次通过的证据，共 40 张截图。报告中心场景创建 12 份合成报告，预览与续接后任务提交仍为 12 次。核对 `169d6529c397485988a301bd57e9b911` 的下载内容，覆盖错误日期、组合查询、模拟 503 后重试、第二页重载、跨模式返回、滚动恢复和切换身份后的迟到响应。

- 桌面截图 `.tmp/workflow-browser/run-id49hvzt/report-center/reports-page-1366x768.png`，窄屏截图为同目录 `reports-filtered-375x812.png`。检查 1600×1000、1366×768、390×844 和 375×812 页面宽度及筛选、刷新、报告操作中心点。移动端为模拟视口。
- Python 3.11.15、3.13.6 各运行 257 个定向测试，分别耗时 168.754 和 184.251 秒。各通过 256 项，无失败。当前账号无法创建符号链接，各跳过 1 项外部数据库链接诊断。早期 140 项回归与此重叠，未重复计数。
- Ruff、Python 编译、241 个 JS 文件语法、18 组 CJS、构建一致性及预算、结构目录、运行图、仓库卫生、命名、Git 差异和 0.6.0 离线 wheel 安装通过。本机索引见 `.tmp/验收证据-报告中心.md`，截图、日志与回执不提交。

## 性能和限制

相对 c4e2f59，按 LF 换行的未压缩字节数，`memory.js` 增加 6581，`app.js` 增加 115，`index.html` 增加 2910，新增独立样式 3130。原有资源预算未放宽。

Windows x64、Python 3.11.15、SQLite 3.53.1。临时库中同一身份按 100 个证券代码循环，每份合成报告附 2 KiB 文本，无绑定会话。每页 10 项，深页游标之后剩 100 项。对同一查询交替使用时间索引和 `NOT INDEXED`，各预热两次后测量 20 次，P95 取第 19 个样本。单位为毫秒。测量期间还有其他回归运行。

|任务数|查询|扫描中位数|索引中位数|扫描 P95|索引 P95|
|---|---|---|---|---|---|
|1000|首页|13.779|1.235|14.771|1.864|
|1000|深页|10.336|1.291|10.969|1.84|
|1000|单日降级|12.401|1.313|13.456|1.481|
|1000|无匹配|9.204|7.716|10.402|8.493|
|5000|首页|64.091|1.168|75.495|1.508|
|5000|深页|38.256|1.446|49.66|2.608|
|5000|单日降级|49.877|1.351|57.188|1.666|
|5000|无匹配|46.202|33.769|53.674|39.508|
|20000|首页|255.52|1.206|310.699|1.597|
|20000|深页|151.614|1.412|189.726|2.54|
|20000|单日降级|183.711|1.452|263.887|3.171|
|20000|无匹配|163.961|125.131|229.845|174.093|

2 万条记录的一次索引重建耗时 182.118 毫秒。无匹配关键词仍需遍历候选报告。此处仅对比同一查询的存储层开销，未计会话解密、网络和渲染，不能推算端到端速度或其他用户的数据分布。

## 复测与后续

在独立克隆根目录按[交接说明](development-handoff.md)设置 Python、临时目录和 gstack /browse。使用合成数据和回环服务。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_report_center test_recent_research test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_workflow_chat test_forecast_console test_workflow_browser_runner test_workspace_backup test_schema_planning test_database_migration test_migration_preflight test_diagnostics test_tool_history -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case report-center --case recent-research --case personal-watchlist --case usage-guide --case usage-guide-narrow --case mode-isolation --case record-recovery --case standard-tools
& $p scripts/benchmark_report_center.py
& $p scripts/build_console.py --check --check-budget
& $p scripts/build_schema_catalog.py --check
& $p scripts/check_installed_wheel.py --offline
```

本轮未重跑整个项目，未验证真机、生产数据、真实外部模型和长时并发。原目录及 8767 服务保持原状，未推送或部署。下一步按[路线](development-roadmap.md)补齐普通模式快速股票查询，优先复用已有授权、草稿与历史记录。
