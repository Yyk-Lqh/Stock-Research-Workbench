# 48、51 · 普通模式个人自选股

2026-12-16 · `codex/workbench-phase37` · 基线 f624a0d · [交接文档](development-handoff.md)

## 使用方法

1. 打开普通模式的「分析资料」→「自选股」。填写沪、深、北市场代码，例如 `600519.SH`，点击「添加」。也可输入 `sz000001`，清单会显示为 `000001.SZ`。已有标的会预填到添加框，需点击添加才会保存。
2. 选择清单中的证券代码即可填写本轮标的。原问题与模型版本保留，请核对预测日期、方向和来源。预填不会运行任务、开启行情查询或发邮件。更换标的后即便切回原证券也要重新授权。
3. 移除前可以取消。若其他窗口修改了清单，点击「刷新」核对当前内容，再决定是否重试。关闭弹窗后再次打开也会读取最新清单。
4. 已有图表、事实、数值预测、评价定义或其他证券的非合成方向预测时，请新建分析。保护已有资料可避免给旧数据换上新的证券代码。

## 问题、根因和改动

已有的“关注标的”记忆涉及有效期、确认状态与会话来源，通用查询也有最近 100 条限制。将该查询结果当成自选股可能遗漏标的，移除时还可能误删记忆。本轮采用单独的个人清单，维持手动增删与明确授权。沿用工作区本地身份和加密机制，按添加顺序保存，容量暂定为每个身份 100 只。不自动导入、同步或清理长期记忆。

|本地提交|涉及文件与变更|
|---|---|
|302cb0f|docs/development-roadmap.md 列出身份、版本、预填与验收条件|
|127eb5f|control/personal_watchlist.py 与 server.py 新增[清单接口](control-api.md)。tests/test_personal_watchlist.py 覆盖增删、加密、并发、重启、权限与容量。scripts/check_business_scenarios.py 记录结果|
|16a008c|web/index.html 增加弹窗和使用指南。web/modules/personal-watchlist.js、analysis-input.js 和 memory.js 处理交互和身份切换。scripts/build_console.py 更新构建清单，重新生成 web/memory.js。scripts/run_workflow_browser.py 增加截图检查，扩展 browser_personal_watchlist.js 和 browser_market_context.js|

`GET /api/memory/watchlist` 读取当前身份快照，`PUT` 携带版本号与单个代码增删。需要显式普通模式。SQLite 写事务内核对版本，冲突返回 HTTP 409。最后一项移除后仍保存版本。沿用已有 state 表，无需改表。关闭弹窗、切换身份及模式时清空界面，旧请求回包无法更新新清单。

## 验收回执

独立克隆内 `.tmp/scenarios-242ydqky/23-watchlist.json` 记录 11 次请求。其他窗口版本过期时冲突，服务重启后读回两只证券，最终清空并保留版本 4。

|操作|实际结果|
|---|---|
|身份甲添加第一只，旧窗口以版本 0 更新|添加成功，旧窗口收到 409|
|身份甲添加第二只，切换到身份乙|甲的版本为 2，乙读到空清单并单独保存一只|
|重启临时服务，恢复甲|读回 `600519.SH`、`000001.SZ`，版本仍为 2|
|移除两只，再用版本 0 写入|版本依次为 3、4，旧写入返回 409，清单仍为空|

浏览器自选股场景记录 7 次 PUT 尝试，含错误、去重和冲突，未提交分析任务。另一个合成行情场景验证用户重新授权后正常研究，首份任务为 `704cfe4d108646c2a5aabecc51f3538b`。测试首次打开及切换身份后默认进入专业流程目录，现已显式切回普通模式。行情测试原先只清除了 JSON 中的示例事实，表单仍有旧数据。改为同步表单和请求后，手动切换与自选切换均通过授权检查。

- Python 3.11.15 和 3.13.6 各通过 127 项定向测试，最终复跑分别为 97.524 和 113.429 秒。本轮未重跑全项目。23 组业务演练通过，共 78 条任务记录，含预期失败、取消和子任务。
- gstack /browse 的个人清单、行情授权、模式隔离、普通工具、桌面指南与窄屏指南共 6 个场景通过。26 张截图中，清单与预填各检查 1600×1000、1366×768、390×844、375×812 的溢出和操作可达性。移动端使用浏览器视口模拟。修正了窄屏交易所名称另起一行的问题。
- 本机 `.tmp/验收证据-个人自选股.md` 索引截图、业务记录与日志。桌面和窄屏截图见 `.tmp/workflow-browser/run-l3_zqfh1/personal-watchlist/personal-list-1366x768.png`、`personal-list-375x812.png`。本地证据未纳入提交。
- Ruff、编译、237 个脚本语法检查、18 组 CJS、构建一致性、资源预算、结构目录、运行图、命名、仓库卫生和 0.6.0 离线 wheel 安装通过。

## 性能与复测

对比 f624a0d，按 LF 换行计算，未压缩 memory.js 增加 6075 字节，index.html 增加 1289 字节。清单按需读取。Windows x64、Python 3.11.15、本地临时 SQLite 数据库，每档预热 10 次后计时 200 次。P95 为升序第 190 个值。覆盖打开数据库与读取，非空清单包含解密。本次为新增接口的存储层基线，未测网络或端到端耗时。

|证券数|中位数，毫秒|P95，毫秒|
|---|---|---|
|0|0.5130|0.6454|
|10|0.6063|0.9292|
|50|0.7661|1.2664|
|100|0.6209|0.8544|

按[交接说明](development-handoff.md)设置解释器、临时目录、PYTHONPATH 和 gstack /browse 路径。性能脚本保存在本机 `.tmp/watch-latency.py`。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_personal_watchlist test_memory test_mode_isolation test_control.ConsoleAPITests test_analysis_experts test_analysis_tool_activity test_forecast_console test_workspace_backup test_workflow_browser_runner -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case personal-watchlist --case market-context --case mode-isolation --case standard-tools --case usage-guide --case usage-guide-narrow
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
```

## 边界和下一步

这里只校验代码格式，不查询实际上市状态或证券名称。支持保存北交所格式，行情工具仍按自身的沪深范围决定能否查询。未接入生产数据、真实外部接口或正式调度，未做真机与长时负载验收。普通清单不会自动同步到专业工作流。下一步按证券归并普通模式的最近研究，复用任务记录和原报告，验证身份隔离、分页、删除后的回退和只读访问。
