# 专业工作流节点能力与验收矩阵

## 从节点能力查操作说明

控制台的[节点使用手册](console-workbench.md#在画布和节点手册间切换)有 44 个说明页，执行类型仍为 32 种。入口方式、同名类型在另一流程的用法、系统复核和旧卡说明单独列页。每个节点可从所属章节打开，或从画布按当前配置直接定位。

| 章节 | 手册页面标识 |
| --- | --- |
| `triggers` | `input`、`schedule`、`webhook`、`integration` |
| `node-models` | `knowledge`、`knowledge-retrieval-v2`、`llm`、`analysis`、`trained_prediction`、`answer`、`output`、`variable-delivery` |
| `node-logic` | `classifier`、`branch`、`aggregate`、`human`、`iteration`、`loop` |
| `node-data` | `document`、`extract`、`list`、`assign`、`template`、`code`、`http`、`tool` |
| `node-prediction` | `prediction-input`、`validation`、`forecast`、`prediction-knowledge`、`retrieval`、`prediction-tool`、`prediction-analysis`、`review-prediction`、`review-risk`、`review-advice`、`merge`、`chart`、`report`、`delivery` |
| `node-market` | `database`、`industry`、`market_breadth` |
| `runs` | `legacy` |

将章节和页面标识接到 `#overview/` 后，例如 `#overview/node-logic/branch`。这里的标识用于页面定位，流程定义仍使用执行目录中的类型。

## 本轮结论与复测索引 · 2026-12-20

按可执行类型互斥统计。N01–32 都有针对节点或其使用链的实质改动与验证，逐行见下方“正反例和验收账”。以下数字只针对本地契约，不将官方云服务、新的外部连接器、真实发送或实盘表现算入完成项。执行类型不因切换入口、提示词、工具或另一个流程而增加。

| 已改并验证 | 原有能力只做回归 | 部分实现 | 未开始 | 受外部条件限制 | 不适用 |
| --- | --- | --- | --- | --- | --- |
| 32 | 0 | 0 | 0 | 0 | 0 |

另按能力保留独立证据。T1–3 复测原调度与签名、去重和绑定行为，F1–6 逐项验内置检查，L1–5 验旧卡只读与显式替换，不作为独立执行器。另见“未独立实现和不适用”。正式服务、真机、付费模型、真实邮件和外部订阅未验。

| 问题 | 修复依据与结论 | 证据入口 |
| --- | --- | --- |
| X1 | 07503dd、27dbc9a、737b414、3856c0d、a28756e。伪装系统图按自定义图校验，保留非敏感业务键。拒绝嵌套凭据和缺执行器的卡片。旧卡按流程显式替换，重开新版可核对旧参数，执行图隔离 | draft-safety、migration、联合演练 60、61 |
| X2 | 77a1ef2、8648450、0c0c89f。离开后不应用迟到文件。复制、导入和恢复默认均测试未应用字段的撤销与重做。存储写入失败可见，拒绝破坏性切换 | draft-safety、node-editing |
| X3 | 9655c7f、2bdbfaf、f50b8de、0ac4e9f。命名口、依赖和实际传值分开。候选不唯一时选择或取消 | node-ports、canvas-actions |
| X4 | 16bbede、4001d57。按用途筛库，按稳定 ID 与可达范围筛字段。可选来源与默认值逐条复测 | catalog、node-routes、node-editing |
| X5 | 526b5c8、8664c44、8b0bdd9、c92ded9、4d71d50、0c0c89f、0b3d348。回放不触发草稿操作，汇合连线按本次来源和实际出口区分。旧配置和事件不自动改写，同名节点、版本、模式和身份的迟到结果不回填 | node-editing、classifier、upgrade、canvas-polling、node-database |
| X6 | 9655c7f、2e27228。重建所选组内引用、边与位置，保留外部来源并提示补接 | node-ports、canvas-actions |
| X7 | cb30660、e23179d、835d299、948627e、48bfad1、2579bd0、7dc65d7、1767ccc、bdaf1a8、bf5847c、aad495f。调试列出上游，首帧适配、焦点、键盘与命中检查通过 | node-views、node-returns、data、prediction-panels、classifier |
| X8 | 4c53e73。已取消的预测对话尚在清理时立即重试。等待期间让出任务锁，恢复后复核流程。重放同一提交只得到一个任务，超时或流程已删除时不新建任务 | chat、test_workflow_chat |

2026-12-20 · 独立克隆 · `codex/professional-node-upgrade` · 修改前基线 `be05a8f` · [分批计划](professional-node-plan.md) · [专项验收](professional-node-acceptance.md)

## 从目录到执行

由隔离控制台的 `GET /api/workflows/catalog`、浏览器的 `WorkflowNodeUI.groups`、`workflow.NODES` 和 `workflow_values.CONFIG` 逐项对照。前端和 API 各有 32 种，变量流程 25 种，预测流程 12 种，交集 5 种。新增训练模型预测、同业营收比较与市场涨跌分布，邮件现有两种流程语义，旧验收中的 29 种和 5 个工具是历史快照。另验 3 种自动入口、6 个内置预测工具、4 种旧卡和未知类型。模板、模型实例、绑定和动作 ID 不增加节点类型数。

“变”表示通用变量流程，“预”表示预测分析流程，“双”表示两种都支持，“子”表示允许用于受限子图。实际入口由 input 的 fields 是否存在决定，空数组也属于变量流程。展示名、类型、实例 ID、出口 ID 和系统执行步骤分别存储。编辑标题不应改变路由、契约或历史。图上连线、运行前可达、运行中被选中和存在持久结果是四种不同的证据。

### 官方索引

2026-12-20 用 gstack `/browse` 从[官方入口](https://docs.dify.ai/zh/cloud/use-dify/nodes)实际跳至 D01，按目录及正文关联链接打开 D01–D26。逐页检查正文、参数选项、示例、已说明的异常以及图示，展开输入类型、鉴权、角色、循环、赋值等选项卡。下表为面向项目的归纳。未将官网未写出的能力补作事实。截图仅保存在本地供核对。

| 索引 | 最终访问页 | 关键章节 | 官方明确支持 | 本项目适配和不适用范围 |
| --- | --- | --- | --- | --- |
| D01 | [开始](https://docs.dify.ai/zh/cloud/use-dify/nodes/start) | 用户输入、触发器、切换开始节点 | Workflow 可以选人或事件触发，Chatflow 从输入开始 | 入口决定供值与调用方式。保留本地唯一入口和两种图，不改为多起点。 |
| D02 | [用户输入](https://docs.dify.ai/zh/cloud/use-dify/nodes/user-input) | 输入变量、文件处理、隐藏并预填 | 区分系统、业务和文件字段，文件由后续节点解析，隐藏值依然可见 | 字段摘要、预填状态和运行预览。文件限本机已授权引用，不引入 URL 取件或凭据预填。 |
| D03 | [触发器](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/overview) | 类型、启用或禁用、测试多个触发器 | 可在已发布版本管理触发，日志记录来源，可有并行事件 | 三种入口单独核对版本、去重与测试隔离。云配额、同图多订阅和竞速不适用。 |
| D04 | [定时触发器](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/schedule-trigger) | 可视化、Cron、示例、测试 | 可预览时槽，测试单步与等待计划不同 | 仅支持每日时刻与 IANA 时区。预览依据本机时槽，拒绝 Cron、每周和每月。 |
| D05 | [集成触发器](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/plugin-trigger) | 订阅创建、管理和测试 | 事件集成定义输出，可手动配置回调并检查请求日志 | 仅模拟 GitHub 分支推送与 Release。保留固定事件字段，不在外部代建订阅。 |
| D06 | [Webhook](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/webhook-trigger) | 方法、内容类型、参数、响应、测试 | 按声明提取查询、请求头与正文，测试使用独立 URL | 当前只接签名 JSON。沿用固定响应与测试入口，不引入任意头、文件或对外监听。 |
| D07 | [大语言模型](https://docs.dify.ai/zh/cloud/use-dify/nodes/llm) | 共享模型、角色消息、上下文、结构化输出、视觉、流式和错误 | 模型参数与提示分离，支持字段表、Schema、建议草案及重试 | 使用本机共享配置和节点覆盖，显示真实能力、字段影响和公开回执。禁止展示私有推理。 |
| D08 | [Agent 知识检索](https://docs.dify.ai/zh/cloud/use-dify/nodes/knowledge-retrieval-v2) | 查询、多库、深度、元数据、无匹配 | Beta 能用图文检索 Agent 库，合并筛选，无命中为空，单库失败不返回部分结果 | 项目同路径用于多库文本检索，保留本机合并规则和复查授权。图像、Agent 库及深度策略无对应执行器。 |
| D09 | [经典知识检索](https://docs.dify.ai/zh/cloud/use-dify/nodes/knowledge-retrieval) | 查询、库、召回、元数据、输出、LLM 联用 | 可合并多个库并过滤重排，将分段及来源作为上下文传递 | 区分旧单库字段、统一库选择和预测资料截止时间。保留已授权文本能力及空结果语义。 |
| D10 | [直接回复](https://docs.dify.ai/zh/cloud/use-dify/nodes/answer) | 内容、流式输出、多个回复、变量 | Chatflow 按模板中的变量顺序交付，可分段回复 | 手动变量流程保留文本预览和最终事件，防重。没有多媒体直发和任意文件传输。 |
| D11 | [输出](https://docs.dify.ai/zh/cloud/use-dify/nodes/output) | 变量类型、多输出、API、发布为工具 | Workflow 可选输出，原称 End，同名值可被后执行的覆盖 | 本地终点按实际图校验。保留分节点结果数组，显式选择继续，拒绝单节点重名，不平铺跨节点字段。 |
| D12 | [Agent](https://docs.dify.ai/zh/cloud/use-dify/nodes/agent) | 新旧 Agent、工具、指令、执行控制、路由与时限 | 经典策略有工具和步数控制，新版还可配置外部任务、声明输出和自动路由 | 复用本地固定调用、函数调用、ReAct、A2A 现有授权。保持显式分支，不借用云托管沙箱和隐含授权。 |
| D13 | [问题分类器](https://docs.dify.ai/zh/cloud/use-dify/nodes/question-classifier) | 输入与模型、分类定义、示例、指南 | 标题与模型分类描述分开，分别有字段，每类独立路径 | 标题和描述分开，稳定 ID 绑定连线。兼容关键词图，保留明确兜底和未命中诊断。 |
| D14 | [If-Else](https://docs.dify.ai/zh/cloud/use-dify/nodes/ifelse) | 顺序、条件类型、组合、变量 | 先后匹配多个条件组，支持文本、数值、空值和 AND 或 OR | 由项目类型判定操作符。保持顺序、默认路和短路记录，按 ID 重排。 |
| D15 | [人工介入](https://docs.dify.ai/zh/cloud/use-dify/nodes/human-input) | 交付方式、表单、动作、超时、审核示例 | 表单暂停运行，按首份响应或超时继续，动作 ID 和文案分离 | 保留运行所有者与检查点约束。公开回链审批、任意收件人和带外文件上传不适用。 |
| D16 | [迭代](https://docs.dify.ai/zh/cloud/use-dify/nodes/iteration) | 数组、当前项、处理模式、错误、输出 | 独立处理每项，支持顺序或并行，失败可停止、占位或剔除 | 复用限额内局部子图和有序结果，保留本机并发上限，不在子图调用外部服务。 |
| D17 | [循环](https://docs.dify.ai/zh/cloud/use-dify/nodes/loop) | 循环变量、终止条件、示例 | 状态随每轮推进，条件、上限或退出节点可结束 | 显式状态与退出字段放在容器中，禁止图上任意回边，保留子图白名单。 |
| D18 | [代码](https://docs.dify.ai/zh/cloud/use-dify/nodes/code) | 输入返回、语言、重试、限制、安全 | 函数按声明返回字典，有受限运行环境和失败策略 | 只用受限 Python 子集，核对函数签名、返回字段和类型。无 JavaScript、导入包或宿主访问。 |
| D19 | [模板转换](https://docs.dify.ai/zh/cloud/use-dify/nodes/template) | 替换、条件、循环、过滤器、错误、输出 | Jinja2 可引用对象和数组，Chatflow 有交互式表单 | 保留受限模板和纯文本预览，复用执行器。交互输入走人工节点，禁止执行模板 HTML。 |
| D20 | [变量聚合器](https://docs.dify.ai/zh/cloud/use-dify/nodes/variable-aggregator) | 互斥路径、选变量、聚合分组 | 同类型的互斥分支合流，多个组各自输出 | 单选保持互斥，另有项目列表与对象汇总，分开标识，不混用历史结果。 |
| D21 | [文档提取器](https://docs.dify.ai/zh/cloud/use-dify/nodes/doc-extractor) | 格式、输入输出、问答示例、处理 | 单文件得到文本，多文件得到文本数组，保留文档结构 | 仅使用本机支持且处理完成的文件，额外保留来源。未实现的格式、OCR 和远程下载不开放。 |
| D22 | [变量赋值器](https://docs.dify.ai/zh/cloud/use-dify/nodes/variable-assigner) | 会话与运行、配置、操作、记忆示例 | 会话变量跨轮保存，类型决定操作，可批量赋值 | 沿用本人当前会话和本轮作用域，局部变量不得写外层。不引入全工作区写入。 |
| D23 | [参数提取器](https://docs.dify.ai/zh/cloud/use-dify/nodes/parameter-extractor) | 输入、字段、指令、推理模式、记忆和状态 | 模型按字段类型和说明提取参数，成功状态、原因可供下游分流 | 区分显式 JSON 解析与模型策略，校验声明、缺失、无效处理和诊断字段。 |
| D24 | [HTTP 请求](https://docs.dify.ai/zh/cloud/use-dify/nodes/http-request) | 方法、嵌套引用、超时、认证、正文、文件、异常与证书 | 支持多方法、文件和响应解析，写请求重试需考虑重复副作用 | 只允许已授权目标、方法和凭据引用，重查授权。无任意 URL、二进制收发或关闭证书校验。 |
| D25 | [列表操作符](https://docs.dify.ai/zh/cloud/use-dify/nodes/list-operator) | 筛选、排序、选择、输出和混合文件 | 筛选、排序后取前若干项并返回列表、首项和尾项 | 复用项目类型、文件元数据和稳定排序，注明空列表无首尾值。 |
| D26 | [工具节点](https://docs.dify.ai/zh/cloud/use-dify/nodes/tools) | 添加操作、选择授权和完成设置 | 选择工具操作与凭据，默认凭据由集成管理 | 官网本页简短，未定义本地重试、恢复或输出结构。按 MCP、内置只读工具及 OpenAPI 适配器的真实契约验收。 |

补充核对了英文 [Agent 知识检索](https://docs.dify.ai/en/cloud/use-dify/nodes/knowledge-retrieval-v2)、[直接回复](https://docs.dify.ai/en/cloud/use-dify/nodes/answer)、[输出](https://docs.dify.ai/en/cloud/use-dify/nodes/output)、[Agent](https://docs.dify.ai/en/cloud/use-dify/nodes/agent)、[分类](https://docs.dify.ai/en/cloud/use-dify/nodes/question-classifier) 和 [迭代](https://docs.dify.ai/en/cloud/use-dify/nodes/iteration)。英文回复页仍沿用 End，输出页明确已改名。分类的模型描述和显示标题分别对应 class_name 和 class_label。迭代正文的 items 不改变项目局部变量 item。经典 Agent 英文同样使用容易误读的 auto 标志，项目依自身策略、授权和参数契约判断。两类知识库与本地检索方式不可等同。

### 源码索引

基线行号只供复现。以下路径相对于 `src/stock_predict_mailer/control/`。D 为 `web/modules/desktop-workbench.js`，U 为 `web/modules/workflow-node-ui.js`，升级为 `web/modules/workflow-node-upgrade.js`，工具字段为 `web/workflow-tool-fields.js`。V、W、R 分别为 `workflow_values.py`、`workflow_wiring.py`、`workflow_runtime.py`。其余英文短名如 llm、knowledge、subgraph 等对应同名 `workflow_*.py` 模块，prediction_catalog 为 `prediction_catalog.py`。保存、运行、历史和工具检查同时涉及 workflow_chat、workflow_entry、workflow_revision_runs、workflow_contracts、workflow_dependencies 和 workflow_pauses。界面问题还需检查 workflow-canvas-ui、workflow-chat、workflow-binding-preview、样式及构建。

## 能力与边界

| 编号 | 节点及类型 | 流程和参考 | 已有能力与证据 | 输入、输出与上下游限制 | 执行差距与兼容 |
| --- | --- | --- | --- | --- | --- |
| 01 | 用户输入／资料输入 `input` | 双、子 · D01、D02、D03、D04、D05、D06 | 字段约束、预填、会话值和运行表单已共用。U3059、V160、V218 | 手动或事件 → message、声明字段、会话值、集成 event。唯一入口，预测见双流程表 | 边选 value 实收 message。保留旧边默认，显式数据映射写 field。草稿字段不可静默丢失 |
| 02 | 大语言模型 `llm` | 变 · D07 | 共享模型、消息、上下文、Schema、流式与重试。U407、U693、llm:140/335 | 消息引用和知识列表 → text、usage、structured、声明字段或异常。字段与内置名按实际映射 | 仅屏蔽一个知识别名。改名需指出具体下游，保留旧模板与端口别名，区分模型停用和类型错 |
| 03 | 多库知识检索 `knowledge-retrieval-v2` | 变 · D08 | 合并去重、阈值、来源和文本检索。U1358、knowledge:39/113 | 查询文本与同范围库 → result、hits 列表 → 模型上下文，最多 10 库、8 条 | 撤权可经另一别名到提示。按实际来源复核，保留两种引用及旧回执 |
| 04 | 经典知识检索／预测检索 `knowledge` | 双 · D09 | 库、元数据、日期、命中与引文。U1358、knowledge:21、R | 查询文本 → result、hits 列表 → 模型。预测传 context | 与 03 同源问题。旧 library 和 libraries 语义分别保持，过期材料不可恢复使用 |
| 05 | 直接回复 `answer` | 变 · D10 | 手动对话、模板、流式预览及继续执行。U3162、V1968、reply | 上游模板 → 文本 value、workflow_replies，可继续。自动入口禁用 | 预览与最终事件有重复显示风险，按实际事件核对。旧 template 原样可读 |
| 06 | 输出 `output` | 变、子 · D11 | 具名字段、排序、模板、继续执行。U2219、V604/823/1960 | 来源、模板或同名输入 → value 和 workflow_outputs 分项。继续开启才有下游 | 同名 source 可选缺值被判必填。旧单值和多输出分项保持，诊断提供字段位置 |
| 07 | Agent／主分析 `analysis` | 双 · D12 | 顺序、ReAct、函数调用及角色。U874、agent:276、D1788 | 上游指令、授权工具和可选对象 → value、命名字段、公开工具摘要、可选异常出口 | 检索别名也能绕过 context 复核。保留旧固定策略，禁止借用旧授权 |
| 08 | 问题分类器 `classifier` | 变 · D13 | 模型分类、描述、标题、旧关键词、重排。U1119、V1163 | 文本 → 分类 ID 或 default，selected、label、class_name、class_label、class_id、usage 按策略 | 未见标题改名导致断线证据。原版缺省策略会被自动改成模型。可编辑副本改为保留关键词，回放按原 ID |
| 09 | 条件分支 `branch` | 变、子 · D14 | 类型操作符、组合条件、首命中和默认。U1246、branch:69/119 | 变量或主端口 → 命中 ID 或默认，label、selected → 互斥分支 | 主输入经边绑定时与 compare_ref 异型仍通过。联合验型，兼容旧单条件 |
| 10 | 人工介入 `human` | 变 · D15 | 所有者表单、动作、检查点和超时。U2305、V1856、pauses | 表单 → 动作 ID 或 timeout，动作字段、渲染摘要、填写值仅限可达路径 | 半填动作可导致异常。超时引用应提前拒绝。旧审批失效仍须重新验证 |
| 11 | 迭代 `iteration` | 变 · D16 | 并发、顺序收集、展开、项失败策略及回看。U1976、subgraph:136 | 列表 → 局部 item、index → value 列表、processed、skipped。子图只见局部 | 分支后插入不应代选首路。兼容历史表达式，逐项状态与输出按序 |
| 12 | 循环 `loop` | 变 · D17 | 变量更新、条件、上限、退出标记与轮次。U1976、subgraph:20/68 | 初值 → 局部 state、round → value、rounds 及声明变量。禁止跨图回边 | 保护未应用状态和原表达式。上限、条件与取消按实际回执区分 |
| 13 | 代码执行 `code` | 变、子 · D18 | 受限 main、参数映射、命名返回和重试。U1591、code:11、V1711 | 绑定值 → value 对象和命名字段或 error。旧表达式走单值 | 重复形参被集合去重放行。运行前拒绝，保留旧表达式和隔离 |
| 14 | 模板转换 `template` | 变、子 · D19 | Jinja2 映射、格式化与旧插值。U1591、V414/1404 | 具名上游 → 文本 value、output → 回复或命名输出 | 前端不单独解释 Jinja。复用受限服务端渲染，旧占位和历史文本不改写 |
| 15 | 变量聚合器 `aggregate` | 变、子 · D20 | 互斥、分组、列表和对象。U1924、V450/612、W289 | 同型互斥来源或多输入集合 → value、output 或各组字段 | 空互斥缺 sources 可抛 KeyError。检测空组与不可达来源，旧列表行为保留 |
| 16 | 文档提取器 `document` | 变 · D21 | 知识库文件与文件列表，输出文本和来源。U1833、V796 | 单文件或文件列表 → text、source、file 或 files，可供模型或提取器 | 核查旧文本 ID 引用，文件被删、失权或部分失败不返回越权内容 |
| 17 | 变量赋值 `assign` | 变、子 · D22 | 批量规则和会话声明。U1849、V428、session:56 | 来源或允许的操作 → 命名类型变量。会话写入需声明，子图限定本轮 | 核对首条绑定时端口与规则的优先级。旧单条配置有效，不跨身份带值 |
| 18 | 参数提取器 `extract` | 变 · D23 | JSON 与模型策略、字段导入和失败标识。U2474、V1258 | 文本 → 声明类型，可选 __is_success、__reason、__usage | 需补 HTTP 或文档先于提取的真实链。保留旧 JSON 兼容策略，不把诊断成功当有值 |
| 19 | HTTP 请求 `http` | 变 · D24 | 目标、方法、参数、受控凭据、超时及重试。U2629、http:172 | 对象、声明引用 → body、status_code、headers、兼容 status 和 value，或异常出口 | 首次请求后撤权仍可重试。每次核验冻结目标与凭据，旧图仍只允许授权地址 |
| 20 | 列表操作 `list` | 变、子 · D25 | 按类型筛选排序、截取、首尾。U2773、list:40/109 | list 或 file_list → result、value、first_record、last_record。旧 item 单值 | 空列表首尾为 null，不能按必有值传播。保留旧操作及稳定次序 |
| 21 | 只读工具／内置工具 `tool` | 双 · D26 | 插件、授权 MCP、映射、预览、恢复与监测。U3008、tool_fields、contracts、R99 | 整对象或映射 → value、声明字段，可选 empty、error。预测传 context 和检查状态 | 预测历史表现会补事实但静态判断为透传。保留六项工具和历史记录，撤权不重用 |
| 22 | 训练模型预测 `trained_prediction` | 变 · D07、D26 | 冻结训练版本、快照、标的和周期。U2956、V1375、prediction_catalog:218 | 前置依赖及配置 → prediction、source、score、value。预测模型独立于聊天模型 | 直接及祖先调试仍写可复用记录。调试只算不存，保留正式验证和 trained 旧卡 |
| 23 | 资料校验 `validation` | 预 · D02、D14、D18 | 校验预测、事实及序列。D2089、R、workflow.py:123 | request 单入 → context，之后仅接匹配对象 | 核对错误可定位，不新增绕开任务校验的开关。旧 evidence 实例保持 validate 步骤 |
| 24 | 预测归档 `forecast` | 预 · D11、D26、D15 | 有评价定义才归档，调试跳过。D2089、R20 | context → context。评价定义跟随任务，归档有持久化副作用 | 未见直接调试漏拦。守住对应版本、原始定义和幂等条件 |
| 25 | MCP 上下文 `retrieval` | 预 · D26、D12、D09 | 按主 Agent 只读授权补事实和序列。R110、D2089 | context → context，参数来自预测标的，结果受事实校验 | 授权失效不回显旧结果，保留原绑定与跳过策略，不把候选当已调用 |
| 26 | 结果汇总 `merge` | 预 · D20、D19、D12 | 汇总主分析与实际角色意见。D2089、R | analysis → analysis。仅使用允许的共同资料及角色证据 | 系统图无角色可跳过，旧回执缺字段保留未知，不补造一致结论 |
| 27 | 图表 `chart` | 预 · D19、D11 | 折线和分组柱，校验后成图。D2089、R | analysis → analysis，图表随分析交给报告 | 复核空结果不造数，旧 renderer 可回查，调试不重复写产物 |
| 28 | 报告 `report` | 预 · D19、D10、D11 | HTML、概览和来源页，按原任务保存。D2089、R | analysis → report，只将生成的报告交给邮件步骤 | 历史仅查原件。禁止回放重跑模型或触发交付，旧报告缺失明示 |
| 29 | 邮件交付 `delivery` | 双 · D15、D26、D11 | 预测可复核，变量确认后再填收件人。U3021、delivery:36/76、R | 变量为回答和已授权人工地址 → receipt、value。预测为 report → receipt | 变量交付只查 Mock 模型漏掉训练合成标记。旧收件许可不得复用 |
| 30 | 数据库 `database` | 预 · D26、D24、D25 | 受控 SQLite 与项目任务查询。D2089、database | context → context，任务查询限可访问标的，结果最多 30 条 | 核查跨人、空结果、失去授权和路径限制，保留历史查询配置，禁止写 |
| 31 | 同业营收比较 `industry` | 变 · D25、D18、D11 | 按分类版本、报告期和口径比较。U3032、industry:50 | target、period、classification、samples → value 对象。目标外至少两家可比同业 | 六列旧表无披露时刻。保留旧格式，显式声明核验边界，修复升级引用 |
| 32 | 市场涨跌分布 `market_breadth` | 变 · D25、D14、D11 | 独立清单、两日价格、复权与覆盖。U3032、breadth:34 | universe、previous、session、basis、quotes → value、status 和有效、缺报、排除数量 | 旧七列无精确快照时刻或完整日历。保留旧口径，明确核验边界并修复升级 |

### 五个共用节点的另一种语义

| 编号 | 变量流程 | 预测流程 | 核对方式 |
| --- | --- | --- | --- |
| 01 | 手动、对话或一种自动入口提供 message 与参数 | prediction 以 input 步骤接收预测任务，输出 request | 分别保存、重开，查参数和校验输入。预测不附加触发器 |
| 04 | 从声明的文本和当前知识范围取分段列表 | knowledge 在校验后按预测时点检索，context 继续传递 | 空结果、失权与无查询分别查事件，引用带来源和版本 |
| 07 | 模型指令、允许的工具与迭代策略，输出变量 | main 生成有预测、事实、角色和证据边界的 analysis | 同样的角色名不共享不同版本的授权和记录 |
| 21 | 选只读绑定、映射字段，按实际调用或恢复取结果 | context 接内置检查，输出 context 与就绪状态，历史表现可能补事实 | 分别核对参数和工具记录，不将发现记录当执行 |
| 29 | 所有者确认 → 填写授权地址 → 回答交付 | 任务通知开关、授权、可选复核 → report 转 receipt | 均拒绝单步，使用临时文件或拦截器，复查归属与重复投递 |

## 复现、界面和实施动作

“完善”含已复现问题和交互缺口。“回归”在契约满足时只保留验证。“项目特有”沿用领域语义并可有适配缺口。P0 是误执行、越权、副作用或数据损失风险，也用于必须守住的门禁。P1 是主要链路和诊断，P2 是效率、说明和常规回归。表中核查项不预设为故障。

| 问题 | 类别及优先级 | 如何复现或检查 | 卡片与连接 | 详情及改法 | 涉及文件与依赖 |
| --- | --- | --- | --- | --- | --- |
| N01 | 完善 P0 | 声明非文件 value=A，消息填 B，按默认 value 向数据口传值 | 入口被库遮挡，value 与缺省依赖同名。明确主要字段和入口方式 | 补运行表单预览，删除或换入口前列出消费者、模板和边 | V、U、D、entry、schedule、github、webhook，字段和边 |
| N02 | 完善 P0 | 迟到的 Schema 生成请求期间继续改表。另测改名后点具体下游和模型停用 | 模型和状态已有，补结构化字段及异常出口，隐藏完整提示 | 模型参数 → 消息 → 变量及上下文 → 命名输出 → 策略。展开恢复选区，防迟到草案覆盖编辑 | U、D、llm、knowledge，字段路径和模型能力 |
| N03 | 完善 P0 | 将 result 选为上下文，在提示里引用同节点 hits，在发送前撤权 | 透明 result、hits 拦截可见出口。分开端口并显示库数 | 帮助错链经典页。明确文本范围、排序、预设与无命中 | U、D、knowledge、llm、agent，身份和截止 |
| N04 | 完善 P0 | 交换 03 两别名，旧单库图与预测截止日各测一次 | 入口与出口重叠。显示模式和库选择 | 区分变量检索设置与预测时点，补清晰的过滤及引用提示 | U、D、knowledge、R，权限和时点 |
| N05 | 完善 P1 | 填写长多段模板，展开标题并核对预览与最终消息 | 长模板进悬浮标题，改为安全摘要和本轮交付状态 | 标明文本预览、变量次序和下游继续的含义 | U、D、reply、V、chat，消息事件 |
| N06 | 完善 P1 | 配置 ticker、question 两个待连字段，逐口命中。另用可选 source 及失效引用 | 三个入口同点，只有最后一个命中。按字段分行或显式选择 | 继续执行时下一步被隐藏。错误应定位到具体来源和选择按钮 | U、D、V、W，类型和端口 |
| N07 | 完善 P0 | 把 03 的模型换成 Agent，撤销工具后恢复检查点 | 保留策略和工具数，明确授权不足或降级状态 | 工具授权、上下文、模型、步数与预算按策略显示，区分预测主分析 | U、D、agent、knowledge、dependencies，保护来源 |
| N08 | 回归 P2 | 分别命名和调整两类次序，保留一条默认路径 | 核对长标题和出口次序，保留稳定 ID | 明示默认出口和标题、模型描述差异，复核键盘重排 | U、升级、V，动态出口 |
| N09 | 完善 P1 | 数值从边流入、比较文本引用。再让两组同时满足并移位 | 没有整组重排。按顺序显示 IF、ELIF 和 ELSE，保留原 ID | 增加组移动，按组和条件定位，显示短路和未执行原因 | U、D、branch、W、V，作用域 |
| N10 | 完善 P1 | 保留空动作并连接下游保存草稿。再从 timeout 读取未填字段 | 动作名与真实出口对应，区分等待、撤销和超时 | 超时路径误列未提交表单字段，隐藏不可得项并解释，保留可修订草稿 | U、V、W、pauses，检查点 |
| N11 | 完善 P0 | 在局部代码中改字后再点同一子节点，检查文本及入边 | 显示来源、并发和子图规模 | 重复点击子节点会重绘，保护未应用文本，定位项错误 | U、subgraph、V，子图 |
| N12 | 完善 P0 | 按 11 改局部状态，用达到上限与提前退出两轮对照 | 摘要标明轮数上限和退出方式，区别列表遍历 | 与 11 共用子图重绘问题。显示本轮初值、退出条件和局部作用域 | U、subgraph、V，子图 |
| N13 | 完善 P1 | 用两个同名形参提交，再试错误返回类型 | 具名出口与异常出口要可选，避免显示源码 | 标出函数参数、行号、返回契约及限制，展开后保留光标 | U、code、V，名称校验 |
| N14 | 完善 P1 | 填映射、包含条件和循环的模板，运行前查输出 | 保留简短绑定统计，禁止完整正文进入标题 | 缺同引擎预览。展示变量作用域、缺失和输出限制 | U、V、llm、路由，受限渲染 |
| N15 | 完善 P1 | 省去 exclusive.sources，另建 groups，检查必填入口及汇合 | 分组误示必填 sources 口，分模式显示每组类型 | 显示来源优先级、互斥要求和空值处理，区分路径未走 | U、W、V，分支路径 |
| N16 | 回归 P2 | 依次引用已处理、待处理和已删除的文件 | 文件与列表类型核对，保留数量状态 | 补明确文件归属、允许格式及无效文件提示，核对处理状态 | U、V、知识库，文件归属 |
| N17 | 完善 P1 | 首条已有来源再看端口，后续规则切换会话后复查 | 空规则卡信息不足，显示作用域与规则数 | 明确首条来源与后续规则，区分重置、覆盖和局部，显示安全变更摘要 | U、session、V，会话声明 |
| N18 | 完善 P1 | 切换模型与 JSON，输入缺少必填键的文本 | 展示当前策略与声明字段，区分无结果与失败 | 核对切换策略后的隐藏值、必填与默认值，定位具体字段 | U、V，文件或受控请求 |
| N19 | 完善 P0 | 首次受控请求返回 503，下一次尝试前撤销目标 | 仅显示目标别名和方法，不显示地址、头或凭据 | 按授权展示正文模式、重试含义和上限，禁用无授权操作 | U、http、V，冻结授权 |
| N20 | 完善 P1 | 筛至零条再将首项传必填参数，另测稳定同分排序 | 核对文件列表与首尾类型 | 明确先筛后排再取及零命中的下游行为 | U、list、W，可选输出 |
| N21 | 完善 P1 | 设置固定 arguments，再试预测工具补事实与原数据同时汇入 | 固定 arguments 仍显示 source。区分参数口、依赖口及异常口 | 说明工具来源、当前许可和契约，映射到字段，展示失败与实际后备调用 | U、工具字段、W、R、contracts，发现记录 |
| N22 | 项目特有 P0 | 直接调评分或调输出，查临时 state 中的预测键 | 版本与语言模型易混，显示快照及训练标识 | 联动版本、标的、日期之后同步草稿，显示适用期、特征来源与合成状态 | U、V、prediction_catalog，调试标记 |
| N23 | 项目特有 P2 | 用错误来源时间和缺少可选资料两组输入 | 摘要核对错误范围与通过状态 | 固定说明需区分可选资料、必需字段与时点阻断 | D、R、workflow.py，任务表单 |
| N24 | 项目特有 P0 | 有评价定义时分别调归档、调下游及跑完整图 | 说明禁止单步与未提供定义的跳过 | 把评价定义、目标时点、基准与回执定位放在一起 | D、R、workflow.py，临时库 |
| N25 | 项目特有 P1 | 选择继承和指定工具，撤去本次许可 | 与普通工具区分，显示实际绑定或继承 | 说明本轮选择、授权来源、超时与失败策略 | D、R、dependencies，只读夹具 |
| N26 | 项目特有 P2 | 有无角色两轮，制造对立证据 | 核对模型摘要与实际执行状态 | 保留角色证据、缺失和分歧说明，显示资料与意见的区别 | D、R、角色汇总，多角色夹具 |
| N27 | 项目特有 P2 | 更换两种渲染器并移除序列 | 核对渲染器名称及无序列状态 | 说明时间轴、单位、观测与预测区别，定位图表预览 | D、R、渲染插件，合成序列 |
| N28 | 项目特有 P2 | 切换三种报告并回放以前的任务 | 核对格式摘要及报告是否生成 | 区分预览与对应历史原件，核对章节、引文、风险和图表入口 | D、R、report，原始产物 |
| N29 | 项目特有 P0 | 仅用合成训练事件，关闭模拟资料交付许可，检查通知参数 | 明确不支持单步，区分跳过、等待和模拟 | 展示通知开关、授权、角色与收件确认，不在卡片暴露地址 | D、U、delivery、R，审批和收件授权 |
| N30 | 项目特有 P2 | 任务库用另一身份重试，再尝试本地库空集与受限语句 | 卡片仅概述，核对来源、范围和数量，不泄露本机路径 | 按源分组，区分只读、上限和是否补充事实 | D、database、R，临时 SQLite |
| N31 | 项目特有 P1 | 删除四个上游引用之一或将旧 code.value 升级 | 显示有效同业数量和口径，避免误将目标计入同业 | 四项文本引用未纳入变更检查。补清单、单位、披露时点说明与排除明细 | U、升级、industry、V，样本口径 |
| N32 | 项目特有 P1 | 同 31 逐项覆盖五个字段，再移除清单内一条报价 | 展示缺报、排除和范围，不把样本写成全市场 | 五项引用漏检。说明交易日、快照、复权与有效清单 | U、升级、breadth、V，样本覆盖 |

### 未独立实现和不适用

- 扩展现有 input、llm、branch、template 及共享编辑器，分别解决表单预览、字段影响、整组排序、受限预览与定位。检索增加权限和适用范围说明，保留两类文本节点。
- 将单独的跨模态检索、外部 Agent 托管和文件传输作为需要新执行器及授权模型的候选，当前不放置可保存的假开关。多种定时规则需要调度器与时槽语义先行。
- 不适用的能力包括云套餐配额、通过公开链接审批、同图多入口竞速、任意网址取件、任意写库、关闭证书校验、执行用户 HTML、暴露私有推理。Dify 的 Workflow 与 Chatflow 按产品区分，项目的两种工作流按数据契约区分。对话、画布、调试及回放各有独立的权限与副作用边界。

## 端口与引用矩阵

每条边须能追到来源实例、出口、实际字段、目标实例和目标口。以节点配置为准动态计算，同名卡片不能互换。变量路径从实例 ID 开始，只有已支持路径的绑定或受限模板可以继续访问对象和数组。不把任意点号表达式当成已有的顶层字段。

| 来源与出口 | 取值 | 目标与基数 | 可用条件和动作 |
| --- | --- | --- | --- |
| entry.value → model.value | 执行依赖 | LLM 可有多条前置 | 消息用 entry.symbol、entry.question 引用文本，边本身不填充提示词 |
| entry.value → out.ticker | 旧缺省为 message，显式 field 指示真实字段 | 命名口按类型和必填校验 | 合法 0、false、空对象与空列表保留，缺失、null、空字符串与未执行分别核对 |
| model 的正常或 error 出口 | 声明字段或错误对象 | 只在匹配的路径上读 | 按实际命名避开内置名冲突，异常路不显示成功字段 |
| classify.case、branch.case | 默认传 label，也可显式选择已声明字段 | 只执行命中路，合流需匹配类型和互斥条件 | 重排用稳定 ID，default 单独核对，缺值判断不等同空字符串 |
| review.action、review.timeout | 动作文案、动作 ID 或已填写字段 | 表单值只在有人提交的出口可得 | 校验、选择器、实际运行和回放使用一致范围 |
| search.result、search.hits | 同一批授权分段列表 | LLM 与 Agent 通过上下文消费 | 每次交付前复查来源，不能借同源别名读取失效片段 |
| list.result、upload.files | list 或 file_list | 迭代列表单入，文件走文档提取，列表末项可空 | item、index 和 state、round 限子图。本机文件要检查所有者和处理状态 |
| plugin.value、empty、error | 整对象、命名响应或恢复信息 | 固定参数和逐项映射不再从 source 接收整对象 | 只沿命中出口取值，复用授权、发现记录与契约核验 |
| request → context → analysis → report → receipt | 预测业务对象和条件 | 同型传递、合法并行或互斥汇合 | 事实补充会改变状态，禁止有歧义的多来源覆盖。预检只说明可能性 |

## 正反例和验收账

每项共验创建、修改、保存、重新打开、上游供值、下游读取、事件与对应版本回看。入口查所供字段，终点查最终数据，禁止单步的节点查拒绝与整图隔离行为。场景名是复跑入口，前列为此次实际复测的浏览器场景。各执行路径与业务断言见验收记录和同名回执。回执键对应验收文档所列目录下的同名 PNG 和 audit.json 中的 panels 项。专项结果、额外用例、提交与未满足项随批次补录。

| 问题 | 正反例与验收条件 | 浏览器场景入口 | 基线截图和回执键 | 提交 | 当前结论 |
| --- | --- | --- | --- | --- | --- |
| N01 | 输入 A 与消息 B 传值，确认 0、false、空数组和对象，不接收跨人文件 | node-chain、input、node-returns、schedule、webhook、github-push、github-release | `var-input`、`pred-input` | 77a1ef2、9655c7f、27dbc9a、9d81242、0c0c89f | 变量与预测供值、合成入口、资料分组编辑、取消和重新授权均已验证 |
| N02 | 证券和问题到回环实际消息与命名结果，删字段定位，错误 Schema 走策略，撤权不出站 | node-chain、node-editing、node-ports、llm、knowledge-multi | `var-llm` | 77a1ef2、8648450、9db4dd0、0ac4e9f、526b5c8 | 结构化首链、多库链、命名出口、同名卡、版本和迟到结果已验证 |
| N03 | 多库去重、来源到模型和回复，空命中可解释，任一库越权失败 | node-knowledge、knowledge-multi、chat | `var-knowledge-retrieval-v2` | 297a650、ded3e45、44dd68e、8b0bdd9 | 多库授权、记忆过滤、空集、撤回与只含引用编号的旧记录已验证 |
| N04 | 单库文本及预测截止前后各跑，撤权与无结果分开，核对引用版本 | node-knowledge、node-prediction、knowledge-single、knowledge-time | `var-knowledge`、`pred-knowledge` | e3a1e8f、297a650、2d016bd | 两种流程已验，时间窗说明与资料不可用分开。预测侧见 58、knowledge-time |
| N05 | 两段回复按模板有序，失败重试无重复消息，自动触发拒绝 | node-returns、node-knowledge、llm、chat、knowledge-multi | `var-answer` | 9483fbe、06f3859 | 连续回复、单步隔离、重复提交与恢复已验证 |
| N06 | 字段 ticker 和 question 分别命中，嵌套与假值保留，重复名拒绝，无继续时不连 | node-returns、node-chain、human-output | `var-output` | b233f73、9483fbe、06f3859、2e27228、657b7bc | 具名行、类型默认、继续执行、多输出和两行说明回放已验证 |
| N07 | 工具失败、上限、取消、撤权，核对模型收到的资料及实际调用次数 | agent、node-prediction、prediction-agent、joint-review | `var-analysis`、`pred-analysis` | 3ce2a81、8faa078、6bd4877、e40ec4f | 通用策略、主分析、并行委派、错误发生与下游收到错误的时序和只读重放通过 |
| N08 | 两类加未命中各运行，改名和重排后核对每条连线与新旧运行 | node-routes、classifier、upgrade | `var-classifier` | 3e1fda7、c6c94e6、38e51c3、8664c44、bdaf1a8、0b3d348 | 未声明策略的旧版导入继续按关键词。显式模型、重排、旧图首屏及出口与回放通过 |
| N09 | 数值与文本误比拒绝。重排前后双命中、单命中与默认，查冻结图 | node-routes、node-ports、branch、input、revisions | `var-branch` | 3e1fda7、c6c94e6、38e51c3、16bbede、e23179d、0b3d348 | 类型、短路、可见范围、重排、默认出口、互斥汇合及旧版本已验 |
| N10 | 同一运行通过、退回、过期分别核对，重启和重复提交不重做，越权拒绝 | node-review、human-output、joint-review | `var-human` | 3e1fda7、c6c94e6、38e51c3、0b3d348 | 通过、退回、计时、路径实线及旧动作隔离已验 |
| N11 | 空列表、部分失败、并发保序、取消，重开不丢子图，项结果进入汇总 | node-repeat、repeat、subgraph、subgraph-default | `var-iteration` | 76af5e9、0c8cb4c、38e51c3 | 子图草稿、顺序、失败项与汇总已验 |
| N12 | 正常达标、上限、退出标记、跨图引用与取消，查逐轮结果 | node-repeat、repeat、subgraph、subgraph-default | `var-loop` | f8ce78e、0c8cb4c、38e51c3 | 初始化、退出、上限、取消和回放已验 |
| N13 | 命名输出传至下游，重复参数、返回异型、宿主操作、超限均拒绝 | node-transform、code-template、subgraph | `var-code` | 474c769、b6c7659、eba4a3b | 受限命名返回、行级诊断、重试与下游通过 |
| N14 | 条件、循环和转义预览等于实际值，缺变量和超长报出可修正原因 | node-transform、migration、code-template、input | `var-template` | 87e2261、b6c7659、36d62ff | 受限模板预览等于实际结果，缺失与限额已验 |
| N15 | 各出口汇合后值正确，空组、类型冲突、互斥冲突和不执行分支无残留 | node-routes、node-transform、input、data、branch | `var-aggregate` | c1675cf、7a25e15、466c681、0b3d348、1f8ec47 | 互斥、分组、对象与列表命中和空位已验。未走的输入标虚线，聚合卡按回执显示字段，旧任务缺记录时标明未知 |
| N16 | 合成文档和有序列表入提取器。未处理、空内容、删除及另一身份均验证 | node-sources、data、list、stock-research | `var-document` | d8ee0dd、4539791、eba4a3b、812e42a | 可读无正文保留来源并进空分支。空上传、撤回、截断及多文件顺序已验 |
| N17 | 本轮、会话、局部各测，批量顺序和重置可查，取消或其他会话无污染 | node-transform、session、subgraph | `var-assign` | 601c857、c1675cf、7a25e15、466c681 | 批量改序、暂存提交、重启和隔离通过 |
| N18 | 自然语言、JSON、空值、错误字段和默认处理，检查下游收到的类型和原因 | node-sources、http、data、code-template | `var-extract` | 79eceaa、9946411、eba4a3b | 模型和 JSON、缺失、类型、默认及下游通过 |
| N19 | 回环 503 后在授权有效时恢复，撤权或更换配置立刻停止。查日志脱敏、大小限制 | node-sources、http、validation | `var-http` | edd1a53、4466cd0、9946411、e40ec4f | 受控重试、撤权、解析与脱敏通过 |
| N20 | 混合与重复项、空集合、文件和类型错误，列表进入迭代并校验顺序 | node-transform、list、repeat | `var-list` | 2e34eaf、36d62ff、466c681 | 筛选、稳定排序、空首尾、类型拒绝及下游通过 |
| N21 | 主工具超时后走后备，空值分路，撤权和旧契约阻断，回放不增次数，预测汇合正确 | node-sources、tool-recovery、tool-fields、tool-mapping、contract-history、prediction-panels | `var-tool`、`pred-tool` | 4466cd0、9946411、eba4a3b、2d016bd | 映射、恢复、撤权与回放通过。预测六种只读检查见 58–59 |
| N22 | 直接和调下游零写入，正式一次，越权或失效版本拒绝，下游分数可查 | node-trained、model-services | `var-trained_prediction` | 1a0496e、81549f3、a0cb392、3d6e328 | node-trained 实跑，直接和下游调试不登记，整图与旧版重放、停用拦截已验 |
| N23 | 合法合成资料进入后续，未来来源、格式或错误序列阻断 | node-prediction、prediction-analysis、prediction-panels | `pred-validation` | 0263556、d441aa4、a9ebbf1、3e827f1、9d81242 | 预检无任务，错值可定位到原文和分组输入，迟到回执不写回 |
| N24 | 单步拒绝，调报告无新增，合成整图只归档一次，无定义跳过 | node-prediction、prediction-analysis、prediction-panels | `pred-forecast` | 1a0496e、2d016bd、a9ebbf1、97f0d72 | 单步及下游隔离、事前定义、时间边界、正式归档及复用通过 |
| N25 | 授权合成读取有事实，未选、撤权、超时与降级有独立回执 | node-prediction、prediction-agent、prediction-panels、finance-context-mcp | `pred-retrieval` | 8fd620a、b0ad24f、97f0d72 | 只读来源与使用单列，未选、超时和按授权取证可区分。保留同类输入 |
| N26 | 多角色相反证据、单角色缺失、无角色，核对最终报告来源 | node-prediction、prediction-agent、prediction-panels、joint-review | `pred-merge` | 8fd620a、99c080d、6bd4877 | 按来源节点比对原预测，排除冲突并记录共享证据，回放三路并行委派 |
| N27 | 同源序列更换渲染器后成图，缺序列和非法时点分别处理 | node-prediction、prediction-panels、prediction-analysis | `pred-chart` | 0263556、b0ad24f、6bd4877、9d81242 | 三组分项校验，条形与折线、空结果、区间、缩放和原件对照已验 |
| N28 | 核对三个渲染器与上游引用，坏输入拒绝，历史导出后调用数不变 | node-prediction、prediction-analysis、workflow-replay、prediction-panels | `pred-report` | c9c0e56、896fc4b、b0ad24f、97f0d72 | 三类报告布局及原件校验、历史重建标记、变更阻断与复核一致性已验 |
| N29 | 仅训练样例也受合成策略约束，未授权、重复和单步均无外发，模拟文件一次 | node-prediction、stock-research、prediction-review | `var-delivery`、`pred-delivery` | 1a0496e、c9c0e56、7d97187、3ad1d3f | 预测和回答分别走授权链。单步、撤回、重复与部分投递已验，仅本地模拟 |
| N30 | 临时只读库与任务库分别运行，上限与空集，非法语句或越权拒绝 | node-database、prediction-panels | `pred-database` | c946b55、d43524a、4b979d6、c92ded9 | 两类来源、计数、空集和路径遮蔽通过。延迟任务快照与报告原件在 node-database 已核对 |
| N31 | 有效中位数与百分点差，跨期、同业不足、重复和晚披露场景，重开引用一致 | node-samples、library、upgrade | `var-industry` | 7e3ce0b、06ba568 | node-samples 已验旧表、晚披露、截止不一致、排除详情、中位数及样本不足 |
| N32 | 上涨平盘下跌计数，重复、清单外、日期错、缺报与零有效，重开引用一致 | node-samples、library、upgrade | `var-market_breadth` | 7e3ce0b、06ba568 | node-samples 已验旧表、错日、复权、缺报、重复、零有效及完整清单 |

## 变体与历史卡片

| 编号 | 变体 | 真实契约与正反例 | 复跑入口及重点 |
| --- | --- | --- | --- |
| T0 | manual | 画布与对话按同一字段约束供值，预填不能当秘密 | input、node-chain、chat，校验错误回原字段 |
| T1 | schedule | 每日 HH:MM、时区、消息、资料范围。错过超过 900 秒不补跑，核对暂停和版本 | schedule，模拟时钟，拒绝不可执行频率 |
| T2 | integration | GitHub push 按仓库与分支，release 按事件，回调体上限 1 MiB | github-push、github-release，错仓、错分支、重复及测试隔离 |
| T3 | webhook | 签名 JSON 上限 16 KiB、时间窗 300 秒，绑定版本与事件去重 | webhook，错误签名、内容类型、过时和密钥脱敏 |
| F1 | prediction_check | 检查预测周期、模型与置信度。0 不能变为无数据 | prediction-panels、test_workflow，查 confidence |
| F2 | facts_audit | 已验证来源与观测时刻。缺事实时区分未就绪 | 同上，查 sources、tool_ready 和反向出口 |
| F3 | series_audit | 序列覆盖、来源和单位。无序列不编造点 | 同上，查单位和点数 |
| F4 | forecast_history | 本人同模式、标的和合成口径内最近历史。不混入未来记录 | 同上，查 row_count 和截止 |
| F5 | forecast_performance | 同批可比评价与配对误差，样本充分才补事实 | 同上，查 paired_count、空历史和条件汇合 |
| F6 | mail_check | 仅预检通知、授权与模拟策略 | 同上，查授权数及未生成邮件 |
| L1 | model | 旧模型配置保留，核对当前可用模型后显式替换 | migration、upgrade，不能自动切成 LLM |
| L2 | trained | modelVersion 和配置保留，重新选择训练版本和快照 | migration、model-services，不能以旧名执行 |
| L3 | review | 旧复核卡保留条件与连线，改为有执行器的合法步骤 | migration，不能复用旧批准 |
| L4 | custom | 保留旧信息，未知业务语义需选择受支持的节点 | migration，不能按任意脚本执行 |
| L5 | 未知或缺失 type | 目录仍可列出，保留可修复信息。错误的 system 标记不得执行默认模板 | migration、upgrade、workflow-replay，修复并另存，不改旧快照 |

### 跨节点问题

| 编号 | 优先级与证据 | 操作和验收 |
| --- | --- | --- |
| X1 | P0，D165、193、930、2731。导入标记 system 的自定义图可能提交为默认系统流程。旧配置清理会静默删业务键 | 区分官方模板和导入副本。保留非敏感业务值，敏感内容提示和拦截。未知卡禁止试跑 |
| X2 | P0，D756、835、940。撤销导入只回图，未应用的编辑丢失。存储失败也未可靠反馈 | 导入和复制前保存与撤销共用编辑快照，存储失败显示恢复办法。不能覆盖其他版本或所有者 |
| X3 | P1，D588、626、3553。数据边中插 template 导致目标 ticker 挂到错误的节点，分支会自动取默认或第一路 | 插入、替换与删除先核对两端，唯一时重连，多解选择或取消。撤销恢复端口、位置及参数 |
| X4 | P1，U194、D3558。两张同名卡的变量无 ID，库中搜 if、行业、market_breadth 无结果 | 按名称、类型、别名和用途搜索。候选按可达性和类型筛选，给出稳定标识、范围和失效修复入口 |
| X5 | P1，D2242、R279、U776。草稿和历史同 ID，动态预览只识别部分出口，迟到响应可覆盖当前编辑 | 读取按所有者、模式、流程、版本、节点和当前请求核对。回放保留当时名称和路径，缺少运行证据注明未知 |
| X6 | P1，workflow-canvas-ui.js 289、360、413。框选已能移动和删除，复制仍只取单卡 | 重建所选节点、边与内部引用，保留合法外部来源，同一操作撤销，不跨身份粘贴 |
| X7 | P2，面板实测。库展开可挡住入口，部分校验只在表单底部，状态大量依赖小图标 | 画布聚焦、明确状态、校验导航、可见焦点、可触达的最后一项与键盘返回，复核深浅主题及十个宽度 |
| X8 | P1，收尾回归新增。见 `run-kv1s24hj/chat/failed.png` 与 `np-retry-red.log`。已取消的预测对话先显示终态，工作线程尚未退出，即时重试偶发 BUSY | `orchestrator.py` 在旧线程退出时通知，`workflow_chat.py` 在等待后复核版本。用 `test_workflow_chat` 强制保留收尾窗口，再用 `chat` 复测恢复与刷新 |
