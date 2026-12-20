# 51 · 联合业务演练

## 第二轮 · 2026-12-19

分支 `codex/forecast-review-center`，基线 `1b7fd5e`，演练扩展见 `fbdb433`、`fd77a4b`、`5ffe562`。下表按本地程序 `4fbf590` 复测。前 31 组保留原有标识，历史上合并编号和同号不同场景仍按脚本的独立名称计数。

| 业务 | 本轮断言 |
| --- | --- |
| 32–35 个人复盘 | 三种状态按身份汇总。预览后保存的绝对误差为 2。重试返回同一匿名评价编号，跨身份和跨模式被拒绝。统计中两条数值样本 MAE 为 3，同样本基准 MAE 为 9，方向样本命中 1/2。 |
| 36 行情观测 | 按次授权，质量报告排除 1 条未来观测。重复确认仍只有 1 份正式评价。 |
| 37–38 自选复盘 | 模拟重启和宽限边界，逾期不补做。三只股票各有 20 个收盘点。混用前复权和后复权时不合并。 |
| 39–42 联合复核与撤权 | 两个角色独立回答，跨身份无法确认，重启后本人可续办。退回、未核对、超时和第二模型失败不会产出已确认意见。在受理前撤权的回调、定时执行均被拒绝。 |
| 43–45 回放 | 并行子流程、重试和异常出口留有证据。归属丢失或错绑时无法从版本记录取回其他身份的数据。 |
| 46–50 知识与附件 | 核对历史版本、同日行级时间、删除占用、回答期间撤销及附件退役。不可用的原文不会进入回答或经其他节点读取。 |
| 51–53 任务保护 | 归属错绑后，报告、最近研究、任务记录和工具历史均隐藏该任务。删除、损坏或替换原任务后，迟到的请求不会再执行。提交回执失败时任务、绑定和会话轮次回滚。 |
| 54 本机插件 | 使用本机 stdio 适配器，验证首次安装、变更、回退、重新复核、撤权后历史回看以及另一身份点查被拒绝。 |

上表均为合成场景，业务断言来自实际控制台、任务存储、回环服务和本机工具。使用模拟时钟、模拟模型和文件投递。预测误差不能推导出实盘效果。

### 核验结果

| 解释器 | 场景 | 用时 | 请求记录 | 本机回执目录 |
| --- | ---: | ---: | ---: | --- |
| Python 3.11.15 | 54/54 | 150.620 秒 | 625 | `.tmp/scenarios-oq4v1ukl/` |
| Python 3.13.9 | 54/54 | 191.846 秒 | 628 | `.tmp/scenarios-2xt10kze/` |

每套包括 25 个子用例、129 份运行摘要、141 条本地操作记录和 580 个文件内匿名引用。两个解释器分别对 108 份 JSON 执行了脱敏和内容核对。计时为执行脚本的墙钟时长，未包含额外的交叉检查。

- 两套回执按场景、方法、路径和响应状态核对，均有 227 次 POST、40 次 PUT、8 次 DELETE。每个场景的运行状态、操作结果、测试与子测试数量一致。
- GET 分别为 350 和 353 次。第 2、4、39、40 组读取任务事件的次数依次为 23 / 24、28 / 34、10 / 9、28 / 27。第 12 组等待四个流程完成，读取工具历史 36 / 34 次。两套请求的数量差异仅发生在这五组 HTTP 200 的只读轮询。
- 每套有 108 次完成、17 次取消、4 次失败。取消来自第 11、14、18 组。第 16、17、41、50 组分别验证限额、超时、模型故障和附件失效。以上异常由场景主动触发并核对，54 组演练没有跳过或失败。

早期 `0914831` 与 `1732cd8` 上两版也各跑过 54 组。原始索引见本机 `.tmp/验收证据-第二轮业务演练.md`。当前程序的回执检查、差异排查和命令见 `.tmp/验收证据-第二轮联合验收.md`。

### 回执与复现

`scripts/check_business_scenarios.py` 和 `scripts/business_scenario_receipts.py` 生成版本 2 回执。通过必须同时满足原测试确实执行、无错误、无失败或跳过、存在实际业务证据。每份回执使用独立随机密钥生成匿名引用，密钥不落盘。保留状态、类别、计数、时间和明确允许的误差字段，动态路径折叠为 `{ref}`，不保存真实身份、原始工具参数、正文、模型文本、收件人或凭据。脚本客户端拒绝非回环地址与正式端口。脱敏测试和原业务断言分别执行。

```powershell
$env:PYTHONPATH="$PWD\src;$PWD\tests"
$env:PYTHONIOENCODING="utf-8"
$env:TMP=$env:TEMP="$PWD\.tmp"
foreach ($python in @(".venv/Scripts/python.exe", ".tmp/round2-py313/Scripts/python.exe")) {
    & $python -m unittest -v test_scenario_receipts test_business_scenario_privacy
    & $python scripts/check_business_scenarios.py
    if ($LASTEXITCODE) { throw "联合验收失败" }
}
```

