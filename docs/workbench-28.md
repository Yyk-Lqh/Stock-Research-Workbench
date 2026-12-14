# 第 28 阶段 · 日历导入、契约核对与并发恢复

2026-12-14 · `codex/workbench-1214` · 基线 `88f6ae8` · [第 27 阶段](workbench-27.md)

## 如何使用

在完整预测分析副本打开「运行流程 → 设置复盘口径」，启用评价归档并选择交易日。使用 UTF-8 文件，最大 64 KiB。单列 CSV 或 TXT 可带 `date` 或「日期」表头，每行一个日期，先在表单填写来源。JSON 使用如下结构。

```json
{"source":"测试日历","sessions":["2026-12-15","2026-12-16"]}
```

选择文件后先预览。检查来源和日期，点「填入日历」，再点「应用到输入」。文件只在浏览器读取。应用时后端校验预测及评价定义。周期为 1 至 365，日期数等于周期，首日须晚于声明时区的生成日，日期严格递增，最后一日等于目标日。日历需自行核对交易所休市安排。复盘口径摘要展示生成、目标、基准可用时间及各自时区偏移、指标、单位、平盘阈值、来源和日期范围。

在专业画布查看「流程校验 → 工具引用预览」。明确绑定按节点和工具对比保存版、画布及含待提交参数的版本。当前工作区只显示已获授权、已选择且有有效锁定值的工具指纹。比较完整的 64 位十六进制值，显示缩写，同前缀冲突另编号。定位只选中节点，已删除节点没有定位入口。依赖受阻时仍须核实角色权限、服务状态和本轮选择。

## 问题与结果

| 编号 | 所属模块 | 问题描述 | 复现步骤 | 影响范围 | 根因 | 修复方案 | 验收标准 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
|28.1|预测|日期需手抄，跨日不直观|输入跨时区目标和交易日|复盘输入|缺少日历解析和本地时钟|引入有来源的预览与摘要|闰日、无效日期、夏令时、取消与旧读取均受控|通过|
|28.2|移动端|缩窄后确认按钮滑出可见区|桌面导入后切换手机尺寸|日历确认|滚动位置未随布局调整|聚焦并重新滚动|十种尺寸检查按钮中心命中|通过|
|28.3|画布|同名工具变更难辨|打开旧指纹草稿或停用服务|运行前检查|只比较绑定名称|按权限补充当前指纹，区分依赖受阻和契约变化|失配阻止运行，定位不改草稿，撤权不返回指纹|通过|
|28.4|备份|并发提交和恢复缺少联合证据|四个独立会话提交预测，同时读历史和预演备份|工作区一致性|历史、备份原先独立验证|实际 HTTP 提交，暂停执行，验证拒绝后放行并停服恢复|没有半成品，校验摘要一致，恢复后四个任务和四条报告事件一一对应|通过|
|28.5|性能|重开和写入时延混杂|重复测量历史首页|基准解释|旧基准在同一进程重开 Store|分离子进程启动、初始化和读取，交替执行持写和普通读取|所有查询与已提交快照一致|通过|

## 代码、接口与 Git

- `849434f` 修改 `prediction-basis.js`、`desktop-workbench.js`，新增 `prediction-calendar.js` 及 `prediction-basis.css`。更新 `tools.css`、`index.html`、`server.py`、`build_console.py` 和生成的 `memory.js`。新增 `test_prediction_calendar.cjs`，更新 `browser_prediction_analysis.js`、`run_workflow_browser.py`。沿用 `POST /api/workflows/predictions/validate`。
- `d0c1d38` 更新 `workflow_dependencies.py`、`workflow_tools.py`、`workflow-binding-preview.js`、画布、打包结果、浏览器运行器、`browser_plugin_details.js`、`test_workflow_dependencies.py` 和 `test_workflow_binding_preview.cjs`。`POST /api/workflows/validate` 在 `include_dependencies=true` 时可返回 `dependencies[].current_contract`。不主动发现或调用远端工具。未锁定的旧图保持原响应结构。
- `db2a41b` 更新 `test_workspace_backup.py` 和 `benchmark_tool_history.py`。保留单会话在途限制与静止备份约束。运行中不生成备份，停服后重新预演、加密、验证并还原至新目录，不启动服务。未改数据库结构。
- 均在独立克隆本地提交。未操作原工作目录的业务文件、8767 服务、远程分支、正式邮件或付费模型。

