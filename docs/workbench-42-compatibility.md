# 42、51 · 插件升级兼容、确认恢复与回退

2026-12-15 · `codex/workbench-phase37` · 由 63e60ba 继续 · [开发交接](development-handoff.md)

## 已实现并验证

### 人工确认与重启

复现时，工作流停在确认节点，服务地址和配置不变，工具输入结构已变。原有恢复逻辑只核对配置，可能先消耗确认，随后才在工具执行时失败。现在提交确认前按回答选中的路径复用执行时的本地契约检查。拒绝路径不会为了检查而调用工具。

临时服务任务 `fbbc1003851941f2a9ff8833da404142` 共 17 个事件。未复核的变更返回 403，复核新契约但旧绑定不匹配返回 400。两次都保留待确认状态。恢复原契约并复核，在有效期内以同一请求标识重试返回 202，任务完成。重放返回 400。另测确认已持久化但工作进程尚未启动的窗口，若重启时工具契约已变，任务失败且不调用工具，已接受的确认不会重开。

### 逐版本判断与定位

此前详情能看到引用和授权，无法区分哪些版本需要重绑。服务详情和单工具查询现在按本地发现记录、复核、权限和保存的契约判断显式绑定，覆盖工具节点、显式检索和启用的 Agent 候选。当前保存版和启用的触发器所固定的版本分别显示。动态选择保留原说明。历史引用只读，当前版可定位、检查参数、重绑并保存。预检不访问服务，不返回绑定摘要或节点参数。

浏览器用合成的过期绑定和正常保存版验证提示，原任务 `cf443aada1e54112bcacdf58dc7c4e63`，重绑保存后任务 `18bee225c1cd42cb957bd7cc8b0880b8`。核对了撤销、重做、旧记录和再次校验。联测中一次定位后弹窗缺失，主动在手动校验未结束时发起后台校验，稳定复现同一超时。原因是后台请求递增了请求序号。修复后相同身份、图、模型和工具的重复后台请求跳过，过期错误也不会覆盖新结果。

### 声明式导出

旧版预览的原始设置不易区分格式变化与默认值。预览和文件写入现在共用默认值，提示格式、CSV 分隔符、UTF-8 BOM 和 JSON 缩进的实际变化。修改声明需重新预览，停用期间回退保留停用状态。用合成样本核对分号分隔与 BOM 写入，升级后旧文件未变，回退后同样输入生成的文件与原始文件逐字节一致。回退限上一份本地声明，MCP 契约恢复需要单独处理。

## 代码与接口

- 8e6812d 记录计划。45522c5 修改 `control/workflow_dependencies.py`、`workflow_tools.py`、`plugin_impact.py`，补充 `test_plugin_impact.py`、`test_workflow_dependencies.py` 与 `check_business_scenarios.py`。
- 67fc296 修改 `plugins/builtin/export.py`、`plugins/github.py`，扩展 `test_plugin_versions.py` 及重启用例。
- ddf1509 修改 `web/modules/plugin-board.js`、`desktop-workbench.js`、`web/plugin-details.js`、`workflow-links.js`，重建 `memory.js`，扩展 `browser_local_plugin.js`、`browser_plugin_details.js` 与 `run_workflow_browser.py`。
- [接口说明](control-api.md)记录 `GET /api/workflows/impact/mcp/{sid}` 的 `compatibility`、`POST /api/tasks/{id}/continue` 的错误和声明预览、应用的 `impact`。操作见[控制台](control-console.md)和[插件维护](plugin-development.md)。

## 验收与成本

- Python 3.11.15 和 3.13.6 各通过 348 项定向测试。追加用例后各复跑 109 项，其中 2 项新增，按完整测试名去重各 350 项。此次未重跑整个项目的全部测试。
- 19 组业务演练通过，共 70 份任务记录，含子任务和预期失败、取消分支。确认回执见 `.tmp/scenarios-kcs7_kza/19-contract-approval.json`。
- gstack /browse 最终 6 个场景通过，共 110 张截图。新弹窗覆盖 1600×1000、1366×768、390×844、375×812。视口模拟未覆盖手机真机。独立目录内打开 `.tmp/验收证据-插件升级.md` 可查看全部截图和回执。截图根目录为 `.tmp/workflow-browser/run-qj40xru_/`，桌面见 `plugin-details/upgrade-impact-1600x1000.png`，窄屏见 `local-plugin/export-impact-375x812.png` 与 `local-plugin/rollback-impact-375x812.png`。临时证据未纳入 Git。
- Ruff、编译、235 个脚本语法检查、18 个 CJS 测试文件、控制台构建与预算、结构目录、运行图、命名、仓库卫生和离线 wheel 安装通过。
- 对比 63e60ba 与 ddf1509，按 LF 换行计算未压缩资源，`memory.js` 增加 2454 字节，`plugin-details.js` 增加 260 字节，`workflow-links.js` 增加 317 字节，共 3031 字节。详情复用现有发现查询，人工确认增加本地契约核对。未单测延迟、峰值内存或高并发吞吐。

## 复测

按[交接文档](development-handoff.md)配置独立目录、解释器、临时目录、PYTHONPATH 和 gstack /browse。当前测试模块已包含追加的两项。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_plugins test_plugin_lifecycle test_plugin_versions test_plugin_impact test_workflow_dependencies test_workflow_contracts test_workflow_tool_contract test_workflow_tool_recovery test_workflow_agent_node test_workflow_revision_runs test_workflow_revision_impact test_workflow_mapping test_workflow_extended_nodes test_workflow_schedule test_workflow_browser_runner test_mode_isolation test_workflow_chat test_role_tools test_schema_planning test_workspace_backup -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case plugin-details --case local-plugin --case tool-directory --case tool-recovery --case tool-mapping --case contract-history
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
```

## 剩余范围

本轮仅验证隔离工作区、合成样本和本地服务。尚未覆盖所有插件类别的自动升级、跨插件依赖求解、外部服务兼容或长期压力测试。未连接生产数据、调用付费模型、发真实邮件、推送或部署。下一步按第 46 阶段补资料精确发布时间，核对指定时区边界、日期缺失与旧记录，再处理行业研究模板。
