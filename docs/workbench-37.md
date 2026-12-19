# 37 · 从失败调用追踪到备用节点

**2026-12-19 补充**　从子流程的每轮运行追到重试、默认出口和恢复分支，参见[原版本回放](workbench-round2-workflows.md#从异常运行查回原版本)。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · e8b977d、59a1f45、356a5c3、033deab · [交接与复现](development-handoff.md)

## 如何使用

专业模式 → 工具中心 → 调用记录。筛选某个任务，打开一条属于保存版本的调用，查看「历史调用节点」。展开时间线可在同一节点切换尝试。上下游有记录时，可跳到对方最近一次可见调用。「全流程执行记录」可定位其他有调用的节点。顺序表示首次步骤事件，不能证明因果关系。

「返回上一节点」保留前一个节点选中的尝试、展开状态和滚动位置，最多保存 40 层。「恢复原调用」直接回到最初的尝试。同节点选择不发请求。跨节点和返回均重新读取并校验，失败可重试。关闭或切换上下文后丢弃迟到的响应。历史窗口不加载编辑器，不替换当前草稿。

## 实现与验收

旧窗口只能查看相邻节点的状态。多路径汇合时，静态图无法说明实际来源。workflow_values.py 在开始时保存 active_parents。workflow_revision_runs.py 和 workflow_run_trace.py 先核对工作区、身份、专业模式、流程、保存版与任务，再按节点 ID 聚合终态事件。[接口](control-api.md)增加 trace。workflow-call-location.js 展示当前节点、原始编号和相关证据。旧事件没有来源时仅展示静态关系。调用、参数读取和步骤状态各自独立，不根据连线、同名或事件先后来推断。工具值、HTTP 目标、模型返回和任意事件正文不投影。

|场景|实际检查与依据|
|---|---|
|1–5 主备分流|test_workflow_tool_recovery 验证首次成功跳过备用、重试成功、重试耗尽切换、空结果等待补充和备用也失败。失败后未到达的输出没有完成证据|
|6–7 Agent 与重名|test_workflow_agent_node 连续两轮、两次工具调用、三次模型请求、24 个合成 Token、零次重试。test_workflow_tool_contract 两个 read 标签共享同一绑定，分别定位 2 次和 1 次调用|
|8–9 汇合与旧记录|test_workflow_revision_runs 验证命中 quote、跳过 filing、删除来源后返回未知，test_workflow_call_timeline 验证缺次、重新编号、无相邻回执和 HTTP 脱敏|
|10–11 隔离与版本|切换身份、模式、任务、版本和删除流程，拒绝越界查询。新版保存后可回看原版，原任务及事件表保持一致|
|12–13 草稿与竞态|run-jurl6ur6/contract-history，任务 f0c7cc54b2d44f7b8ad34eeb0393ac1c，事件 8。21 个版本，核对分页、重试、关闭、迟到响应及未保存草稿|
|14 窄屏返回|run-51uo33td/tool-recovery，10 个尺寸查按钮命中，375×812 实际往返并断言滚动恢复误差小于 2 像素|

上述五个领域测试模块和浏览器运行器测试共 57 项，结果见[交接中的批次](development-handoff.md)。浏览器任务 410df332b5e14d4d90840e4bda03a533，主调用 48、51 失败，备用 60 完成。含来回定位共 7 次历史读取。任务 d2466ba86afc4b7fb5a0aee6cc2b1490 在 72 失败后 75 成功，1 次读取。截图位于 .tmp/workflow-browser/run-51uo33td/tool-recovery/ 下的 call-chain-1366x768.png 与 call-chain-375x812.png。见[性能](workbench-50.md)。

旧版不回填缺失来源。同节点窗口仍为中心前后各 20 条，节点摘要不能说明每次尝试读取了哪个参数。下一步见[运行调试](workbench-38.md)。