## 验收与运行回执

- Python 3.11.15 和 3.13.6 各通过 99 项定向回归，覆盖预测与复核、工作流依赖和工具契约、浏览器运行器、插件影响、调用历史、备份和并发冷加载。两版运行相同用例，未重跑全仓 Python 测试。
- Ruff、编译、227 个 JS 系列文件语法、16 个 Node 测试脚本、构建与资源预算、数据库目录、运行图、命名、仓库卫生及离线 wheel 0.6.0 安装验证均通过。
- gstack `/browse` 两批共 8 个场景、163 个 PNG。`.tmp/workflow-browser/run-n3xseenb` 覆盖预测、插件详情、工具目录、资源观测。`run-2qkd4vzv` 覆盖预测面板、Agent、复核和工具字段。预测测试覆盖 375×812、390×844、768×1024、1024×768、1280×800、1366×768、1440×900、1600×1000、1920×1080、2560×1440。移动端为浏览器模拟。截图见本机 `.tmp/验收证据-28.md`，不提交运行数据。
- 预测任务 `d0d766e8a1aa40409deefe045a477552` 经修正后进入人工复核，退回修改，保留合成报告且没有发送邮件。重新选用已有预测未继承日历、收件人或授权。另有 `.tmp/scenarios-ute2g0yl` 的 8 组本地业务验收通过，记录 115 次请求、17 个完成任务、397 条事件。
- 首次验收曾出现缩窄后确认按钮不可达。旧契约验收曾在未打开画布时尝试定位，现显式切换到画布。并发演练首次在同一会话收到 BUSY，改用四个独立流程副本，保留原保护逻辑。

## 性能与边界

浏览器一次观测为 47 个资源、16 个 API 请求，脚本 3150198 字节，样式 363494 字节。较上一阶段增加一个样式资源、9968 字节脚本及 962 字节样式，API 请求数相同。当前加载 414 毫秒，历史 24 毫秒，画布 40 毫秒。单次观测无法推出长期趋势。

`.tmp/results/writer28.json` 使用 3000 个合成任务和 60000 条事件。每项 20 次，单位毫秒。新进程总时间含进程启动和结果回传。未清理系统文件缓存，持写使用 BEGIN IMMEDIATE 并回滚未提交删除，未模拟长期独占锁。

|计时范围|中位数|P95|
|---|---:|---:|
|新进程至取得首页|1379.26|1763.39|
|进程内初始化 Store|6.93|10.92|
|新进程首次查询|4.76|6.98|
|同进程重复读|3.85|4.54|
|持有未提交写事务时读|4.12|5.34|

## 复现及后续

```powershell
.venv/Scripts/python scripts/benchmark_tool_history.py --writer-probe
.venv/Scripts/python -m unittest discover -s tests -p test_workspace_backup.py -v
node tests/test_prediction_calendar.cjs
node tests/test_workflow_binding_preview.cjs
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B --case prediction-analysis --case plugin-details --case tool-directory --case metrics
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B --case agent --case tool-fields --case prediction-panels --case prediction-review
.venv/Scripts/python scripts/check_business_scenarios.py
.venv/Scripts/python scripts/check_installed_wheel.py --offline
```

下一步检查同名工具重新绑定、参数与下游兼容、撤销和再次校验。日历来源的真实性、实际手机触控、真实外部服务与生产恢复仍待对应环境验证。
