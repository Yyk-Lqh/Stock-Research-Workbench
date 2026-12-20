# 第三阶段 · 统一调用记录

## 开发前审计与实施计划

现有 `analysis_tools.history` 只能读取单个工具在最近 100 个任务里的 12 条事件，同时返回执行和回执。预测检查和渲染器缺少可按插件筛选的执行记录。任务事件已持久化，`memory_tasks` 记录归属，任务元数据可恢复模式。

1. 先用真实控制接口测试跨身份、模式隔离、旧记录、过滤及翻页。新接口复用原事件和任务归属，在数据库内先限制范围再分页。记录跟随任务和事件的保留策略，不复制输入、输出和凭据，也不清理用户历史。
2. 补足普通 MCP 调用标识、预测检查、图表和报告插件事件。只显示有终态的执行尝试及交付结果，重试各自一行。缺少来源标识的旧事件不猜测。保留原工具卡片接口。
3. 从工具中心进入，按来源、状态、标识筛选，返回任务。切换身份和模式清空旧数据。在 gstack /browse、真实本地服务和隔离测试库检查完整路径、重载与响应式布局。
4. 测量大批量历史查询，循环验证重启、重复操作和超时。持续多日的稳定性需单独记录实际运行时长。完成构建检查、补丁验证与验收说明。

## 使用方法

[桌面调用记录查询与回看](tool-history-desktop.md)列出了目录搜索入口、筛选和返回原任务的步骤。

打开「工具中心 → 调用记录」。在当前模式选择来源、执行结果，或输入工具标识后按回车。每页显示 10 条，支持上一页和下一页。点击「查看任务」核对完整过程。切换身份、切换模式和离开工具中心均会清空面板。当前检出已包含全部代码，未改动原工作区的业务数据。

## 实现与边界

|入口|记录方式|限制|
|---|---|---|
|普通分析、专家和专业工作流|复用已结束的 `tool` 事件，覆盖 MCP、行情、本地金融工具及 HTTP。普通 MCP 补记绑定字段。每次操作尝试单列，失败时显示可用的错误码|忽略选择后未调用、仍在运行、缺少绑定的历史事件和 Agent 的重复回执。执行失败可能发生在发出网络请求之前。HTTP 隐藏目标地址|
|预测流程|`Progress.plugin` 复用计时和错误处理。五类本地检查、逐图渲染、报告生成均记录绑定，在原有步骤内完成|报告记录代表该节点及其主要渲染器，不展开内部文本和图表子调用。没有可绘制数据时不生成虚构调用|
|邮件|按任务的 `mail` 结果展示，包括模拟、部分成功和待确认|不列收件人或逐邮箱事件。复核跳过和超时没有投递记录，可在原任务查看决定|
|持久化|`GET /api/memory/tools/history` 依托 `memory_tasks` 和服务端任务模式校验，按事件序号倒序取下一页，绑定标识按字面匹配。完整参数见[控制接口](control-api.md)|跟随原任务与事件保留。删除会话不会删除既有任务绑定。未增加独立归档或自动过期。无主任务、配置页直接调试和后台独立服务不纳入个人记录|
|旧库与升级|新增可重建的 SQLite 局部索引 `task_execution_history`。已登记在结构目录。启动复用原库，仅索引具备有效 JSON 和终态的相关事件|无效 JSON 不进入索引，不修改原事件。升级预演使用副本。旧版工具卡片的近期记录接口保留|

## 验收证据

Windows 本机独立检出，Python 3.11.15，SQLite 3.53.1，受控测试服务、合成行情和本地文件模拟投递。各轮有交集，不能直接相加。

- gstack /browse 批次 `run-ch6pg2ug` 七项通过，包含 `tool-directory`、`tool-runtime`、`standard-tools`、`mode-isolation`、`record-recovery`、`prediction-review` 和 `tool-fields`。工具目录夹具五轮任务共四次实际工具执行。测试将页面请求的每页条数改为 2，实际查询控制 API，验证下一页、返回、筛选、模拟 503 重试、跳转到正确任务和第二身份空结果。9 项资源的 SHA-256 匹配。桌面和 390 像素窄屏见包内 `evidence/screens/`。
- 首轮浏览器测试脚本的局部变量遮蔽了浏览器 `history`，改名后复跑通过。早期 Python 专项命令误用了不存在的 `test_workflow_http`，已改为实际承载 HTTP 场景的 `test_workflow_extended_nodes`。
- 上阶段的连接中断修复提前读取了 CSRF 拒绝请求的正文。现改为先返回 403，再对通过来源与会话验证的本地 API 请求做限时、限量清理，不解析正文或分发业务。拒绝顺序、大请求体和 GitHub 插件路由三项各连续通过 10 次。
- 关联回归 122 项通过。首次沙箱内全量测试进程异常退出，没有完整统计。使用系统临时目录重新串行运行后，结构检查发现局部索引未登记。已补充结构目录、旧库预演与损坏事件回归。结构、迁移及调用链专项共 88 项全部通过。全量与复验按名称核对的结果见下表和包内 `evidence/coverage.json`。
- Node 的 14 个测试脚本、控制台构建与预算、Ruff、Schema 目录、运行图、命名、仓库卫生、离线 wheel 安装及补丁检查通过。新增 `tool-history.js` 为 4,770 字节，独立上限 6,000 字节，原有资源预算未放宽。

