# 插件开发、工具接入与工作流调试

[本机 OpenAPI GET 接入与回执](openapi-1214.md) · [授权与插件影响](workbench-41.md) · [运行追踪](workbench-37.md)

服务详情的 tools 条目提供 reviewed、blocked 和 roles。它们来自本地发现、复核与当前配置。角色引用不保证本次任务可调用。更新时先看引用，重新发现并核对输入、输出和副作用，再逐项复核、授予所需角色、在副本上重新绑定并试跑。停用或撤权后检查旧版历史仍只读。只有当前允许的内置适配器和受限声明可用。第三方扩展不能借助导入获得执行权。

先选择执行方式，再确定所需权限。一个来源可以提供多个工具。安装、发现、复核、主 Agent 授权和本轮选择分别生效。

|要扩展的能力|入口与声明|执行和限制|
|---|---|---|
|行情、图表、报告、快照导出|`plugins/contract.py`、`builtin/`、`registry.BUILTIN`|随包发布，按类型解析。通知契约尚无实现|
|从 GitHub 添加快照格式|仓库根目录 `stock-predict-mailer-plugin.json`|保存校验后的声明和摘要，只用本机导出器。更新需重新导入|
|外部或独立计算工具|工具中心 → MCP 服务，stdio 或已配置 HTTP|服务发现、授权、调用，逐工具检查输入输出|
|传入模型的分析资料|普通模式工具或预测上下文|遵循 v1 资料契约、标的、时间和来源要求|
|持久化、模型、知识库、投递|各自的专用节点和配置|这些权限独立，工具授权不能替代|

## 添加内置插件

在 `src/stock_predict_mailer/plugins/builtin/` 实现对应协议，参照 `chart.py` 或 `export.py`。声明稳定的英文小写下划线 ID、当前 API 版本、用途、中文名和去重的能力。可选依赖同时写模块名与安装 extra。将实例加入 `registry.py` 的静态表，补注册、缺依赖、重复标识、用途错误及执行结果测试。如需画布入口，同步核对目录、节点选项、预检、运行时与历史来源。重启后运行以下只读检查。

```powershell
uv run stock-research-workbench plugins-list
uv run stock-research-workbench plugins-check
```

`GET /api/plugins` 中的 `api_version`、`source`、`permission` 和 `workflow_nodes` 用于说明用途。目录没有对应执行器时不提供通用调用。配置行情源须有日线能力，切换行情来源前用 `plugins-check --market data/agent-local` 检查。详见[插件系统设计](插件系统设计.md)。

## 最小示例，两个仅用输入数据计算的工具

[examples/price_tools.py](../examples/price_tools.py) 以 FastMCP 声明服务 `workbench-price-tools`，通过两个 `@app.tool` 注册函数。注解表示只读、幂等、无破坏性且只依赖传入数据。服务复用 `control/workflow_stock.py` 的收盘时点转换和 `control/finance_tools.py` 的收益、回撤与均线算法。[测试](../tests/test_price_tool_example.py) 通过控制 API 拉起真实子进程。先在项目根目录执行以下命令。

```powershell
uv sync --locked
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$tool = (Resolve-Path examples/price_tools.py).Path
$python
$tool
& $python -m unittest discover -s tests -p test_price_tool_example.py -v
```

1. 工具中心添加 MCP 服务，选择 `stdio`。命令填写上面输出的解释器绝对路径，参数数组仅放脚本绝对路径，例如 `["D:/workbench/examples/price_tools.py"]`。使用安装了本项目的解释器。服务启动后等待协议消息，标准输出留给协议。只配置可信程序，子进程拥有本机账户权限。
2. 测试与发现，核对 `price_risk`、`price_levels` 的名称、用途和参数。仅给需要的工具授予 `read`，复核此次发现。若保存配置后要求重新发现，请使用最新结果。主 Agent 工具列表选择相应绑定并保存。绑定 ID 为服务 ID、冒号及工具名。此例不需要凭据。
3. 用服务调试入口调用 `price_risk`，参数如下。输入 2 至 20 个按日期严格递增的二元数组。日期须为规范的 `YYYY-MM-DD`，人民币收盘价为有限正数，上限十亿元。调用方负责选择截止日和价格口径，工具不联网查交易日或复权。样本完全合成。

