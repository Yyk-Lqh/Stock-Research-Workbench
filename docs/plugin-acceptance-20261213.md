# 插件系统、工具中心与专业工作流联合验收

2026-12-13，Windows 本机独立检出。基线为 `bcf2734494eda1b2f3611ff4114261a1fe12cda6`，分支 `codex/plugin-workflow-20261212`。本轮改动留在工作目录和补丁中，未提交、推送、合并或部署。未使用真实账户、付费模型、正式邮件或公网回调。

> 本文保留第一阶段的验收记录。后续已在预测邮件节点内实现可选人工复核，详见[第二阶段验收与用法](prediction-review-20261213.md)。

## 结论与核查入口

本地验证覆盖工具发现、权限、参数映射、工作流调试与执行、结果消费、历史及撤权。全量 Python 一轮共 1,215 项，1,213 项通过，两项因符号链接权限跳过。随后加入组合测试并补查最终改动，62 项通过。浏览器按用例名去重，53 项均有通过记录。分批用例有重叠，不能将各轮相加。外部服务的可用性、收益和模型结论质量不在这些数据的证明范围内。

- [Dify 中文文档逐篇对照](plugin-dify-20261212.md)记录 44 页实际访问的链接、配置、机制和适用性。通过 gstack /browse 展开导航、获取正文并核对设计和代码示例。没有运行这些外部示例，也未逐行验证所有文档代码。
- [编码前的审计与计划](plugin-audit-20261212.md)含基线、功能对照、问题、节点适用矩阵和优先级，末尾补充实施后复核。采用一个来源提供多个工具、输入分型、显式输出、策略与权限分开、历史保留版本等机制。
- [开发与接入指南](plugin-development.md)包含实际请求、节点配置、最小工具、异常恢复及维护方法。[专业模式说明](professional-workflow.md)另列各节点的实际输入输出。
- 原工作区的本地分支 `codex/account-pages-full-width`落后核对时的 GitHub main 265 个提交，已有 215 个已修改、120 个未跟踪文件。使用 `.tmp/plugin-20261212` 独立检出。交付前复查原目录计数一致，暂存仍为空。未把用户配置、数据库和旧构建复制进来。
- 交付包内 `files.txt` 是改动文件清单，`browser.json` 列明每项所用批次和最终状态。`evidence/` 下有资源指纹、合成回执、截图、测试摘要。原始日志仅存于检出下的 `.tmp`。无浏览器会话、授权令牌、服务密钥或官方原文打包。

## 六批改动与验收对应

|批次|之前的问题|本轮实现与关键文件|检查|
|---|---|---|---|
|1 注册与许可|非法清单可能产生类型异常，重复名称可能覆盖，发现到调用之间权限会变化|`plugins/{contract,doctor,github}.py` 增强校验、声明来源与适用节点。`control/{analysis_tools,mcp_layer,orchestrator}.py` 拒绝重名，实时检查授权与契约，校验返回结构|`test_plugin_lifecycle`、`test_plugins`、`test_control`、工具加载与撤权|
|2 目录|只能依靠标签和名称，安装与可用性容易混淆|`web/index.html`、`modules/{tool-directory,tools-center,desktop-workbench}.js` 和样式增加模式、来源、状态、节点筛选，适用目标、详情与近期活动。支持重新发现、空结果与错误重试|`tool-directory`、`standard-tools`、`tool-runtime`、`mode-isolation`|
|3 专业画布|通用工具需先拼好整个对象，下游字段没有独立端口|`workflow_tool_fields.py`、`workflow_{tools,values,wiring,chat}.py`、`workflow.py`、工作流编辑脚本和构建产物。支持固定值、上游路径、模板、类型输出、单步和整图。草稿也检查疑似凭据|`tool-fields`、`test_workflow_tool_contract`、`test_price_tool_example`|
|4 Agent|顺序和动态调用的脱敏、预算与日志标准不同|`workflow_agent.py` 与执行链核对整轮别名、工具授权、模型范围和剩余额度，保存顺序、轮次、耗时、状态和字段名。保留最终回答额度，原生批次按调用 ID 回传|`test_workflow_agent_node`、`agent`、`prediction-agent`|
|5 业务与扩展|预测检查结果只可回看，缺少可独立接入的多工具例子|`workflow_runtime.py` 等支持检查状态分支。`examples/price_tools.py` 复用既有金融算法。行情、私库、文档、图表、报告、邮件分别沿现有接口运行|股票问答、综合研究、预测串联与模拟投递|
|6 维护与证据|资源版本和分批测试不易追溯|`scripts/build_console.py`、`scripts/run_workflow_browser.py`、测试与中文文档。资源单列预算，浏览器检查六项资源，修正合成资料时间条件|全量、增量、Node、Ruff、源码同步、离线 wheel、浏览器记录|