- 通过 `tracemalloc` 复现 HTTP 适配器异常路径的连接警告。`HTTPError` 现在会在转换为服务错误前关闭。增加 403、429、503 的关闭和重试语义断言，最后一次专项运行开启 `ResourceWarning` 检查，无该警告。

|批次|结果|
|---|---|
|全量串行，结构目录修复前|1,230 项，1,225 通过、3 失败、2 跳过，689.209 秒|
|补齐结构目录后|88 项通过，包括上述 3 项和旧库预演。后续将目录版本升为 7|
|最终适配器、结构及历史专项|75 项通过，40.741 秒|
|按当前测试发现的名称逐项核对|1,233 项中 1,231 项有通过记录，2 项跳过，未覆盖 0 项。最终修复后未重新整轮运行|

两项跳过均由 Windows 账户的符号链接权限导致，分别涉及外部数据库链接以及预测归档与锁文件的链接。仍需在允许创建符号链接的环境复测。

### 性能与稳定性

在同一个临时数据库写入 2,000 个任务，每个含 100 条无关步骤和 1 条 MCP 执行事件。单次预热后各取 5 次中位数。无索引到有索引，前 20 条查询从 5.390 降至 1.295 毫秒，查无匹配从 99.055 降至 10.381 毫秒。首次重新打开并建立索引用时 210.817 毫秒。结果仅适用于本机该数据分布，未测生产库延迟。

同一临时工作区循环 120 轮，每轮暂停后关闭并重启本机服务，核对恢复前后预览和分析标识，完成后检查无剩余暂停任务。40 次取消、39 次模拟到期、40 次跳过，最后一次确认生成一份模拟邮件。分页读回 120 条报告记录，普通模式不可见。用时 128.07 秒，按轮采样的活动线程数首轮、末轮和最大值均为 3，末次数据库 4,562,944 字节。这是短期循环测试，未覆盖连续多日的资源变化、断电中断和真实外部投递。

### 复跑

在独立检出根目录使用测试依赖和临时目录。`$browse` 指向本机 gstack 的可执行文件。

```powershell
$py = "./.qaenv/Scripts/python.exe"
$env:PYTHONUTF8 = "1"
$env:NO_PROXY = "localhost,127.0.0.1,::1"
$env:PYTHONPATH = "$PWD/src"
& $py -m unittest discover -s tests -v
$env:PYTHONPATH = "$PWD/src;$PWD/tests"
& $py -m unittest -v test_tool_history test_prediction_review test_price_tool_example test_analysis_tool_activity test_prediction_tool_chain test_workflow_agent_node test_workflow_tool_contract test_mode_isolation test_workflow test_workflow_extended_nodes test_control.ConsoleAPITests test_workflow_browser_runner
& $py -m unittest -v test_tool_history test_schema_planning test_database_migration test_migration_preflight test_prediction_review test_price_tool_example
& $py -W always::ResourceWarning -m unittest -v test_agent_service test_schema_planning test_tool_history
& $py scripts/check_tool_history.py --tasks 2000 --cycles 120
& $py scripts/run_workflow_browser.py --browse $browse --case tool-directory --case prediction-review --case mode-isolation --case tool-fields --case tool-runtime --case standard-tools --case record-recovery
& $py scripts/build_console.py --check --check-budget
& $py scripts/build_schema_catalog.py --check
& $py scripts/build_runtime_diagram.py --check
& $py scripts/check_naming.py
& $py scripts/check_repo_hygiene.py --include-untracked
& $py -m ruff check src/stock_predict_mailer src/mcp_server tests scripts examples/price_tools.py
Get-ChildItem tests/test_*.cjs | ForEach-Object { node $_.FullName }
& $py scripts/check_installed_wheel.py --offline
git diff --check
```

## 交付

基线 `bcf2734494eda1b2f3611ff4114261a1fe12cda6` 的干净检出使用完整补丁 `workbench-all.patch`，共 68 个文件。已应用[第二阶段](prediction-review-20261213.md)完整补丁的检出使用 `tool-history.patch`，涉及 29 个文件。两者任选其一，先运行 `git apply --check` 确认基线。包内 `patches.json` 和 `files.txt` 分别提供结果树、摘要及改动清单。当前未提交、推送或部署。