```json
{"closes":[["2025-11-10",100],["2025-11-11",120],["2025-11-12",90],["2025-11-13",95],["2025-11-14",110]]}
```

返回的主要字段如下。`drawdown` 为正数表示回撤幅度，百分数 25 对应 25%。同一输入调用 `price_levels` 得到 `high=120`、`low=90`、`mean5=103`。未满 10 或 20 点不输出对应均线。倒序会得到 `TOOL_FAILED`，不自动排序。

```json
{"source":"工作流输入","as_of":"2025-11-14","count":5,"metrics":{"return":10,"drawdown":25},"units":{"return":"%","drawdown":"%"}}
```

### 用控制 API 复现

沿用[控制 API](control-api.md)的初始化、身份和会话保护。配置命令和参数对应上面的绝对路径。测试工作区使用以下顺序，保留原有授权列表中的其他条目。

|请求|正文或结果|
|---|---|
|`POST /api/mcp`|`{"name":"本地收盘","transport":"stdio","command":"D:/workbench/.venv/Scripts/python.exe","args":["D:/workbench/examples/price_tools.py"],"allowed_tools":["price_risk","price_levels"],"effects":{"price_risk":"read","price_levels":"read"}}`，取返回的 `id`|
|`POST /api/mcp/{id}/test`|`{}`，核对 `tools`，只在当前会话中使用 `discovery_token`|
|`POST /api/mcp/{id}/tool-review`|`{"tools":["price_risk","price_levels"],"discovery_token":"本次发现返回值"}`|
|主 Agent 授权|在设置中加入选中的 `{id}:price_risk` 等绑定|
|`POST /api/mcp/{id}/call`|`{"tool":"price_risk","arguments":{"closes":[["2025-11-10",100],["2025-11-11",120]]}}`|
|`GET /api/workflows/tools/mcp`|专业模式读取 `bindings`、`agent_tools`、`definitions`。目录读取本地快照，无主动外联|

## 在变量画布中接线

切到专业模式，从工具中心选择适用目标，或添加工具节点。最简单的离线流程可直接把 `closes` 设为上述固定数组。若已有行情输入，可按下表设置。节点名使用示例 ID，实际引用通过画布选择。工作区需要启用行情。自动化用合成日线替换行情源，实际打开行情会使用工作区配置的来源。

|节点|配置|下一步|
|---|---|---|
|`start` 输入|消息 `600519.SH`|传给 `market`|
|`market` 工具|`stock:daily_bars`，`symbol` 取 `start.message`，`chart` 为布尔真。声明 `prices` 为 `list`，路径 `["closes"]`|从 `prices` 输出连接 `risk`|
|`risk` 工具|使用下方配置，将示意服务 ID 替换成自己的|从 `depth` 输出连到 `end`|
|`end` 输出|JSON 格式，来源 `risk.depth`|上述五点样本输出 `25`|

```json
{
  "binding": "服务ID:price_risk",
  "arguments": {"closes":{"source":"market.prices"}},
  "outputs": [{"name":"depth","path":["metrics","drawdown"],"type":"number"}],
  "timeout": 10, "retry": 1, "on_error": {"mode":"stop"}
}
```

- 旧版 `source` 发送一个完整对象。逐字段 `arguments` 最多 40 项，二者互斥。每项选择 `{"value":false}`、`{"source":"start.rows","path":[0,"n"]}` 或 `{"template":"代码 {{start.message}}"}`。直接引用保持类型，模板产生文字。可选字段不传与传空值含义不同。
- `value` 保留完整的可用结果。最多另取 16 个命名字段，保留名为 `value`、`error`。路径为 1 至 8 层字段名或从零开始的数组索引。类型为 `text / number / boolean / object / list / any`。例如 `["closes",1,1]` 是第二天的收盘价。缺字段或类型错误会报告失败。
- 单次超时可设 1 至 30 秒，仍受任务总时限约束。重试 0 至 2 次，仅在只读工具出现允许恢复的临时错误且预算充足时生效。只给确认可重复执行的服务设置重试。`on_error.mode=branch` 可将允许恢复的错误接到 `error` 端，含错误码、消息和尝试次数。拒绝授权或契约变化会阻断执行。
- 先检查参数和引用，再单节点调试、保存、整图运行，检查下游结果和历史。调试会真实读取所选服务。预测图用专属检查工具，紧随检查的边可按 `tool_ready` 和 `tool_not_ready` 分流。检查详细结果不自动输入模型。

