# 51 · 联合业务演练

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
