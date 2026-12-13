# 预测报告交付复核与第二阶段验收

2026-12-13。本次补齐[第一阶段验收](plugin-acceptance-20261213.md)场景三的预测图人工确认。执行顺序见[实施计划](prediction-review-plan-20261213.md)。专业模式的预测任务能在报告生成后等本人决定是否发送，刷新页面或服务正常重启后可以继续原任务。已用本地合成资料、受控模型和文件模拟投递验证。没有向外部地址发送邮件。

## 在专业模式使用

1. 打开自定义预测流程，选中末端「邮件交付」。在「报告生成后」选择「等待本人复核」，最长等待 15 分钟、1 小时或 24 小时，保存版本。未配置的流程保留原有按本轮授权直接投递的行为。
2. 从画布或流程对话发起运行。本轮需主动勾选邮件并填写已授权的收件人。没有启用通知时只生成报告。保存配置、单步调试和查看历史不会授予发送权限。
3. 报告生成后核对渠道、合成数据标记、发件人、全部收件人、正文和展开后的图表。界面读取失败时禁止确认并提供重试。关闭界面后可从原运行记录返回。
4. 在截止时间前确认或选择「仅保留报告」。跳过或超时均以保留报告结束，取消会终止任务。实际截止取配置时长、预测有效期和预测生成后 24 小时三个上限中最早的一项。以邮件回执核对结果。

[专业模式使用说明](professional-workflow.md)和[控制接口](control-api.md)已同步更新。复核功能沿用现有终端节点、任务所有者和加密检查点，无需迁移数据库。活动及暂停任务合计仍受四个并发名额限制。

## 实现和审计

|范围|变化与检查|
|---|---|
|流程配置|`delivery` 节点的 `data.config` 可填 `{"review_seconds":3600}`，只接受 900、3600、86400 三种整数。保存可运行的复核流程会补齐可选输入 `notify` 和 `recipients`。画布和流程对话每次运行单独授权。|
|暂停与恢复|`workflow_runtime.py`、`workflow_pauses.py`、`prediction_review.py` 和 `orchestrator.py` 保留上游分析、报告和已用额度。复核只计一次交付步骤，继续时不重新执行分析、工具或制图。任务状态保持 `working`，步骤状态为 `needs_input`。|
|待复核预览|持有原会话和对应 `X-Memory-Key` 的所有者在 `X-Analysis-Mode: professional` 下请求 `GET /api/tasks/{id}/delivery-review`。仅等待期可读，禁止缓存。返回 `request_id`、`analysis_id`、`sender`、`recipients`、`transport`、`synthetic`、`report` 和 `charts`。正式报告接口在完成前仍返回 `NOT_READY`。|
|确认与撤权|沿用会话和 CSRF 校验。向 `POST /api/tasks/{id}/continue` 提交 `{"node":"mail","request_id":"事件标识","action":"send","values":{}}`，用步骤事件的 `step` 与 `request_id` 替换示例值。可以改用 `skip`，不接收新收件人或正文。`timeout` 仅由服务端触发，重复处理返回冲突。|
|投递边界|确认和恢复执行时重新核对时效、合成数据许可、每位收件人、发件人、连接配置及 MCP 邮件工具授权。提交前撤权仍可跳过。已接受确认、恢复执行前撤权时任务以 `PERMISSION_DENIED` 结束。已领取投递后发生进程中断时不自动重发，需查收回执，未验证外部服务恰好送达一次。|
|额外修复|`server.py` 在合法来源和会话的控制 API 请求缺少有效 CSRF 令牌时，复用有上限的请求体丢弃逻辑，避免 Windows 客户端因未读完请求体而偶发断连。70,000 字节非法 JSON 回归要求返回 403，不解析内容或进入插件下载。|

## 验收记录

Windows 独立检出，Python 3.11.15，Node 24.16。各轮有重叠，分别列出。测试名称及结果摘要保存在交付包 `evidence/` 下。

|检查|结果|证据|
|---|---|---|
|全量 unittest，修复连接中断前|1,224 项，1,221 通过，1 错误，2 跳过，683.194 秒。当前 Windows 账户不能建立符号链接，跳过外部数据库链接、归档及锁链接两项|`review-full.txt`|
|工作流、预测、模式隔离和浏览器运行器|95 项全部通过，125.867 秒。覆盖 11 步组合，包括五项检查、分析、`chart_line`、`report_evidence`、复核与模拟投递|`review-final.txt`|
|连接问题复现|`test_github_plugin_routes_require_csrf_and_persist_only_valid_declarations` 五次中四次通过，一次出现 `WinError 10053`|`review-csrf.txt`|
|修复后重复验证|原用例连续 20 次通过，19.565 秒。控制台 API、插件生命周期、Webhook 和预测复核 42 项全部通过，49.063 秒|`review-csrf-fixed.txt`、`review-guard.txt`|
|gstack /browse|13 个不同场景均通过。后续复查 6 项，修复连接中断后再复查复核场景，均通过。最终 7 个页面资源与源码 SHA-256 一致|`browser.json`、`assets.json`、`receipt.json`、`screens/`|
|构建与静态检查|14 个 Node 测试脚本、Ruff、控制台同步和体积、Schema 目录、运行图、命名、仓库卫生、补丁空白与离线 wheel 安装检查通过|`memory.js` 3,263,413/3,265,000 字节，`prediction-review.js` 4,583/5,000，`workflow-tools.css` 2,827/3,000|

