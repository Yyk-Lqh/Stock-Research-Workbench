# 47、51 · 行业研究与同业营收比较

2026-12-15 · `codex/workbench-phase37` · 基线 9ef7013 · [交接文档](development-handoff.md)

## 需求与实现

原有三股复盘依赖相邻日线，缺少行业归属、报表口径和来源，不能用来比较同业财务指标。工作区没有现成的可核验成分表。本轮以调用方提供的单版分类和报表样本为边界，练习数据全部标为合成。

在专业流程目录的「协同研究」下打开「行业研究 · 同业营收比较」，创建副本后即可运行。步骤与示例见[操作说明](professional-workflow.md)。模板读取目标代码、季度末、行业分类依据和样本表。节点根据目标记录确定行业与报表口径，逐行标明引用来源、原始行号或排除原因。同一行业、报告期和口径下，每家合格证券仅计一次。目标本身不参与同业统计。中位数与差值使用十进制计算，零值和负数有效。结果同时保留可读报告及结构化明细。

当期同一证券重复则排除全部重复行。目标不明确或不可用时停止比较。可比同业少于两家时保留已知资料并将统计值置空。表头缺失、分隔错误、列数或输入越界时运行失败并给出修正提示。历史按任务回看，修改副本不改写旧结果。无需模型、网络或投递权限。

## 变更

- a4ad3fa 记录计划与验收条件。
- 668a3e0 增加 `control/workflow_industry.py`，在 `workflow_values.py`、`workflow_templates.py` 注册节点与模板。扩展 `test_workflow_industry.py`、`test_workflow_library.py` 和 `scripts/check_business_scenarios.py`。
- c981554 更新 `web/modules/workflow-node-ui.js`、`web/workflow-templates.js` 和构建产物 `memory.js`。节点设置可绑定四个上游文本变量。扩展 `browser_workflow_library.js` 和 `scripts/run_workflow_browser.py`。
- [接口](control-api.md)沿用专业工作流目录、校验、创建、运行、历史查询。新模板标识为 `stock-industry-review`，节点类型为 `industry`，输出 `comparison` 和 `summary`，无数据库迁移。

## 业务回执

第 21 组演练见独立目录内 `.tmp/scenarios-iqm8gkl1/21-industry.json`。三次任务均完成，每次 17 个事件。另验证了跨身份拒绝、空值、零增长、负增长、混合口径、来源带逗号、制表符、重复行和失效绑定。

|任务 ID|输入|预期与实测|
|---|---|---|
|4ed2b70404234c369ce8e5ced42eb8a1|默认示例|目标 10%，同业 0%、8%，中位数 4%，差 6 个百分点，排除一条其他行业记录|
|2bfd210fb6d84b29abbfd2b019977a9d|目标改为表中没有的代码|提示找不到目标当期记录，差值为空|
|4b15fc32138b4387955e041a5b3feabd|保存新版本，更换目标|目标 0%，同业中位数 9%，差 −9 个百分点，回看首个任务仍为 6 个百分点|

## 验收与成本

- Python 3.11.15、3.13.6 各 167 项定向测试通过。21 组业务演练通过，含 74 份任务记录，覆盖预期失败和取消。未重跑全项目所有测试。
- gstack /browse 的目录、输入、版本、调度、模板库五个场景通过，共 49 张截图。浏览器副本 `1599a297ffe949c6bcb70962283b2dcf` 将 8% 改为 −6%，中位数 −3%，差值 13 个百分点。输入与输出分别覆盖 1600×1000、1366×768、390×844、375×812，检查弹窗宽度和内容可见性。移动端采用浏览器视口模拟。
- 独立目录内 `.tmp/验收证据-行业研究.md` 汇总截图、日志和回执。桌面与窄屏截图见 `.tmp/workflow-browser/run-teagtkbt/library/industry-report-1366x768.png` 和 `industry-report-375x812.png`。本地证据未纳入提交。
- Ruff、编译、235 个脚本语法、18 个 CJS 测试文件、资源预算、结构目录、运行图、命名、仓库卫生和离线 wheel 安装通过。按 LF 换行比较 9ef7013 和 c981554，未压缩 `memory.js` 增加 1197 字节，`workflow-templates.js` 增加 25 字节。新模板限制 16 行。未单测端到端延迟。

## 复测

按[交接说明](development-handoff.md)设置解释器、临时目录、PYTHONPATH 和 gstack /browse 路径。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_workflow_industry test_workflow_library test_workflow_chat test_workflow_revision_runs test_workflow_research test_workflow_nodes test_workflow_extended_nodes test_workflow_browser_runner test_workflow_contracts test_workflow_stock test_workflow_schedule test_mode_isolation test_workflow_tool_contract -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case library --case catalog --case input --case revisions --case schedule
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
```

## 边界和下一步

当前只比较用户提供的累计营收同比，未自动获取行业分类、校验公告原文或核实行业覆盖率。代码仅做格式检查。未连接真实行情、付费模型和生产数据，未配置正式调度或外发。下一步做每日市场复盘，先验证范围、日期、复权和缺失，再输出样本涨跌分布及来源。