复测单组可追加 `--case 33-observation` 或 `--case 52-task-no-relaunch`。每次新建独立目录，不改写以前的回执。参见[预测复盘](workbench-48-forecast-review.md)、[专业工作流](workbench-round2-workflows.md)和[发布条件](workbench-52.md)。

## 先前各批验收记录

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 359ebb7 · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

第 31 组[分析前检查](workbench-48-analysis-check.md)验证参数预检在未复核、标的不符、缺少时间、额外字段及身份和模式变化时的响应。预检未创建任务或打开 MCP 会话。

第 30 组[常用工具](workbench-48-common-tools.md)核对最近使用顺序、次数、卸载后回看、普通与专业模式隔离和跨身份访问。

第 29 组[数据源设置](workbench-48-sources.md)核对来源变化、卸载重装、重新授权、无数据回退和身份隔离。

第 28 组[研究首页](workbench-48-home.md)核对报告、自选和预览的归属，切换身份后两份列表均为空，原报告拒绝访问。

第 27 组[历史报告对比](workbench-48-comparison.md)验证预测方向、模型版本、原报告预览和跨身份拒绝，查询期间不允许提交新任务。

第 26 组[快速股票查询](workbench-48-lookup.md)核对标的精确匹配、加入自选、原报告回看和身份隔离。

第 25 组[个人报告中心](workbench-48-reports.md)覆盖同一标的多份报告、筛选翻页、旧轮回看与跨身份拒绝。

第 24 组[最近研究与历史报告](workbench-48-research.md)验证原会话删除后的报告回看、任务删除后的回退和其他身份访问被拒绝。

第 23 组[个人自选股](workbench-48-watchlist.md)验证身份切换、重启读取和版本冲突。清单操作不启动分析任务。

[每日市场复盘](workbench-47-daily.md)和[行业研究](workbench-47-industry.md)补足第 22、21 组演练。此前进展见[资料时点、预测与引用复核](workbench-46-cutoff.md)。20 组业务演练通过。下文保留上一轮实现与当时的限制。

续验见[插件升级、人工确认恢复和回退](workbench-42-compatibility.md)。本轮 19 组业务演练、6 个浏览器场景和离线安装通过，以下保留此前验收范围。

## 本轮范围

旧脚本依赖固定的 HTTP 服务对象，无法采集独立 Store 和进程内子任务回执。

scripts/check_business_scenarios.py 在测试生命周期内关联任务存储，真实执行 14 个本机测试，记录请求和终态事件。应用 API 不变。

## 本机验证

.tmp/scenarios-325jxhi7 共 150 次捕获请求、32 条完成和 5 条取消记录、871 个事件。两组角色测试直接使用执行器，HTTP 请求数为零。

浏览器回执和截图位于 `.tmp/workflow-browser/run-51uo33td/tool-recovery/`，可查看 result.json 和 call-chain-1366x768.png、call-chain-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case tool-recovery` 可复测相关界面。

## 十条路径的证据边界

执行 `& $p scripts/check_business_scenarios.py`。每次在 .tmp/scenarios-* 生成新回执。请求数仅统计脚本捕获的客户端请求。工具事件只计 kind=tool 的终态，共 10 条完成和 4 条失败。另存 2 条模拟邮件事件。各 JSON 的 runs 以任务编号为键，含事件、节点与可用的结果。不同隔离实例可复用 test-task，子任务事件可能只记在父任务中。

|路径|本轮记录|结论|
|---|---|---|
|普通研究到历史|market-context、usage-guide、tool-directory|合成标的补价、选择、报告和回看分场景验证|
|MCP 配置到轨迹|05-06-permissions 及 plugin-details|发现、复核、授权、执行、变更与历史通过|
|OpenAPI|09-readonly-get 及 openapi-mock|工作流与 Agent 各一次终态工具调用|
|主备追踪|10-execution-chain，任务 7a6d3fd3ce2a4b05a7e48c0e013563b8|两次 CALL_TIMEOUT，先 retry 后 error，主节点 degraded，备用和输出完成。浏览器另验往返|
|多角色|13-roles、14-cancel-roles|并发、顺序合并和取消通过。子角色没有并发工具权限|
|预测审批|03-07-review、prediction-analysis|归档、审批、图表、模拟投递与历史通过|
|改版与重绑|contract-history、plugin-details|21 版对照、重绑后复测及旧历史分场景通过|
|撤权|05-06-permissions、08 系列和 09-readonly-get|权限变更和跨范围访问阻断通过|
|取消释放|11-cancel、14-cancel-roles|取消与重试、并行退出均有记录，尚需高负载下反复取消|
|备份恢复|12-backup，含 3c6e1885898a47e6b346e4ed193b8984|四个独立任务全部结束后建档，验摘要和 SQLite integrity_check，四份报告与任务对应，恢复启动服务数为零|

## 限制和下一步

演练和浏览器回执来自不同任务。首轮缺少连续回执的场景四、五已在[追加验收](workbench-43-role-tools.md)中分别跑通。该批记录为 15 组，首轮为 14 组。[角色限额联验](workbench-43-role-limits.md)已将脚本扩展到 18 组。