修复后申请在沙箱外分四组重跑全部 93 个测试模块，自动审批因使用额度耗尽未能放行。改在沙箱内重跑受影响的用例，未获得修复后全量通过记录。仍需在具备测试进程管理及符号链接权限的隔离环境复跑完整套件。

### 真实入口及边界

- 画布任务 `8a64f5848c264b519b9c871f7722a250` 使用合成资料和 `qa@example.invalid`。复核前无出件，确认后仅有一份 `simulated` 回执。模拟预览接口返回 503 时确认按钮保持禁用，重试后可查看实际图表。
- 流程对话任务 `94c3b332ecc84be083dfd568f750b322` 刷新后沿用同一任务。选择仅保留报告，`mail` 为 `null`，下一轮授权已清除。截图覆盖配置、输入、正文、图表、深色、恢复及 390 像素窄屏。
- `tests/test_prediction_review.py` 八项测试还核对了服务重启、身份隔离、超时、重复提交、收件人部分撤权、MCP 端点变更及禁用通知。实际外部邮件、远程模型和公网回调未参与。

## 复跑方法

在已安装项目测试依赖的独立检出中执行。`$browse` 指向 gstack 的 browse 可执行文件。全量测试使用仓库外的系统临时目录和一次性工作区。

```powershell
$py = "./.qaenv/Scripts/python.exe"
$env:PYTHONPATH = "$PWD/src"
$env:PYTHONUTF8 = "1"
$env:NO_PROXY = "localhost,127.0.0.1,::1"
& $py -m unittest discover -s tests -v
$env:PYTHONPATH = "$PWD/src;$PWD/tests"
& $py -m unittest -v test_mode_isolation test_prediction_review test_prediction_tool_chain test_workflow test_workflow_browser_runner test_workflow_chat test_workflow_extended_nodes test_workflow_research
$caseName = "test_control.ConsoleAPITests.test_github_plugin_routes_require_csrf_and_persist_only_valid_declarations"
$repeat = @($caseName) * 20
& $py -m unittest -v @repeat
& $py -m unittest -v test_control.ConsoleAPITests test_plugin_lifecycle test_prediction_review test_workflow_webhook
& $py scripts/run_workflow_browser.py --list
& $py scripts/run_workflow_browser.py --browse $browse --case prediction-review --case prediction-panels --case lifecycle --case chat --case recovery --case validation --case mode-isolation --case stock-research --case prediction-agent --case tool-fields --case human-output --case record-recovery --case migration
& $py scripts/build_console.py --check --check-budget
& $py scripts/build_schema_catalog.py --check
& $py scripts/build_runtime_diagram.py --check
& $py scripts/check_naming.py
& $py scripts/check_repo_hygiene.py --include-untracked
& $py -m ruff check src/stock_predict_mailer src/mcp_server tests scripts examples/price_tools.py
Get-ChildItem tests/test*.cjs | ForEach-Object { node $_.FullName }
& $py scripts/check_installed_wheel.py --offline
git diff --check
```

## 应用和后续

两个补丁任选一个。基线 `bcf2734494eda1b2f3611ff4114261a1fe12cda6` 的干净检出使用 `workbench-all.patch`，包含两阶段共 55 个文件。已完整应用第一阶段 `workbench.patch` 且没有额外改动时使用 `prediction-review.patch`，涉及 25 个文件。先用 `git apply --check` 核对选定补丁，再用 `git apply` 应用。独立开发检出已含全部修改，无需再次应用。两条路径均用临时索引核对结果树，见 `patches.json`。文件清单与内容摘要见 `files.txt` 和 `SHA256SUMS.txt`。没有覆盖原目录的未提交修改，未提交、推送或部署。

[第三阶段](tool-history-20261213.md)已实现跨插件调用记录的身份隔离、保留策略和分页，后续再持续观测多日暂停、超时、取消和重启后的资源占用。外部账号、正式投递、第三方运行时及公网端点等决策继续按[第一阶段范围说明](plugin-acceptance-20261213.md)单独处理。
