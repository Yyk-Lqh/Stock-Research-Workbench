# 47、51 · 每日市场复盘

2026-12-16 · `codex/workbench-phase37` · 基线 d926b28 · [交接文档](development-handoff.md)

## 问题与解决办法

原有行情工具按证券返回日线，仅从返回行无法发现遗漏的证券。已有三股模板也无法核对任意清单。新增模板将预期清单和报价分开输入。若只复制有报价的证券作为清单，缺报数就会失去意义。

在专业模式的「流程目录」中选择「行情分析」下的「每日市场复盘」，点击「创建并打开」后运行。模板预置可替换的合成数据，无需模型、外部工具或投递权限。参见[可粘贴示例与操作](professional-workflow.md)。

- 清单和行情各限 16 只或 16 行。每只证券只归入有效、缺报、排除中的一类。报价重复则排除该证券并保留全部行。日期或复权不匹配、价格无效、缺少来源时也会记录原因。清单外及无效代码另按行数计。
- 按两日原价判断方向，再将百分数保留四位小数。涨幅极小时仍能辨别方向。无有效样本时不显示涨跌分布，统计对象为空值。表头、列数、清单或日期错误等会使运行失败，并提示如何修正。
- 报告提供分布条、家数、每只的两日收盘和来源。展开原始数据可核对行号与排除记录。流程节点可以绑定上游输入，根据覆盖状态或数量配置条件分支。

## 代码与接口

|本地提交|改动|
|---|---|
|09badc1|在 development-roadmap.md 记录范围与验收条件|
|9d0c85b|新增 control/workflow_breadth.py。行业研究与每日复盘共用 workflow_samples.py 解析表格，调整 workflow_industry.py、workflow_templates.py 和 workflow_values.py。补充 test_workflow_breadth.py、test_workflow_library.py 和 scripts/check_business_scenarios.py|
|8cbb896|更新 web/modules/workflow-chat.js、workflow-node-ui.js、web/workflow-templates.js、workflow-templates.css 与构建产物 memory.js。扩展 browser_workflow_library.js、browser_workflow_catalog_consistency.js 和 scripts/run_workflow_browser.py|

[控制接口](control-api.md)沿用专业工作流目录、创建、运行和任务回看，无新增路由及数据库迁移。新模板 `stock-daily-review` 包含 `market_breadth` 节点，提供 `value`、`status`、`valid_count`、`missing_count` 和 `excluded_count`。模板输出 `summary` 文本和 `breadth` 对象。

## 业务回执

独立目录内 `.tmp/scenarios-eklkgbxd/22-daily-review.json` 记录四次完成的任务，每次 17 个事件。修改副本后回看原任务不触发重算，跨身份访问被拒绝。

|任务 ID|输入|实际输出|
|---|---|---|
|30d58bd2090644aba39d2a993b1c3ba0|预置五只|有效三只，分别上涨 5%、持平、下跌 2%。600004.SH 口径不符，000005.SZ 缺报|
|6397cfb8e6bd4aa1a5a80be31ddedf04|清单只保留前三只|三只全部有效，清单外一行|
|a90f667f6c804980bc1430342bb1b181|只改变复盘日期|无可比收盘价，counts 为 null|
|a95b728d0000406abecddc561ae310ae|保存新版，引用四个独立输出|partial，有效 3、缺报 1、排除 1|

## 本机验收

- Python 3.11.15 和 3.13.6 各通过 176 个定向测试，分别耗时 542.624 秒和 646.963 秒。共 14 个测试模块，未重跑全项目。22 组隔离业务演练通过，含 78 条任务记录，涵盖子任务、预期失败和取消。
- gstack /browse 验证模板库、默认模板、输入、版本、调度和节点目录，6 个场景最终通过。首次目录测试在输入节点后依次加入 24 种可选节点，超过单流程 24 节点上限。测试改为先确认达到上限时禁止插入，再撤销一个节点并继续。复测命中一次上限，保留生产限制。
- 浏览器副本 `c140428b5b254a19bf303c97532a49d6` 使用制表符粘贴，将 10.50 改为 10.70，核对涨幅为 7%。输入和报告各检查 1600×1000、1366×768、390×844、375×812，确认主要内容可见且无水平溢出。窄屏采用浏览器模拟。
- 本机 `.tmp/验收证据-每日复盘.md` 汇总 68 张通过场景截图、回执和日志。桌面与窄屏截图为 `.tmp/workflow-browser/run-sicuzg_x/library/daily-report-1366x768.png` 和同目录的 `daily-report-375x812.png`。节点目录复测见 `run-nrau0_dr/catalog/result.json`。本地证据不提交。
- Ruff、编译、235 个 JavaScript 语法检查、18 组 CJS、构建一致性、静态资源预算、结构目录、运行图、命名、仓库卫生和 0.6.0 离线 wheel 安装通过。

## 性能

对比 d926b28 与 8cbb896，LF 换行、未压缩的 memory.js、workflow-templates.js、workflow-templates.css 分别增加 3076、22、378 字节，合计 3476 字节。

Windows x64，Python 3.11.15。对全部有效的合成行执行 `review`，构造输入后每档预热 100 次，单独计时 2000 次。P95 取排序后第 1900 个值。同期另有回归测试运行。该节点首次测量，未测接口或端到端延迟。脚本和原始统计见本机 `.tmp/daily-latency.py`、`.tmp/daily-latency.log`。

|证券数|中位数，毫秒|P95，毫秒|
|---|---|---|
|1|0.0333|0.1037|
|4|0.0736|0.3348|
|8|0.1116|0.4197|
|16|0.1976|0.6838|

## 复测

按[交接说明](development-handoff.md)设置解释器、临时目录、PYTHONPATH 和 gstack /browse 路径。

```powershell
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest test_workflow_breadth test_workflow_industry test_workflow_library test_workflow_chat test_workflow_revision_runs test_workflow_research test_workflow_nodes test_workflow_extended_nodes test_workflow_browser_runner test_workflow_contracts test_workflow_stock test_workflow_schedule test_mode_isolation test_workflow_tool_contract -v
}
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case library --case catalog --case input --case revisions --case schedule --case default-templates
& $p scripts/build_console.py --check --check-budget
& $p scripts/check_installed_wheel.py --offline
```

## 边界与下一步

已验证调用方提供的样本。尚未自动取全市场成分与日线。仅检查日期先后、周末和上海时间 15 时界限，未核验节假日、停牌、相邻交易日及来源真实性。真机和真实数据验证待补。未接入生产环境、创建正式调度或外发。

下一步推进第 48 阶段普通模式自选股。先核对已存在的关注记忆与用户隔离规则，再实现手动增删、重启后恢复、版本冲突提示和研究标的预填。选中标的不自动调用工具或运行流程。
