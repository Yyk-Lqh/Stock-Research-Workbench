# 46、51 · 资料时点与历史引用复核

2026-12-15 · `codex/workbench-phase37` · 基线 ba7a7c0 · [交接与环境](development-handoff.md)

## 发现与修复

命令行导入原本把发布时间、可用时间截为日期。同一资料先后有两个版本时，截止时刻比更正版早一微秒也会命中更正版。预测流程则为避免未来信息排除了整个当天，连已确切发布且可用的早版也无法引用。

现在上传可以同时保存两个带时区的时刻。精确检索按绝对时刻比较，只有发布时间不晚于可用时间且可用时间不晚于截止时间才可选。先按身份与时间排除不可读版本，再选择逻辑文档版本、构建主体索引、排序和截取。已迁移资料可沿用保留的历史时刻。旧的仅日期资料无法恢复已丢失的时分秒。

- 历史评价按指定时区计算截止日，未提供评价定义的专业历史流程使用 UTC。仅日期资料和仅标注日期的表格数据行须早于截止日。普通非历史任务保留当天日期资料。
- 命令行检索、引用复核以及主动指定 `cutoff_at` 的检索使用保守的日期边界。原先只传 `as_of` 的日级查询继续包含当天。
- 模型上下文、知识证据包和报告沿用同一时间窗口。报告复核会检查截止时刻与预测生成时间一致，并重新校验证据时间。文档详情分行展示发布和可用时刻，保留偏移。访问被拒后返回有权查看的文档会清除上一个文档的权限错误。

## 实现与接口

- 8dba015 记录方案。b60584d 修改 `private_knowledge/availability.py`、`service.py`、`knowledge_api.py`、`control/server.py`、`orchestrator.py`、`workflow_runtime.py`、`workflow_tools.py`、`agent_service/analysis.py` 和 `plugins/builtin/report.py`。重新生成 `operations/schema_catalog.json`，五处源码指纹变化，DDL 不变。测试涉及 `test_knowledge_api`、`test_knowledge_cutover`、`test_knowledge_search`、`test_forecast_tasks`、`test_private_knowledge` 和 `check_business_scenarios.py`。
- c2b87bf 修改 `web/modules/knowledge.js`，重建 `memory.js`，补充 `browser_console_fixture.py`、`browser_workflow_knowledge.js` 与 `run_workflow_browser.py`。链接重载测试保留原始文档地址，避免在恢复期间重新导航。
- [接口](control-api.md)新增上传元数据 `published_at` 和 `available_at`，搜索、问答、RAG 可选 `cutoff_at`。[命令行](知识库与报告.md)和[知识库说明](private-knowledge.md)记录精度与兼容规则。

## 本机验收

- Python 3.11.15 和 3.13.6 各 276 项定向测试通过，结构目录和浏览器脚本等各复核 73 项。按完整名称去重各 314 项，包含同日更正、偏移跨日、微秒临界、迁移、撤销、缺时间、错误参数、引用篡改和未命中时不调用模型。未重跑项目全部测试。
- 20 组业务演练通过，含 71 份任务记录。`.tmp/scenarios-o4vdd07g/20-knowledge-cutoff.json` 记录合成任务 `knowledge-cutoff` 的 24 个事件。截止时刻为 `2026-12-15T23:10:50.950814+08:00`。当时可用的 `early.txt` 进入检索、模拟模型和报告。晚一微秒的 `late.txt` 及仅标当天日期的 `unknown.txt` 均被排除。
- gstack /browse 的多库、单库、专家准备三个场景通过，29 张截图。`.tmp/workflow-browser/run-9f58u4uh/knowledge-multi/` 下的 `citation-document-1600x1000.png`、`citation-document-1366x768.png`、`citation-document-390x844.png`、`citation-document-375x812.png` 记录详情时间可见、无遮挡的结果。本机可打开 `.tmp/验收证据-资料时点.md` 查看截图、回执和日志。临时证据未提交。
- Ruff、编译、235 个脚本语法、18 个 CJS 测试文件、构建预算、结构目录、运行图、仓库卫生、命名和离线 wheel 安装通过。按 LF 计算，`memory.js` 未压缩增加 551 字节。检索复用已有版本遍历，带精确时间的候选增加时间解析，未单独测量大库延迟。

## 复测

按交接配置独立目录、解释器、PYTHONPATH、临时目录和 gstack /browse。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_a2a_knowledge test_knowledge_alias test_knowledge_anchor test_knowledge_api test_knowledge_cutover test_knowledge_eval test_knowledge_import test_knowledge_publication test_knowledge_queue test_knowledge_search test_knowledge_sources test_knowledge_vector_publish test_private_knowledge test_report test_forecast_tasks test_analysis_experts test_backend_fixes test_workflow_tool_contract test_workflow_extended_nodes test_mode_isolation test_workflow test_workflow_research test_workflow_browser_runner -v
    & $python -m unittest test_schema_planning test_workflow_browser_runner test_knowledge_cutover test_knowledge_search -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case knowledge-multi --case knowledge-single --case expert-preparation
& $p scripts/build_schema_catalog.py --check
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
```

## 限制与下一步

时间来自上传方，未独立核验发布平台。普通文件上传界面仍使用日期，精确时间可通过命令行或上传 API 提交。视口模拟未覆盖手机真机。此次未使用生产数据、外部服务或付费模型，未发送真实邮件或部署。下一步做行业研究模板，验证同业筛选、指标口径、缺失值和引用重放。
