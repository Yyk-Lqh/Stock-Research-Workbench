# 第 43 阶段续作 · 角色时限、调用额度和并发取消

2026-12-15 · 分支 `codex/workbench-phase37` · 接续 f68cf45 · [上轮工具分工](workbench-43-role-tools.md) · [控制台](control-console.md) · [接口](control-api.md)

## 实际问题与处理

原有委派共用子任务超时和任务总预算。一个角色的工具、重试和模型调用可能用完剩余额度，报告也看不到消耗来自哪个角色。原有取消测试主要覆盖单任务。

现在可在“设置 → 角色协作”给预测分析、风险分析、建议生成分别填写调用上限和执行时限。留空时沿用运行边界。设置页保留未修改的工具授权及知识域。新任务采用保存后的设置。报告的“协作与用量”逐项显示已调用次数、角色上限、时限和降级原因。旧报告没有这些数据时保留原有内容。

|规则|行为|
|---|---|
|调用额度|1–50 次，按角色和任务上限取小。工具尝试、模型尝试、对端发起与轮询都计数。同一次调用只向任务总账计一次费用。拒绝的预留不扣次数和费用。|
|时限|1–120 秒，从子任务启动开始，含取数、重试和模型响应。受统一子任务时限及父任务剩余时间约束。已超时的返回结果被丢弃。|
|工具分工|若角色上限仅一次则不能分派工具。剩余调用不足以完成补查与分析时不会继续取数。临时故障最多补试一次，受原有工具总额约束。|
|独立降级|超时标记 CHILD_TIMEOUT，角色耗尽标记 ROLE_CALL_LIMIT，共享预算耗尽标记 BUDGET_EXHAUSTED。其他角色仍受共享剩余额度约束。|
|取消|父任务取消后等待子任务结束。对端已返回异步任务编号时仍可进行一次有界清理。实际远端能否撤回已经执行的操作须由服务商确认。|

这是单个角色的消耗上限。系统不会为各角色预留独占额度，也未提供独立费用账户或可编程迭代循环。运行中的权限撤回仍按上轮的动态复核规则执行。

## 第 51 阶段联验

所有结果来自本机隔离服务和合成资料。旧 8767 服务未参与。

|场景|任务编号|实际结果|
|---|---|---|
|普通分析双角色|6ab7e755354a44b4a96b8cfbe2bca86c|预测 2/2 次，时限 8 秒。风险 2/3 次，时限 9 秒。四条事实进入汇总。|
|慢行情和正常财报|264046806b90491eb2f6fdd17a2c0cbc|行情延迟 3 秒，预测时限 2 秒，调用 1/2 次后超时。风险 2/3 次完成。核对实际模型请求，汇总只见两条财报事实。|
|角色限额耗尽|0c3b62360c48433f839b617b98fe6b34|预测工具和第一轮模型已用完两次额度，下一次模型预留被拒绝。其他角色和汇总继续。|
|补查时限|33aeb8c29d264c6791b707ac7fec8f8a|慢工具退出，未采用它的事实。|
|四个任务同时取消|9bb63591954a453eb937a2bab8052307 等四个任务|八次在途补查均释放，没有汇总或报告。第 5 个请求在并发满时被拒绝，释放后 5550c9c375a6429b9c2f1f6a7c7cba40 完成。|

浏览器 `finance-context-mcp` 执行 8 轮、12 次 MCP 调用。设置页覆盖越界校验、重绘、保存及清空后继承。授权、分工、角色用量和超时报告均覆盖 1600×1000、1366×768、390×844、375×812。窄屏为浏览器模拟。另有模型服务、模式隔离、记录恢复、预测 Agent、工具目录、普通工具、专家准备七项回归。共 75 张截图，含桌面和窄屏，见本机 `.tmp/验收证据-角色限额.md`。

## 第 52 阶段验证

|项目|结果|
|---|---|
|Python 3.11.15|313 项通过，用时 277.372 秒。补充与复测运行 69 次，含重复取消压力用例，共 315 个不同用例。|
|Python 3.13.6|313 项通过，用时 323.364 秒。补充与复测运行 69 次，同样为 315 个不同用例。|
|业务脚本|18 组通过，69 条任务记录，包含子任务和预期取消。|
|静态与安装|Ruff、Python 编译、资源预算、Schema、运行图、命名、仓库卫生、Git 空白检查、235 个 JavaScript 文件语法、18 组 CJS 和离线 wheel 安装通过。|

本轮运行针对角色和受影响流程的回归，未重跑整仓 discover。两个追加用例分别验证任务只剩一次额度时跳过无用补查、模型忽略取消后仍无法提交迟到事实。上轮全量测试跳过的 Windows 符号链接权限问题仍待具备条件的环境验证。

对比 f68cf45，按 Git LF 文本统计，memory.js 增加 2004 字节，app.js 增加 265 字节，tools.css 增加 149 字节，index.html 增加 217 字节。原有资源上限保持不变。本轮验证了超时控制和并发释放，未做长时负载或吞吐量比较。

## 文件与复测

- bd7e848 记录路线和验收条件。
- dc81a41 修改 control 下的 schemas.py、models.py、execution.py、orchestrator.py、role_tools.py，扩展 test_role_tools.py 与 check_business_scenarios.py。
- 01d6222 修改 web 下的 app.js、index.html、modules/role-tools.js、tools.css，重建 memory.js。扩展 browser_console_fixture.py、browser_finance_context_mcp.js 和 run_workflow_browser.py。

按[交接文档](development-handoff.md)准备独立目录内的解释器、PYTHONPATH、临时目录和 gstack /browse 路径。以下命令按当前代码运行，新增用例已在角色测试模块内。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_role_tools test_control test_a2a_knowledge test_workflow test_analysis_experts test_mode_isolation test_workflow_agent_node test_schema_planning test_workflow_browser_runner test_finance_tools test_plugin_impact test_workflow_tool_recovery test_prediction_analysis test_workflow_research test_workflow_stock test_workflow_tool_contract test_workflow_chat test_workspace_backup -v
    & $python -m unittest test_role_tools test_control.OrchestrationTests test_control.ConfigurationTests test_workflow_browser_runner test_a2a_knowledge test_role_tools.RoleToolTests.test_concurrent_cancellation_drains_all_workers_and_reopens_slots test_role_tools.RoleToolTests.test_concurrent_cancellation_drains_all_workers_and_reopens_slots -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case finance-context-mcp
& $p scripts/run_workflow_browser.py --browse $B --case model-services --case mode-isolation --case prediction-agent --case tool-directory --case standard-tools --case expert-preparation --case record-recovery
& $p scripts/check_installed_wheel.py --offline
```

## 后续

先验证插件升级时已保存流程和旧契约的兼容性，覆盖变更预检、拒绝不兼容调用、重绑、回退及历史回看。再推进资料精确发布时间和行业研究模板。八种研究角色、独立循环策略、真实设备和外部服务验证仍未完成。未启用真实数据或邮件，未推送、发布或部署。