### 用综合研究模板联测两个工具

可复制「股票综合研究」到个人流程。在综合研判 Agent 中选择 ReAct，按顺序加入两个示例工具。指令要求按已取得的收盘序列核对回撤和均线，结合引用说明样本风险。输入标的与问题，附加已入库的研究文件，选择综合研究和图表。模型需要支持多轮调用。演示测试显式选择 Ultra，并在临时工作区设置总调用上限 12，涵盖分类、参数提取、行情、发现、两次计算和模型回答。执行档位与工作区上限取较小值。不要为了单个工作流擅自调高共享预算。

可运行的测试为 \`ResearchPriceTests.test_research_with_two_real_read_tools\`。模型决策和行情使用固定测试输入，实际执行本地知识库索引、资料提取、两个 stdio 工具、图表和确认后跳过邮件。断言检查最后一次模型请求中的两个工具返回值，单看模型回复无法证明工具被调用。

## 普通模式与 Agent

普通分析从工具中心安装符合资料契约的工具，在本轮工具选择器中查看可用性和输入预览。例子可用内置金融资料模板或启动参数 `["-m","mcp_server.finance_context","--demo"]`。`quote_snapshot`、`filing_snapshot` 根据标的和截止时间返回合成资料。自有文件用 `--data` 加 JSON 绝对路径。标的、观测时间、可用时间和来源必须满足检查。`price_risk` 接受数组，适用变量工作流，不能在普通分析中直接替代资料工具。

省略 `tools` 保持原有调用路径，显式 `[]` 表示本轮不选择安装工具，指定数组最多 12 项。个人安装状态、服务读权限、契约复核、主 Agent 授权和本轮标的条件共同生效。提交时留存选择，调用前复查。行情还需符合专家范围和当轮授权。切换身份或模式后重新读取目录与记录。

工作流 Agent 可用顺序调用、FunctionCalling 或 ReAct。先授权再选子集，禁用项不能由变量重新加入。原生调用需要模型声明工具能力，一轮最多 8 项，ReAct 逐步执行。最大迭代次数默认为 3，可设 1 至 10，须为最终回答留出预算。运行记录查看 `agent_strategy`、`agent_iteration`、工具状态、轮次、字段名、耗时及模型返回的用量。`reserved_usd` 表示预算预留，不能用于账单对账。

## 导出插件变更预检

声明式导出使用内置写入器。预览与应用都按写入器的实际默认值比较设置。首次安装为 `install`，单独停启为 `disable` 或 `enable`。同格式时，JSON 仅改缩进为 `layout`，CSV 分隔符或 UTF-8 BOM 改动为 `reader`。切换格式也标为 `reader`，只列格式差异，可从前后设置查看各自选项。`unchanged` 表示生效的写入选项相同，改名或显式写入默认值仍可能产生新版本。

升级前先用样本核对下游导入设置。编辑声明后重新预览。回退只切换到保留的前一份声明，延续当前停启状态，已经生成的文件保持原样。MCP 服务的契约由服务提供者管理，恢复需单独核对服务版本并重新发现和复核。

## 维护、升级与故障排查

1. 新版本保存显式选择时由后端填写 `config.contracts`，绑定对应 64 位十六进制摘要。摘要涉及服务配置版本及工具名称、标题、描述、输入输出、注解。目录只返回适合展示的结构。继承本轮权限时动态解析。旧流程没有摘要仍可读取，未发现的旧服务在首次实际校验时记录契约，不能追溯之前的远端版本。
2. 出现 `TOOL_CONTRACT_CHANGED`、`TOOL_NOT_FOUND` 或权限错误时，检查服务启用状态、工具名称、只读权限、主 Agent 列表和最新复核。重新发现并核对后在新版本重选，保留旧版本供回看。恢复执行时再次校验。移除个人安装、撤销权限和删除服务影响范围不同。
3. 使用服务配置的凭据字段和本地加密存储。不要将密钥放入固定输入、模板、脚本参数、草稿或截图。敏感键与已知令牌格式会被过滤或拒绝，这无法识别所有自由文本中的秘密。外部内容按不可信资料处理。
4. `GET /api/memory/tools/{binding}/history` 按单个路径段编码绑定。专业模式带 `X-Analysis-Mode: professional`，缺省普通模式。取当前身份该模式近 100 个任务中最多 12 条非运行中事件，返回 `items` 的 `task / timestamp / step / status / duration_ms`，部分事件无耗时。它是近期活动视图，完整历史在任务中查看。
5. 在「工具中心 → 调用记录」按标识、来源或执行结果筛选，点击「查看任务」核对原始运行。切换身份或模式后重新查询。新工具使用既有 `Progress.tool` 上下文记录尝试与预算，提供稳定的 `tool` 标识和 `transport`。预测检查及渲染步骤使用 `Progress.plugin` 记录已在工作流计步的本地操作，外部调用仍需原来的授权与预算。列表不读取事件中的自由文本。详见[控制接口](control-api.md)和[稳定性验收](tool-history-20261213.md)。
6. 开发验收再跑 `test_workflow_tool_contract.py`、`test_plugin_lifecycle.py`、`test_workflow_agent_node.py`、`test_prediction_tool_chain.py` 及浏览器 `tool-fields`。构建与复跑方法见[验收报告](plugin-acceptance-20261213.md)。

## 工作区声明式导出插件（2026-12-14）

在工具中心「添加插件」选择本地声明，粘贴以下 UTF-8 清单，查看预检结果后确认。专业画布的插件管理也提供声明操作。示例由内置导出器解释，输入为已授权快照的行集合，输出写入调用者指定的文件。清单没有脚本入口、凭据、输出路径和网络权限。

```json
{
  "id": "export_example",
  "kind": "exporter",
  "label": "合成数据导出",
  "api_version": 1,
  "export": {"format": "json"}
}
```

- 试用时运行 `.venv/Scripts/python -m unittest discover -s tests -p test_plugin_versions.py -v`。该示例测试在临时工作区完成安装、实际写出空数组、升级为带 BOM 的 CSV、停用、拒绝导出、回退、启用及移除。实际导出入口为 `dataset-export`。停用保留清单，卸载会移除当前与备份声明。
- 使用相同 ID，把 `export` 改为 `{"format":"csv","bom":true}` 重新预检。对比格式、状态和指纹。版本使用清单原始字节的 SHA-256，换行也会影响指纹。只保留上一版，回退会消耗备份，保留当前启停状态。GitHub 更新只读原仓库且要求标识相同，本地清单不能覆盖该来源。
- `POST /api/plugins/declarations/preview` 接受 `{"action":"local","manifest":"…"}`，其中 manifest 为上面的 JSON 文本。其他动作使用 `{"action":"disable","id":"export_example"}`，支持 `enable`、`disable`、`update`、`rollback`。确认时带上原参数和响应中的完整 `expected`，发给 `POST /api/plugins/declarations/apply`。须使用已认证会话及 CSRF 令牌。候选字节、来源、当前或备份版本及启停状态变化均须重新预检。预检不会创建插件库。
- 声明上限 8 KiB。未知字段、重复键、保留标识和不兼容的 API 版本会被拒绝。工作区级清单存入 `github-plugins.sqlite3`。该导出器只在导出命令中执行，不能直接充当 Agent 工具。需要工作流调用时可参考[只读 OpenAPI 本机示例](openapi-1214.md)和金融 MCP 服务。
