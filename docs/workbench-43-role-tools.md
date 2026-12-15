# 43、51、52 追加验收 · 单轮角色补查与主备恢复报告

2026-12-15 · 本地分支 `codex/workbench-phase37` · 接续 a8c73f5 · [操作说明](control-console.md) · [接口](control-api.md) · [交接](development-handoff.md)

## 43 · 已实现并验证的角色分工

原流程在主任务中先取完资料，子角色只能看同一组事实。单次准入无法覆盖工具发现和响应期间的权限变化。现在把指定绑定从主任务预取列表中移除，由主任务在对应角色的时间和全局调用限额内代查。基础预测和原有事实仍可共享，只有分工带来的新增事实按角色隔离。角色只得到已校验的事实，不能取得密钥或自行发起任意调用。

在设置中先给主 Agent 授权，再为本机角色勾选子集。通用分析的“本轮工具”可逐项选择分工。设置授权只定义可选范围，每轮仍需指定。任务记录与报告标注分工，真实派发次数单独记录。API 在普通任务请求中增加可选 `role_tools`，没有新增路由、表或迁移。服务契约、安装身份、角色权限、模型版本及共享预算均会复核。取消时等待并发任务退出。单角色失败可降级，冲突事实阻断报告。

9 项角色测试覆盖双角色同时到达异步屏障、范围隔离、越权拒绝、取消、瞬时故障重试、共享预算、契约和模型漂移、重复证据以及发现、返回和汇总期间撤权。并发性由同步屏障验证。浏览器另用回环 HTTP MCP 和本机测试模型核对实际调用和输入。

## 51 · 两条连续业务路径

|场景|本机任务|核对结果|
|---|---|---|
|五 · 角色补查到报告|790345a98af247679bc88922cf4284ee|两项只读工具各派发一次。主模型规划时无新增事实，预测与风险各收到两条独立事实，分别引用收盘价和营收。汇总时收到四条，报告显示两项归属。共七轮任务、十次 MCP 调用，逐轮核对标的和截止时间。|
|五 · 共享预算|6e69c2318cf346ab8e599a163b97ebb5|进程内演练含三个子任务、两项分派及七次调用。第三个角色没有收到兄弟角色补查的事实。|
|四 · 主备报告与历史|eab0811f2b5946c8ad39725265cc509a|主工具调用 57、60 均失败，备用仅调用一次。模板从备用事实取值，答复与结构化归档一致，包含 mcp-close 和 mock。历史跨节点定位后返回原尝试，重读报告未改变。|
|四 · 重试成功|2e432fd6bb064695b1837a2d1985a7d9|调用 88、91，第二次成功，跳过备用，无备用答复。空结果另走空分支。|
|四 · 人工复核|3f27b97d1d774645a63254283c945657|两次主调用、一次备用调用。保留一份带引用草稿，复核后追加意见。重复继续请求返回 400，未产生额外取数。|

首轮恢复演练只检查原始对象。画布会把旧版文本输出转换为 JSON 字段，本次演练显式使用模板、答复和命名输出节点。同一条已保存运行核对报告值、尝试顺序和历史回看。截图来自交互运行，人工复核是独立 API 演练。没有替换用户已保存的工作流，也没有新增内置主备模板。

## 52 · 回归与开销

|检查|结果|
|---|---|
|Python 3.11.15 / 3.13.6 全量|各运行 1386 项，各通过 1384 项，分别耗时 807.349 秒和 957.934 秒。当前 Windows 账户无符号链接权限，test_diagnostics 和 test_forecast_evaluation 各跳过一项。|
|最终专项回归|界面和恢复用例调整后各通过 95 项，已包含 9 项角色测试。与全量有重叠。|
|gstack /browse|11 个场景、107 张 PNG。授权、分工、报告在 1600×1000、1366×768、390×844、375×812 检查控件和回执可见性。跨节点回看覆盖十种尺寸。手机为浏览器模拟。|
|业务脚本|15 组通过，共记录 41 条任务，包含子任务、预期失败及取消。|
|构建|Ruff、编译、资源预算、Schema、运行图、235 个 JavaScript 文件语法和 18 组 CJS 通过。0.6.0 wheel 在临时环境离线安装验证通过。|

对比 a8c73f5，按 Git 中 LF 文本计，memory.js 增加 5606 字节，app.js 增加 37 字节，tools.css 增加 295 字节。style.css 不变，原资源上限未调高。未按相同负载比较角色分派前后耗时，不能据此推断延迟改善。

### 复测与证据

在独立克隆中按[交接](development-handoff.md)设置 `$p`、`$B`、PYTHONPATH 和临时目录，然后执行以下命令。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest discover -s tests -v
    & $python -m unittest test_role_tools test_control.ConfigurationTests test_control.ConsoleAPITests test_control.OrchestrationTests test_workflow_tool_recovery test_workflow_browser_runner test_finance_tools -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case finance-context-mcp --case tool-recovery
& $p scripts/run_workflow_browser.py --browse $B --case tool-directory --case tool-input-preview --case standard-tools --case market-context --case model-services --case mode-isolation --case plugin-details --case expert-preparation --case metrics
& $p scripts/check_installed_wheel.py --offline
```

本机索引 `.tmp/验收证据-角色协作.md` 链接截图、业务回执和日志。业务目录 `.tmp/scenarios-ixkb31kp`。浏览器证据在 `.tmp/workflow-browser` 下的 run-bhxab5er/finance-context-mcp、run-55f3gr89/tool-recovery、run-2lrwf18g。仅统计这些目录内 11 个通过的场景。原始运行数据不提交。

### 提交和限制

- fee9785 记录增量计划。b62b0bd 修改 control 下的 orchestrator.py、role_tools.py、analysis_tools.py、store.py、目录指纹和 test_role_tools.py。
- b37d5d6 修改 web 下的 app.js、index.html、tools.css、role-tools.js、composer-controls.js、desktop-records.js、desktop-report.js，重建 memory.js，更新构建和浏览器测试。
- dee5d81 修改 check_business_scenarios.py、run_workflow_browser.py、browser_finance_context_mcp.js、browser_tool_recovery.js 和 test_workflow_tool_recovery.py。
- 仍限三个本机叶子角色，每个角色每轮一项只读工具。未实施八类独立角色、分角色迭代预算和超时，未开放外部 A2A 工具授权。后续[角色限额验收](workbench-43-role-limits.md)已覆盖单角色时限、调用次数、慢响应和同时取消，仍无可编程角色循环。
- 所有事实为合成数据。没有使用付费模型、生产数据或真实邮件。真实设备、外部服务与符号链接权限环境仍待验证。远端写入、发布和部署须另行授权。