## 接口和兼容性

|入口|变化及兼容方式|
|---|---|
|`GET /api/plugins`|内置插件和声明式导出条目补充版本、来源、权限、适用节点。五类契约、12 个内置实现。只有适配的图表与 HTML 报告渲染器能从这里直接选择预测节点|
|`POST /api/mcp/{id}/test`|保留原发现结果结构与复核令牌，展示时过滤敏感示例和元数据。校验使用原始结构。复核对象改变时撤销旧签名|
|`GET /api/workflows/tools/mcp`|保留 `bindings`、`agent_tools`。新增 `definitions`，提供来源、可用性、原因、输入输出摘要及契约。目录不主动连接外部服务|
|`GET /api/memory/tools/{binding}/history`|新增。按当前身份和模式取最近 100 个任务中的最多 12 条终态工具事件，只含任务、时间、步骤、状态、耗时。示例任务在专业身份下有一条 completed，换模式或身份后为空|
|专业工作流保存、预检、调试、运行|继续使用 v2 图。新增可选 `arguments`、`outputs`、`contracts`、`timeout`、`retry`、`on_error`。旧 `source` 整对象仍有效。显式选择工具时保留服务和契约摘要，动态继承按当前权限解析|
|普通分析|个人安装、主角色权限与当轮选择独立。保留省略、空数组和指定子集语义。旧记录读取不触发调用，重跑需当前授权|

旧服务若没有发现记录，第一次在线核对时保存其摘要，无法还原从未记录过的历史契约。没有强制迁移数据库。若需回退程序，应先保留新流程及历史，用独立基线启动验证。旧代码可能无法编辑新增字段，不要用旧代码覆盖新版定义。

## 六个业务场景

1. **股票行情分析**。`stock-qa`、`stock-research`、`tool-fields` 及 `test_workflow_research` 覆盖证券代码、行情、历史序列、提取、Agent 和图表。实际画布输入 `600519.SH`，合成来源返回 2025-11-25 的 1480.5 和 11-26 的 1490。逐项配置保留布尔假，命名 `close` 的路径为 `["closes",1,1]`，下游实际输出 `{"price":1490}`。图表另在打开绘图的研究流程验证。
2. **多工具研究**。`ResearchPriceTests.test_research_with_two_real_read_tools` 将综合研究模板另存为个人流程。行情与模型决策由受控夹具提供，知识库真实入库和检索 `sample.txt`，读取文件、截取片段、汇总证据。ReAct 连续选择两个已授权本地 stdio 工具。最后一次模型请求包含资料片段、回撤 25% 和均线 103，事件顺序匹配，SVG 含标的。确认时选跳过，未投递。模板原有的 `test_full_research_resumes_merges_evidence_and_replays_chart` 另核对授权收件人、模拟邮件、报告及图表回放。
3. **预测分析报告**。`test_prediction_tool_chain` 实际串联预测有效性、历史归档、事实来源、序列与邮件预检、分析、`chart_line`、`report_evidence` 及可选交付。合成预测和模型，首次关闭通知无邮件事件，再显式启用时返回 `simulated`，报告标题为“来源核对”。当前预测图使用提交前的通知选择。运行中人工暂停、同任务继续、拒绝未授权收件人、模拟投递由上一项的变量图完成。尚未在预测图内部增加等待人工确认节点。
4. **分支与恢复**。验证有事实和无事实时分别进入 `tool_ready`、`tool_not_ready`，临时故障重试、缺失输出走错误口、超时和取消保留已发起的调用记录。权限和契约错误不可通过错误分支继续外调。补充资料与人工处理另由研究模板、`human-output` 与 `recovery` 验证。
5. **撤销与恢复**。真实服务注册、发现、复核、只读授权，`POST /api/tasks` 指定单节点调试返回 HTTP 202，摘要 `read.quote_id=mcp-close`，整图返回相同结果。撤销主 Agent 权限后提交返回 403，恢复后再次得到 `mcp-close`。运行中撤权阻止第二个工具，已经完成的第一项保留。
6. **历史**。保存版本后变更服务配置，旧图预检不可执行，`GET /api/tasks/{id}` 仍读到原值。模拟在线契约变化后旧绑定即使重新批准也须重新选择。`migration`、`upgrade`、`lifecycle`、`chat`、`record-recovery` 覆盖编辑、重载与历史。没有对用户实际存档做迁移。

**普通入口回执**。`finance-source-template` 最终任务 `707d1d34eb3f484887f2aca22e3729e6` 仅选 `quote_snapshot`。自定义 JSON 经真实 stdio 返回，`attempts=1`、`status=returned`、`synthetic=true`，收盘 105.75 元、成交量 250000 股。对应 `evidence/ordinary.json`。没有用真实市场数据推断结果。

**Agent 记录**。顺序策略一次工具与一次最终模型请求共计两次调用。原生同轮两次调用按 ID 对齐，出现未知别名时整组拒绝。ReAct 达上限走允许的错误口。模型输入与事件断言剔除测试令牌和私有推理标记。记录中的预留美元金额仅供检查预算。

## 测试与复跑

在独立检出使用 Python 3.11.15、Node 24.16、锁定依赖和一次性本地工作区。浏览器全部使用 gstack /browse。老工作区常驻服务未作为验收来源。

|范围|结果与本地证据|
|---|---|
|全量 unittest|`.tmp/full-retry.log`，1,215 项，574.072 秒，失败和错误为零。`test_diagnostics` 外部数据库符号链接与 `test_forecast_evaluation` 归档及锁符号链接两项因当前账户无法建链接跳过|
|工作流及增量|此前工作流单独运行 183 项通过。全量运行开始后补充的示例、预测链、草稿保护等在 `.tmp/focused-62.log` 复验，62 项通过，100.611 秒。最终两组有交集|
|前端与构建|14 个 `tests/test*.cjs` 脚本通过，语法、控制台同步与体积、Schema 目录、运行图、命名、Ruff、仓库卫生与 `git diff --check` 通过|
|安装|`.tmp/wheel.log`，离线安装 `stock_predict_mailer-0.6.0-py3-none-any.whl` 并完成安装后检查。跨盘硬链接不可用时 uv 回退为复制|
|真实浏览器入口|`.tmp/workflow-browser/` 下 `run-vn1ppv4q` 12/12、`run-isva6wpq` 15/15、`run-73_0t9c2` 30/31、`run-h329fi6z` 10/10、`run-zf51mz5g` 15/15。最后两批均复验了此前失败的自定义资料源。按每个场景最后一次结果统计 53/53|
|页面与资源|工具目录 320、390、768、820、1024、1366、1600、1920 像素，覆盖键盘切换及明暗主题。浏览器检查加载记录并对相同 URL 禁用缓存重取内容，六个 SHA-256 与检出文件一致。截图见 `evidence/screens/` 下目录、工具映射、单步、结果、Agent 回放、审批与撤权|

```powershell
uv sync --locked --all-extras --python 3.11
$py = ".venv/Scripts/python.exe"
$env:NO_PROXY = "localhost,127.0.0.1,::1"
& $py -m unittest discover -s tests -v
& $py scripts/run_workflow_browser.py --list
& $py scripts/run_workflow_browser.py --browse $browse --case tool-directory --case tool-fields --case finance-source-template
& $py scripts/build_console.py --check --check-budget
& $py scripts/build_schema_catalog.py --check
& $py scripts/build_runtime_diagram.py --check
& $py scripts/check_naming.py
& $py scripts/check_repo_hygiene.py --include-untracked
& $py -m ruff check src/stock_predict_mailer src/mcp_server tests scripts examples/price_tools.py
Get-ChildItem tests/test*.cjs | ForEach-Object { node $_.FullName }
& $py scripts/check_installed_wheel.py --offline
git diff --check
```

本次使用 `.qaenv`。复跑时将 `$browse` 设为本机 gstack 的 browse 可执行文件绝对路径。离线安装依赖已有 uv 缓存。全量需要系统临时目录位于仓库外，并允许创建及回收测试进程。勿指向真实业务库。

## 性能、失败与修复

- 同机、同解释器，连续 5 组，每组 200 次 `validate_data`，行情参数 `{"symbol":"000001.SZ","chart":false}`。基线毫秒数 146.38、138.16、142.93、144.23、146.17，改后 6.04、3.94、4.10、3.99、3.91。中位数 **144.23 → 3.99 毫秒**。按序列化内容缓存至多 64 个已编译校验器，超过 16,384 字符跳过缓存。该测量仅反映重复 Schema 校验，不代表端到端提速。
- `memory.js` 从 3,259,939 增至 3,262,248 字节，预算 3,265,000。`tools-center.js` 为 48,404/49,500，`tools.css` 为 1,773/3,200。新增 `tool-directory.js` 7,827/12,000，`workflow-tool-fields.js` 24,503/32,000，`workflow-tools.css` 1,601/3,000。原预算未放宽，三个独立文件共增加 33,931 字节。
- 早期回归发现 GitHub 导入条目与目录结构不一致，已统一。首次全量 `.tmp/full.log` 有 1 个失败、13 个错误。修复调试摘要过长导致命名字段丢失的问题，调整回环代理、Windows 进程清理权限和仓库外临时目录后重新跑完。
- 浏览器首轮修正目录计数和专家测试中的本地模型覆盖前置条件。资源校验初次执行没有返回可解析 JSON，调整 gstack 脚本调用后六项匹配。合成报价原设为 55 分钟前发布，每小时末尾可能晚于向下取整的预测时间。将夹具观测和发布时间各提前 30 分钟，保留业务时点过滤与原报价断言。
- 预测长链需要 11 步，高档上限 10 步会触发 `STEP_LIMIT`，夹具选极高档 14 步。综合研究在默认 8 次调用上限触发 `BUDGET_EXHAUSTED`，隔离测试设置上限 12，运行选择 Ultra。未更改产品默认值或用户设置。

## 未完成范围与决策

|状态|原因和影响|前置条件与验收方式|
|---|---|---|
|已实现，待外部验证|真实行情时效、第三方模型工具调用、远程 MCP、真实 GitHub 事件和 SMTP 均依赖实际服务|另行授权测试账号、目标和预算，逐项核对来源、失败回执、限流、实际费用或送达。现有验收限本机与受控夹具|
|未实施|预测图内的人工等待，通用 OpenAPI 直接执行、跨插件统一账本、自由文件传递和多日压力测试仍缺少对应实现或证据。OpenAPI 当前只处理摘要|预测暂停须定义持久化、幂等、过期及恢复时复核，再验证重启。外部执行须定义请求范围、凭据代理及响应校验。账本需保留期和访问策略。长稳需独立环境连续跑取消、重启和资源采样|
|暂缓|Dify 包、第三方代码运行时、通用 OAuth、独立触发器市场和任意 Endpoint 超出现有信任边界|需要明确隔离、回调、签名与权限方案，先用受控实例验证撤销、资源限制与失败清理|
|需明确决策|破坏性迁移、删除业务数据、开放公网、运行外部包、实际付费调用、正式邮件、产品范围重构和发布均未执行|分别确定授权范围、备份恢复、账号和费用、收件人及发布目标后再做专项验证。当前本地补丁无需这些动作|
|环境限制|两个符号链接用例跳过，未覆盖该系统权限下的真实链接行为|在允许创建符号链接的 Windows 或 Linux 测试环境单独复跑这两项|

补丁可在基线干净检出先执行 `git apply --check workbench.patch`，再按需要应用。不要直接覆盖已落后的原工作目录。
