# 知识库产品化升级交付报告

2026-12-22 至 12-23 · Stock-Research-Workbench · 本地独立分支 `codex/knowledge-upgrade-20261222` · 比较基线 `ff71b8e`

本轮沿用项目的 SQLite、受保护原件、FTS5、向量索引、独立入库进程和现有工作流。用户可以从目录找出失败任务，修改文档并发布新版本，用同一问题比较多库和不同期间的证据，再沿报告引用核对当时版本。发布失败不会把半成品设为活动版本。此次只操作合成工作区，现有控制台没有切换到新代码。

最需要区分的两个结果是**能回到原文**和**原文能回答问题**。六组合成题中 103 条返回引用均可定位，85 条符合题目标注。独立核验仍有 2 道无答案题误召。真实本机模型完成向量化、带引用问答、专业流程对话与原版本回查。独立核验的 22 道题再做问答，两次误召均在发送前拦下。有答案的 12 题中生成了 11 个切题回答，另 1 题只输入“锌”时模型拒答。专家、角色及工具联动使用受控模型和本机测试进程。没有评判生产模型的投资分析能力。

先看[28 条最终验收结论](knowledge-enhancement-acceptance.md#最终验收逐项核对)与[自动化检查源码](knowledge-enhancement-acceptance.md#自动化测试对应表)。实测数据见第 5 节，测试命令和离线验收页见第 6 节，启动和复核路径见第 8 节。

配套材料见[官方对照与复现清单](knowledge-enhancement-audit.md)、[方案与进度](knowledge-enhancement-plan.md)、[分阶段记录](knowledge-enhancement-acceptance.md)、[评测方法和失败样本](knowledge-retrieval-quality.md)、[文档操作](private-knowledge.md)、[解析边界](knowledge-parsing.md)、[模型、角色与工作流示例](knowledge-modes.md)。下文的相对路径均从本次工作树根目录计算。

## 1. 官方调研结论

2026-12-22 经 gstack `/browse` 读取官方发布、产品指南、配置和操作说明。[Dify 1.21.0](https://github.com/langgenius/dify/releases/tag/1.21.0) 的自托管发布与 [Dify Cloud 的经典库和 Agent 库](https://docs.dify.ai/zh/cloud/use-dify/knowledge/overview)分别核对。[RAGFlow v1.1.0](https://github.com/infiniflow/ragflow/releases/tag/v1.1.0) 采用稳定版本说明，[未指定版本的入口](https://ragflow.io/docs/)当时指向 DEV。未登录商业账号，也未把云端配额或开发版能力视为本机功能。

| 参考范围 | 官方资料 | 本项目采纳与取舍 |
|---|---|---|
| 目录与管理 | [Dify 管理](https://docs.dify.ai/en/cloud/use-dify/knowledge/manage-knowledge/introduction)、[RAGFlow 目录](https://ragflow.io/docs/v1.1.0/dataset_list_and_creation)、[文档批量管理](https://ragflow.io/docs/v1.1.0/files_dataset_document_management) | 卡片显示活动文档、分段、模型、最近变化与异常。归档可恢复，仅允许删除空的自建库。继续分开本机和私有范围。 |
| 导入与处理 | [Dify 流水线](https://docs.dify.ai/en/cloud/use-dify/knowledge/knowledge-pipeline/readme)、[分段与清洗](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/chunking-and-cleaning-text)、[RAGFlow 解析配置](https://ragflow.io/docs/v1.1.0/dataset_configuration) | 先选来源，再按件预览、核对元数据和确认导入。结构化行保留表头与单位。无文字层 PDF 明确提示先做 OCR。 |
| 版本与队列 | [Dify 文档维护](https://docs.dify.ai/en/cloud/use-dify/knowledge/manage-knowledge/maintain-knowledge-documents)、[索引维护](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/maintain-knowledge-base)、[RAGFlow 分段管理](https://ragflow.io/docs/v1.1.0/chunk_parsing_results_and_knowledge_fragment_management)、[任务日志](https://ragflow.io/docs/v1.1.0/dataset_logs) | 编辑派生新版本，原引用不漂移。进程可停，任务可取消或重试，重建未完成时原活动代保留。 |
| 检索与排序 | [Dify 索引](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/setting-indexing-methods)、[元数据](https://docs.dify.ai/en/cloud/use-dify/knowledge/metadata)、[RAGFlow 检索测试](https://ragflow.io/docs/v1.1.0/retrieval_testing)、[元数据管理](https://ragflow.io/docs/v1.1.0/metadata_management) | 区分候选数与最终条数、向量相似度与融合分。检索之前限制时间和权限。可选规则重排留在本机，默认关闭。 |
| 应用与验证 | [Dify 知识检索节点](https://docs.dify.ai/en/cloud/use-dify/nodes/knowledge-retrieval)、[质量测试](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/test-and-tune)、[RAGFlow 组件](https://ragflow.io/docs/v1.1.0/basic_component)、[分支](https://ragflow.io/docs/v1.1.0/flow_components) | 保留节点、变量和版本回放，增加无证据分支示例、实际输入与来源核对。预测时点、角色授权和预算按本项目约束执行。 |

完整的 15 项[功能对照表](knowledge-enhancement-audit.md#官方依据与适用范围)另列基线差距、依据和优先级。用户提出的 OCR、自动同步和单独的模型重排服务都涉及新依赖、数据流或费用，本轮取舍见第 9 节。

## 2. 项目原有不足

[逐项复现清单](knowledge-enhancement-audit.md#问题清单)保留原问题、触发条件、风险、技术依赖与验收口径。这里按严重程度归纳。

| 级别 | 编号 | 可观察的问题 |
|---|---|---|
| P0，8 项 | 001–008 | 跨行表格或父段带入未来资料。指定当日日期绕过实时上限。A2A 历史任务未完整复核。撤回后仍可能送入下一轮或汇总。工作流将资料当成指令或在暂停后复用。正文可混入虚构引用。导入清单丢失时间更正。重建中断可能留下在建状态或过期认领。 |
| P1，8 项 | 009–016 | 财报主体、章节和数字格式丢失。预览与实际结果不符。弱词和主体压过主题。检索难以解释。文档与分段缺少可逆维护。目录难以找出异常。批量导入无法逐件核对重要属性。普通分析、专业节点和角色的资料范围不一致。 |
| P2，1 项 | 017 | 原留出集已经 17/17，仍未揭示新增财务负例中的 13 道误召。缺少横向排名、误召、切题性和性能对比。 |
| P3，1 项 | 018 | 扫描件、多栏版面、跨机器同步、独立图谱及超大规模向量检索缺少实证和运维前提。已做单机规模实验，其他部分延期。 |

## 3. 逐项改动与验收

以下 `K/` 指 [private_knowledge](../src/stock_predict_mailer/private_knowledge/)，`C/` 指 [control](../src/stock_predict_mailer/control/)，`W/` 指 [浏览器源模块](../src/stock_predict_mailer/control/web/modules/)。测试文件位于 [tests](../tests/)。同一条链路涉及多个文件，末节列完整范围。

| 编号与原问题 | 修改与原因 | 主要文件 | 用户效果与验收依据 |
|---|---|---|---|
| 001 表格读到次日数据 | 规范表头并保留结构化行，解析独立声明和短句。章节、父段、跨页表格和关系按有效时点筛选。对未绑定声明的旧分段回读表头。 | `K/parsing.py`、`availability.py`、`financial.py`、`document_formats.py`、`service.py` | Markdown、HTML、CSV、父子段和问答日期边界回归通过。4 月 19 日查不到 20 日可用的年报。 |
| 002 当日查询可以看到未来时分 | 统一计算实时、预测、评分快照和显式条件的较早上限。精确时点下同日仅有日期的资料不作为已知事实。 | `C/knowledge_scope.py`、`workflow_knowledge.py`、`workflow_tools.py`、`a2a.py` | 跨日、跨年、UTC 偏移、当日和训练快照用例通过。专业流程的上游评分时间继续限制下游检索。 |
| 003 A2A 跨角色或撤权后读取 | 检查角色、任务归属、资料身份和一级域，返回时再检查。读、取消和轮询不扩大权限。 | `C/a2a.py`、`tests/test_a2a_knowledge.py` | 默认拒绝、合法域、身份隔离、任务回读及撤销用例通过。 |
| 004 多次调用复用失效授权 | 将证据和接收配置绑定到本轮。主分析、重试、分工、汇总及报告前复核，阻止同一模型 ID 更换服务后沿用旧确认。 | `C/orchestrator.py`、`models.py`、`role_tools.py`、`knowledge_scope.py` | 首次发送后撤权不再交给下一接收方。实际回环请求去向和报告发布均有断言。旧页面确认返回 `MODEL_PROFILE_CHANGED`。 |
| 005 来源内容进入指令或工具 | 追踪来源及派生变量，限制跨轮保存。把私有文本放在参考资料中，模型选择工具时隔离原文，恢复和重试时重新核对来源。 | `C/workflow_llm.py`、`workflow_agent.py`、`workflow_values.py`、`workflow_runtime.py` | 人工暂停期间下架、系统消息引用资料、工具参数和多轮复用回归通过。只读工具仍能与证据共同参与最终分析。 |
| 006 正文含无效引用 | 核对结构化来源、段落和正文编号，按角色许可的证据白名单校验。无可用证据跳过生成。 | `C/knowledge_rag.py`、`expert_tools.py`、`agent_service/agent_review.py` | 正文额外引用 `[S99]`、跨角色引用和伪造工作流来源均被拒绝。此检查不能代替人工判读原文。 |
| 007 同字节时间更正丢失 | 去重同时考虑内容、分段和业务元数据。预检与执行共用规则，拒绝重复列和不一致输入。 | `K/importer.py`、`service.py`、`sources.py` | 完全重复输入可复用。时间、来源或标签变化会按规则创建新版本。补标新增独立修订时刻。 |
| 008 中断和旧任务覆盖 | 持久化认领、进度和索引代。工作进程处理长任务时继续心跳。分批核对授权和配置，过期、取消、失败的任务不可发布。 | `K/worker.py`、`indexing.py`、`management.py`、`service.py` | 503、第二批向量缺失、锁冲突、取消和重启恢复通过。失败时仍能核对原活动索引，恢复后 35 段全文和向量均通过校验。 |
| 009 数字或主体错配 | 去重保留章节和位置，避免新表继承旧表头，保留编码前导零、百分比、单位及字段。对可识别的同口径数值给出两份原件。 | `K/financial.py`、`document_formats.py`、`parsing.py`、`W/knowledge.js` | 两公司、两年度、同比、金额、跨库差异和原始行通过。跨期数字未误判为同一期差异。 |
| 010 预览与发布不一致 | 共用清洗、切分和输入校验。保留来源位置，问答需配对，孤立提问仅供浏览。 | `K/sources.py`、`parsing.py`、`W/knowledge-import.js` | 清洗为空、损坏、超限、长链接、编号错配和跨行问答测试通过。扫描件须另做 OCR。 |
| 011 误召和错主题 | 规范词与别名，辨别主体、期间、指标、时长和内容支持。先过滤，再按关键词、向量和可用关系合并。 | `K/aliases.py`、`companies.py`、`query.py`、`retrieval.py` | 财务组 29→42/42。独立核验 17→20/22，两个未解决的错主题案例见第 5 节。 |
| 012 检索设置难核实 | 开放组合条件、候选上限、两类阈值、纯向量和本机重排。显示信号、名次、耗时、降级及历史条件，分开检索、规则汇总与生成。 | `C/server.py`、`W/knowledge-controls.js`、`knowledge.js`、`K/retrieval.py` | 浏览器核对请求、历史回填和实际排序。相同问题按公司、期间与截止日可区分。无结果时可查原因。 |
| 013 资料只能查或删除 | 暂停和恢复与下架分开。编辑、拆分、合并、标签修订和重解析均派生版本，禁止把不同结构的行随意拼接。 | `K/revisions.py`、`management.py`、`W/knowledge-documents.js` | 新版 38.88 亿元，原报告仍指向 28.65 亿元。重解析、取消、旧版本竞争、暂停、撤回和原件校验均有测试。 |
| 014 异常不易发现 | 增加目录统计与筛选、文档分页、详情、版本和队列。用实际心跳和索引状态驱动操作，补足键盘、窄屏与会话恢复说明。 | `W/knowledge.js`、`knowledge-documents.js`、`knowledge-workbench.css` | 切库、刷新、帮助返回、Esc、任务进度及六种视口双主题通过。重启控制台后旧会话明确提示整页刷新。 |
| 015 批量导入元数据不足 | 六步向导支持逐件标签、时间、预览、回退、规则复用和分项恢复，防止错误输入整批丢失。 | `W/knowledge-import.js`、`knowledge-import-fields.mjs`、`knowledge-import-flow.css` | 关闭进程排队、部分失败、重复输入、晚到回执、刷新后重试和来源预览通过。第三方来源用受控响应。 |
| 016 各入口权限与调试不一致 | 普通分析加多库和证据预览，角色只获选定子集。专业节点复用过滤与排序，报告对比检查两边来源。 | `C/knowledge_scope.py`、`workflow_knowledge.py`、`report_comparison.py`、`workflow-knowledge.js` | 实际检查主分析、预测、风险、汇总消息和只读 MCP 回执。专业单节点、分支、合并、保存和历史重放通过。 |
| 017 旧样本覆盖不足 | 保留旧样本，新增财务、变形、排序和独立核验四组数据，核对 K 指标、引用来源、误召和时延。 | `K/evaluation.py`、`scripts/benchmark_knowledge_quality.py`、`examples/knowledge-eval/` | 见下文的固定输入对照。生成模型事实忠实度不在该分数内。 |
| 018 大规模和可选能力 | 保留本机精确检索，先测读取、内存和重建成本。OCR、独立图谱和自动同步需要数据与部署依据。 | `scripts/benchmark_knowledge_scale.py`、[实施方案](knowledge-enhancement-plan.md#中长期取舍) | 单机合成规模测试已完成，未引入上述服务。P3 仍为延期。 |

### 模型与浏览器联调中补充的修复

集成验证期间还记录了[十项具体问题及复现条件](knowledge-enhancement-audit.md#集成验证追加问题)。019 至 021 对应下文的诊断、引用和示例，022 至 024 对应第 6.4 节的披露日期、数值配对和设置恢复，025 至 026 涉及报告提示和按角色定位原件。027 与 028 修正了多库名次和窄屏提交后的结果定位。它们与原问题交叉，单独跟踪。

本机模型可以从一段年报摘取数字，却可能不能生成有效的股票预测结构。原流程把两种能力合在一起，导致预测失败的模型也不能用于带引用问答。`C/ollama_models.py` 和 `C/model_catalog.py` 增加独立的知识问答检查。默认导入的模型先用合成片段检查回答格式和引用。检查通过后，`C/models.py`、`C/knowledge_rag.py` 与 `W/knowledge.js` 在选择和实际请求时核对同一个用途。模型目录与设置页保留每项测试结论。实际资料不会为格式探测重复发送。第 6.3 节记录了一次问答成功、预测仍被拦截的实测。

浏览器复测还发现，收起引用再展开会复用此前的段落。现在收起即清空，展开时按原库、原版本重新验证权限和来源。`tests/browser_knowledge_general_rag.js` 在两次展开间下架来源，确认不再显示原内容。

协作报告中的“证据不足”曾被写成角色执行失败。`C/web/app.js` 和 `W/role-tools.js` 现在根据实际回执标明原因。「分工与引用」加入「查看来源定位」，按当轮所选库、提交与报告中的角色授权、实际使用的引用和版本生成入口。点击后由服务端核对当前权限。旧报告信息不够时保留编号，不猜库。`W/knowledge.js` 还区分了停用可查历史、下架撤回和整库归档。

在 `C/knowledge_rag.py` 与 `C/knowledge_support.py` 中，直接问答增加了三项核对。明确问时长、钟点时先看可发送的片段中有没有对应的内容。生成后逐段检查所引原件能否支持标注的披露时间、可用时间、金额和比例。检查数值附近可识别的年份和指标。对只含一个数值的短答，还会参考问题里的明确标注。模型返回输入材料的整组字段或错误编号时，不展示为答案。只有一个片段且未询问出处时，减少交给模型的文件和位置字段，引用仍在服务端绑定原件。不会多请求一次模型。

专业示例在首次实测时，回答内容正确，模型却没有抄全来源编号。空命中也消耗了一次生成请求。`examples/workflows/knowledge-rag.json` 现在用条件分支直接处理空命中，并用模板附上通过入模复核的来源。专业流程对话通过 `workflow-knowledge.js` 和 `W/workflow-chat.js` 呈现正文和来源卡。只有和一份完整入模记录的库、文档、版本、哈希、编号及文件名一致时，页面才会用该记录建立引用入口。不同角色的记录不能拼在一起。原始输出随时可以展开。

## 4. 功能完成度

表中的“通过”指第 6 节所列环境与样本。生产密钥、真实私有资料、外部付费服务和跨系统部署不在验证范围内。

| 功能模块 | 原有状态 | 优化内容 | 当前状态 | 测试结果 |
|---|---|---|---|---|
| 目录与范围 | 多库可用，状态分散 | 搜索、统计、状态过滤、归档恢复、安全删除空库 | 已实现 | 空库、新建、归档、跨身份、并发切换通过 |
| 文档管理 | 单版查看与移除 | 版本、格式标记、排序分页、按状态批量操作、详情上下文 | 已实现 | 搜索、标签、批量启停和旧版定位通过 |
| 分步导入 | 有向导，逐件信息有限 | 六步核对，预览、保存规则、部分失败恢复 | 已实现 | 本地多文件、模拟来源、离线入队、刷新通过 |
| 文档解析 | 常用格式已有，部分表格错配 | 财报与公告、问答、表头、标题、位置和数字格式 | 有文字层时可用 | 解析、异常、长文与时间回归通过。OCR 未集成 |
| 分段维护 | 以查阅为主 | 编辑、拆并、启停、重解析和人工修订时点 | 已实现 | 旧引用、冲突、损坏原件和不兼容合并检查通过 |
| 队列与索引 | 已有进程和切换 | 心跳、任务进度、取消、失效处理、校验及重建 | 已实现 | 本地真实向量、受控故障、重启和回滚通过 |
| 检索与排名 | 词法和自动模式 | 纯向量、联查、条件交集、可诊断排名、本机重排 | 已实现 | 见第 5 节。独立核验仍有 2 道误召 |
| 汇总及回答 | 已有证据和引用 | 可比字段差异、正文编号、接收方确认、时间与金额核对 | 本机生成和受控测试均已执行 | 问答与预测资格分开，验证伪引、撤回和历史。独立 12 题正例中有 1 次模型拒答，10 题负例均无生成 |
| 普通分析 | 单库授权 | 多库、预览、预测时点、逐角色分配、历史回看 | 已实现 | 普通报告、历史原版、草稿重新授权通过 |
| 专业流程 | 已有可视化节点 | 统一查询条件、分支、时点、运行证据和帮助返回 | 已实现 | 单节点、LLM、Agent、多库、预测复核及回放通过 |
| 专家、工具及 A2A | 有分工和工具权限 | 限定每轮资料、复检工具与授权、双报告来源对照与按角色查原文 | 已实现 | 本机 MCP、跨库角色引用、回环请求、域过滤和拒绝路径通过 |
| 使用指引与迁移 | 分散在若干章节 | 六章站内帮助、双语入口、示例和隔离恢复演练 | 已实现 | 指引跳转、备份校验、旧程序重新打开通过 |
| 其他服务 | 无独立 OCR 与图数据库 | 维持可选依赖，记录引入条件 | 延期 | 不列为已验收功能 |

## 5. 检索质量与性能

### 5.1 同一提交基线、输入和参数

在 Windows 10.0.26300、Python 3.11.15、SQLite 3.53.1 上，使用本机 Ollama 的 `embeddinggemma:latest`（768 维），真实向量入库和查询。基线与工作树共用脚本、合成文档、查询、顺序和标注。原提交导入路径与工作树分开，189 个包内 Python 文件统一换行后与 Git 内容一致。六组摘要一致。自动模式，K=3，重排关闭，每题 3 次。命中、误召和引用只计一轮。延时统计包含检索和跨库合并，排除导入、判分与原文核验。

主集有两个库、22 个文档版本、26 道正例和 16 道应零命中题。标注有 30 个目标，含多目标问题。下表的时延取同脚本最终对照，两轮均与其他回归测试并行。

| 财务组指标 | 原提交 | 工作树 | 变化与解释 |
|---|---:|---:|---|
| 通过问题 | 29/42 | 42/42 | 增加 13 题 |
| Recall@3 | 1.0000 | 1.0000 | 目标覆盖保持不变 |
| Precision@3 | 0.3846 | 0.3846 | 正例按 26×3 个位置计，30 个目标均命中 |
| MRR | 0.9423 | 1.0000 | +0.0577，首个相关文档排名改善 |
| nDCG@3 | 0.9574 | 1.0000 | +0.0426，多目标顺序改善 |
| 负例误召率 | 13/16 | 0/16 | 从 81.25% 降到 0% |
| 引用原文与版本核验 | 93/93 | 32/32 | 均为 100%，无失效来源 |
| 切题引用 | 30/93 | 30/32 | 32.26% → 93.75%，减少无关片段 |
| 未来资料越界 | 0 | 0 | 此组均未检出，跨行时间问题另设回归用例 |
| 平均检索耗时 | 193.66 ms | 154.86 ms | 减少 38.80 ms |
| P95 | 246.31 ms | 260.16 ms | 增加 13.85 ms，各取 126 次中第 120 个值 |

修改前首次留档的均值和 P95 为 157.89 / 127.47 ms，基线有三次超过两秒。独立集成复跑为 75.57 / 105.49 ms。命中结果可复现，实时负载、模型驻留和冷启动影响时延，不能据此宣称稳定提速。复核过程见[质量报告](knowledge-retrieval-quality.md)，可直接查看[脱敏指标与未通过的题目](knowledge-benchmark-results.json)。

### 5.2 扩展验证与失误

| 题集 | 原提交通过 | 工作树通过 | 原提交误召 / 负例 | 工作树误召 / 负例 |
|---|---:|---:|---:|---:|
| 财务 | 29/42 | 42/42 | 13/16 | 0/16 |
| 通用 | 9/11 | 11/11 | 2/5 | 0/5 |
| 原留出 | 17/17 | 17/17 | 0/8 | 0/8 |
| 排序，K=3 | 10/10 | 10/10 | 无负例 | 无负例 |
| 变形 | 16/24 | 24/24 | 8/9 | 0/9 |
| 独立核验 | 17/22 | 20/22 | 5/10 | 2/10 |
| 合计 | 98/126 | 124/126 | 28/48 | 2/48 |

- 78 道正例、48 道负例。两版各执行 378 次，均无向量错误或测得的未来越界。原文核验由 228/228 变为 103/103，切题的 85 条全部保留。不同难度题集的合计用于核对总量，不能外推为用户私有库正确率。
- 单独用 K=1 重新检验 10 道排序题。原提交 3/10，当前融合 8/10，开启 `rerank=local` 后 10/10。此次开关对照的均值为 172.21 / 194.14 ms。重排只改变入选候选的顺序，不保证找回漏召。
- 独立核验在核心规则确定后固定。`warranty` 问设备保修期限，返回同一公司的软件支持服务期。`opening` 问剧厅周末开演时间，返回场馆维修公告。重排仍未解决。保留这两道题和原标注，没有对具体题目编写特判。
- 显式关键词模式在原留出 17 问中通过 12 问。财务纯向量 38/42，自动降级为无向量时 40/42。关系问题、跨语言和短词仍需结合实际库验证。

补齐披露日期和问答检查后，用空库运行两轮。补上年份与指标配对后，再次独立运行一轮。每轮 378 次，与 `final-verify.json` 比对，六组题除耗时外记录一致，向量错误和未来越界均为 0。另行运行的 `benchmark_knowledge_recall.py` 保留了原始向量相似度。以参照轮和复测三轮为序，自动检索均为 17/17，关键词均为 12/17。对齐临时目录、身份和文档随机编号后，文档、分段、名次、融合分数与判定均一致。自动检索 10 条相似度相对参照轮最大绝对差为 0.001266，后三轮彼此完全一致。自动检索四轮平均耗时分别为 184.15、202.16、239.03、190.46 ms，P95 分别为 335.33、285.14、277.53、217.65 ms。每轮单独由逐题计时核算。

暂停其他大型测试后重新入库四次，每轮 378 次查询。以同脚本前轮为参照，旧版两轮分别有 6 道、8 道题的次序或入选文档变化。旧版同分时以随机生成的版本 ID 排序，`collision` 的第三条结果发生替换。工作树两轮 126 题逐题比对，排除耗时后均无变化。通过量、误召和引用核验均复现。保持相同入库次序是该结论的条件。补上 PDF 及北京时间边界后，用本机模型再执行 378 次，六组 126 题除耗时外逐项一致，未见向量错误和未来越界。

| 顺序 | 原提交 A1 | 工作树 B1 | 工作树 B2 | 原提交 A2 |
|---|---:|---:|---:|---:|
| 财务平均 / P95 ms | 194.94 / 241.31 | 161.81 / 243.42 | 148.72 / 221.54 | 206.05 / 276.12 |
| 全部平均 / P95 ms | 187.38 / 230.57 | 166.32 / 231.29 | 163.19 / 224.96 | 198.64 / 259.56 |

### 5.3 单机资源开销

32 份 CSV，每份 96 行，共 3,072 段。两版使用相同的 768 维合成单位向量，隔离模型推理成本。相同输入、每项预热一次后测 10 次，混合查询确保命中最后一个目标行。内存为另一次查询的 Python 分配峰值。

| 操作 | 原提交 | 工作树 |
|---|---:|---:|
| 文档首页，均值 / P95 ms | 14.71 / 15.76 | 6.43 / 6.86 |
| 关键词，均值 / P95 ms | 47.28 / 53.60 | 44.22 / 53.90 |
| 混合，均值 / P95 ms | 369.06 / 388.73 | 210.02 / 220.93 |
| 按主题过滤后混合，均值 / P95 ms | 65.24 / 78.96 | 31.65 / 34.38 |
| 混合查询峰值 | 96.42 MiB | 32.38 MiB |
| 入库与发布，单次 | 2,244.70 ms | 2,201.52 ms |
| 重建，单次 | 296.27 ms | 562.38 ms |

主要收益来自先确定当前页再读取统计、提前排除无资格的向量和减少临时对象。重建增加逐批复核和进度落盘，耗时多 266.11 ms。两版都是 192 批，每批最多 16 段。该结果只代表此规模，不能当作模型吞吐或线上服务承诺。

把文档数扩大到 128 份，两个版本都完成了 12,288 段和对应向量的校验。两版各执行 768 批。混合均值从 3,010.82 降至 2,031.33 ms，P95 从 3,116.08 降至 2,154.95 ms。Python 分配峰值从 385.28 降至 129.25 MiB。限定主题后，工作树均值为 265.29 ms。重建耗时从 2,986.60 增至 4,528.50 ms，建议把大库全量重建安排在低使用时段。两组均使用合成向量，详见[同输入规模复测](knowledge-retrieval-quality.md#本机规模与资源开销)。

### 5.4 保留原段落与语义分段试验

**本轮继续提供通用、标题、父子、财报、问答五种分段方式。** 另试了相邻句向量切分。在这些短文中，先保留段落能让使用者更容易找到完整、单一主题的材料。无换行时，按相邻句相似度切开，有时会把金额和解释、年份和变化拆散。语义分段没有加入控制台。

该试验独立于前述 126 题。在 16 份合成中文材料中，12 份各有三个主题，4 份为单主题对照。每份 9 句，共 144 句、128 个候选边界，其中 24 处应该切开。每个主题各问一个需要跨句证据的问题，共 40 题。标注要求覆盖整段，严于“找到了某个数字”。先锁定材料、问题、标注、阈值和计算方法，模型和样本未用于改动本轮检索规则。

- 两个参照都使用本项目 `parse` 和 `clean`，通用模式、1,600 字符上限。保留原段落时，换行与主题完全对齐，代表理想输入。去掉换行时，每份短文都能装进一段。
- 额外试验在去换行文本的句号处比较左右各一句或各至多两句。余弦低于阈值就切分，主条件 0.65，另测 0.50、0.80 和固定选最低两处。两轮均由本机 CPU 上的 `embeddinggemma:latest` 经项目向量适配器产生 768 维向量。向量按文本去重，每轮 29 次请求、398 条不同输入，包含所有方案和问题。候选位置检查本身在单句模式用到 144 条输入，双句模式 160 条。结果段与判断边界可复用相同输入，不能简单相加为额外的服务调用次数。
- 每个问题在该方案全部分段中按余弦排序，相同分数按文档编号和起句位置处理。比较完整主题是否全在首条、首条是否恰为该主题、前三条合起来能否覆盖整段。切分 F1 为两倍正确边界数除以预测与标注边界数之和。只测切分及纯向量排序，未使用生产混合检索、权限过滤、重排或回答生成。

| 表示或切分方案 | 段数 | 误切 / 漏切 | 切分 F1 | 首条取全 / 40 | 首条仅含完整目标段 / 40 | 前三条合并取全 / 40 |
|---|---:|---:|---:|---:|---:|---:|
| 保留原段落 | 40 | 0 / 0 | 1.0000 | 35 | 35 | 40 |
| 去掉换行，整篇一段 | 16 | 0 / 24 | 0 | 40 | 4 | 40 |
| 相邻单句，0.65 | 144 | 104 / 0 | 0.3158 | 0 | 0 | 8 |
| 相邻双句，0.50 | 118 | 79 / 1 | 0.3651 | 4 | 4 | 16 |
| 相邻双句，每篇取最低两处 | 48 | 22 / 14 | 0.3571 | 22 | 7 | 32 |
| 补充对照，每三句一段 | 48 | 20 / 12 | 0.4286 | 22 | 13 | 36 |
| 补充试验，相邻单句，每段至少两句 | 38 | 10 / 12 | 0.5217 | 24 | 14 | 39 |
| 补充试验，相邻双句，每段至少两句 | 55 | 27 / 12 | 0.3810 | 19 | 11 | 33 |

看到主条件切开每个句号后，另做后三行的探索性对照。为每份材料用其余 15 份在 −0.20 至 0.80 之间按 0.01 步长选择切分 F1 最高的阈值，要求每段至少两句。对一篇文章，选择“阈值减余弦”之和最大的可行边界集合。相邻单句入选阈值为 0.31 或 0.32，仍拆开了 4 份单主题对照中的 1 份。额外两轮各新增 11 次请求、173 条不同的文本输入，复用对应首轮的边界相似度。两轮的切点、逐题前三条顺序、汇总数字均一致。该补充分析使用同一批材料，不能当成独立盲测。

可在离线验收页「性能复测」下方切换完整的 13 种方案。第 17 题问云涧面料 2025 年末余额和逾期比例。单句比较、每段至少两句时，第一条含有 2024 年数据和 2025 年余额，比例在第二条，必须合看。同一份短文整篇入库能取全，但引入了其他年度。本试验不能判断长文或其他向量模型的表现。下一步宜扩大真实排版、跨页和无标题长文样本，单独核实时间、单位、引用位置和额外向量授权后再考虑加入语义规则。

## 6. 测试结果、命令与证据

### 6.1 环境与统计方法

在独立工作树中运行以下命令。Windows 采用 PowerShell 和锁定的虚拟环境。全量、专项、浏览器、升级演练和 Linux 之间有重复覆盖，分开计数。保留早期失败和后续复跑结果，见第 6.4 节与[分阶段记录](knowledge-enhancement-acceptance.md)。Windows 原始日志位于 `.tmp/qa/`。

```powershell
uv sync --locked --all-extras --offline --python 3.11
$env:Path = "$PWD\.venv\Scripts;$env:Path"
$env:PYTHONPATH = "$PWD\tests;$PWD\src"
python -m unittest discover -s tests -p "test_knowledge*.py" -v
python -m unittest discover -s tests -p "test_private_knowledge.py" -v
python -m unittest discover -s tests -p "test_a2a_knowledge.py" -v
python -m unittest discover -s tests -p "test_workflow_knowledge*.py" -v
python -m unittest discover -s tests -v
$files = Get-ChildItem tests -Filter '*.cjs' | Select-Object -ExpandProperty FullName
node --test $files
python -m compileall -q src tests scripts
ruff check src/stock_predict_mailer src/mcp_server tests scripts
python scripts/build_console.py
python scripts/build_console.py --check --check-budget
python scripts/build_schema_catalog.py --check
python scripts/build_runtime_diagram.py --check
python scripts/check_repo_hygiene.py --include-untracked
git diff --check
python scripts/check_knowledge_upgrade.py
uv run --locked --offline python scripts/check_installed_wheel.py --offline --upgrade
```

gstack `/browse`、Chromium 和本机 Ollama 就绪后，可按以下顺序执行。`--knowledge-ollama` 只把指定场景的向量调用切换到本机真实服务。其余场景按各自的测试配置执行。浏览器套件自行开关临时控制台，要求测试端口空闲。原提交导出、各题集、重排和固定向量规模测量见[复现步骤](knowledge-retrieval-quality.md)。

```powershell
python scripts/run_workflow_browser.py --list
python scripts/run_workflow_browser.py --group knowledge --knowledge-layout --knowledge-ollama
python scripts/run_workflow_browser.py
python scripts/benchmark_knowledge_recall.py
# 另开第 8.1 节的本机专用模型服务后，单独重放生成
python scripts/benchmark_knowledge_answers.py --ollama --port 11439
```

| 检查 | 运行 | 通过 | 失败 | 跳过 | 本机日志或结果 |
|---|---:|---:|---:|---:|---|
| Windows 全项目 Python | 2,280 | 2,278 | 0 | 2 | `full-local-5.log`，2,317.717 秒 |
| Windows `test_knowledge*.py` | 328 | 328 | 0 | 0 | `dedicated-release-3.log` |
| Windows 私有知识库 | 30 | 30 | 0 | 0 | `private-release-3.log` |
| Windows A2A | 7 | 7 | 0 | 0 | `a2a-release-3.log` |
| Windows 工作流知识库 | 17 | 17 | 0 | 0 | `workflow-kb-release-3.log` |
| Linux 专项及两个链接用例 | 384 | 384 | 0 | 0 | `linux-timefix.log`，58.184 秒 |
| JavaScript 单测 | 32 | 32 | 0 | 0 | `node-final.log`，24 个测试文件 |
| gstack 全站浏览器 | 138 | 138 | 0 | 0 | `browser-full-7.log`，`run-amu_e1y1` |
| gstack 知识库与本机向量 | 13 | 13 | 0 | 0 | `layout-release-7.log`，`run-l215zxnw` |
| 工作台布局组合 | 132 | 132 | 0 | 0 | 同一专项的 11 个状态、6 种尺寸与 2 种主题 |
| 旧库升级与加密备份回退演练 | 1 | 1 | 0 | 0 | `upgrade-timefix.log`，相同基线的两个版本 |
| 离线 wheel 新装与升级脚本 | 1 | 1 | 0 | 0 | `wheel-timefix.log`，0.6.0，新程序打开 `1b7fd5e` 历史库两次 |

四组 Windows 专项共 382 个不同方法，均在本次全量运行中找到。逐个核对了包括两项带换行说明的 2,280 个完整用例名。另见[31 类自动化检查的源码入口](knowledge-enhancement-acceptance.md#自动化测试对应表)。本轮所有计数均按各自套件统计，没有将重复覆盖相加。

Windows 跳过 `test_outside_workspace_database_is_not_followed` 和 `test_symlinked_archive_and_lock_never_write_outside_workspace`。当前账号不能创建所需符号链接。Linux 用例逐名对照，正好包括上述 382 项和两个跳过项。Linux 只跑这组专项，并未跑全项目。

Linux 使用本机已有的 `python:3.11-slim-bookworm` 容器，关闭网络、丢弃所有特权，以非管理员身份只读挂载 857 个公开输入文件的快照、离线依赖、独立解释器及测试入口，在容器的临时目录解压执行。`.tmp/qa/linux_probe.py` 的 `bundled special` 模式使用 Python 3.11.15、SQLite 3.53.1。等价的测试入口如下，需在已备齐依赖的独立 Linux 副本中执行。

```bash
export PYTHONPATH="$PWD/tests:$PWD/src"
python -m unittest discover -s tests -p 'test_knowledge*.py' -v
python -m unittest discover -s tests -p 'test_private_knowledge.py' -v
python -m unittest discover -s tests -p 'test_a2a_knowledge.py' -v
python -m unittest discover -s tests -p 'test_workflow_knowledge*.py' -v
python -m unittest -v \
  test_diagnostics.DoctorTests.test_outside_workspace_database_is_not_followed \
  test_forecast_evaluation.ForecastTests.test_symlinked_archive_and_lock_never_write_outside_workspace
```

Windows 在运行全量前另用 `uv sync --locked --all-extras --offline --python 3.11 --check` 核对 68 个包，无需变更。编译、Ruff、前端生成和预算、数据库结构清单、运行图、仓库检查、文档链接及 JSON 校验、`git diff --check` 全部通过。构建记录见 `static-release-final.log`。复测前后核对 853 个源码、测试、示例与配置文件的 SHA-256，未发现变动。

### 6.2 十个业务场景

| 场景 | 实际动作与判断依据 | 复查入口 |
|---|---|---|
| 1. 首次使用 | 建库、选文件、分段预览、发布、检索、回答、按引用展开原件。单独核实本机回答模型及取消发送。 | `kb-wizard`、`kb-workbench`、`kb-general-rag` 与第 6.3 节 |
| 2. 财报分析 | 导入多家公司、多年报表。2025 年的 1,634.58 万元和 1,640.51 万元分别定位原表，2023 年的 713.26 万元不列为同期冲突。 | `kb-workbench` 的 `source-differences` 和 `test_knowledge_parsing.py` |
| 3. 多库 | 分开查询、联合检索、同源去重，检查每条结果的库和版本。缺少一个库的权限时，在请求向量前拒绝。 | `knowledge-single`、`knowledge-multi`、`test_knowledge_lifecycle.py` |
| 4. 普通分析 | 预览证据、确认接收者、生成报告、重开历史。恢复草稿不会恢复发送许可。 | `kb-workbench`、`test_knowledge_mode_integration.py` |
| 5. 专业流程 | 绑定问题变量，在画布单步及整图运行。检查模型收到的片段、无命中分支、保存后重载和回放。 | `node-knowledge`、`knowledge-multi`、`default-templates` |
| 6. 专家、角色与工具 | 同轮给预测和风险角色分别分配一库，启用专家和本机只读 MCP。对照实际请求、工具日志、汇总引用和预算。 | `finance-context-mcp`、`kb-expert-comparison`、`test_knowledge_mode_workflows.py` |
| 7. 修订与溯源 | 旧报告取 28.65 亿元，新版发布后新查询取 38.88 亿元。重开历史仍指向旧版本，撤回后不可借回放重新读取。 | `kb-workbench`、`node-knowledge`、`test_knowledge_lifecycle.py` |
| 8. 故障恢复 | 停 Worker 后入队，模拟服务 503、损坏文件、构建不完整、锁竞争和中断。旧索引继续服务，重载后恢复，核实 35 条全文及向量记录。 | `kb-recovery`、`kb-wizard-paused`、`test_knowledge_resilience.py` |
| 9. 无答案 | 询问无关天文问题、未披露指标和错误年份。无命中时返回证据不足且不调用回答模型。 | 明显无关问题通过。另有两道同主体干扰题仍误召，见第 5.2 节 |
| 10. 未来隔离 | 4 月 19 日、20 日分别检查 20 日才可用的资料。验证同日时分、行级时间、关系扩展、预测快照、专家及专业节点。 | `knowledge-time`、`test_knowledge_point_in_time.py`、`test_knowledge_mode_guards.py`。复测范围内未见越界 |

#### 专业流程的四条路径

| 路径 | 实际核对 | 证据和模型类型 |
|---|---|---|
| 入口变量 → 检索 → LLM → 输出 | 画布创建、连线，调试精确截止时刻和元数据筛选。检查传入 LLM 的引用，保存并重新打开，核对来源版本、帮助返回焦点和草稿。未启用向量时，自动检索有提示，纯向量不退回关键词。 | [画布操作](../tests/browser_workflow_knowledge.js)、[回放与回查](../tests/browser_workflow_node_knowledge.js)。浏览器套件使用受控模型。 |
| 检索 → 有无命中分支 → 回答或提示 | 命中时核对原件第 3 行和两项事实。空命中仍查询向量，生成请求为 0。历史中两次运行各自保留原有输出。 | [问答示例](../examples/workflows/knowledge-rag.json)在画布导入。真实模型结果见第 6.3 节。 |
| 两库 → 合并筛选 → Agent → 报告 | 两库各有 1 条合格结果，另一行比上限晚 1 微秒，另有不符合文件条件的行。检查输出来源顺序、引用、候选数、本机重排和保存的选项。未命中和回放均不追加调用。 | [跨库分支测试](../tests/test_knowledge_mode_workflows.py)中的 `test_filtered_multi_library_branch_agent_output_revisions_and_replay`，使用记录请求的测试服务。 |
| 预测输入 → 截止检查 → 财报与公告 → 财务、风险分工 → 汇总报告 | 检查预测生成时间限制，分别向两个角色发出不同任务，汇总收到两份结果，合计 3 次请求。验证未来材料不进入任务，报告含来源。另测训练快照收紧下游范围。 | [预测流程](../examples/workflows/knowledge-prediction-review.json)和[预测复核测试](../tests/test_knowledge_mode_workflows.py)中的 `test_prediction_graph_reviews_financial_and_risk_views_then_saves_report`，使用受控模型。 |

### 6.3 模型、独立进程和测试边界

- **真实本机向量**。用 `embeddinggemma:latest` 实测文档和查询的 768 维向量。六组对照、纯向量、索引发布、浏览器工作台及独立 CLI 进程均实际调用 Ollama。最小安装验证使用 `uv sync --locked --offline --extra knowledge --no-dev --python 3.11`、示例配置副本和随机临时主密钥。后台进程停止时文档为 `pending`，启动后 1 段形成全文记录 1 条、向量 1 条，校验通过。
- **真实本机生成**。原 Ollama 目录仅发现向量模型。为实测，在本工作树临时目录单独下载并运行 `qwen2.5:1.5b`（短 ID `65ec06548149`），没有导入用户原模型目录或现用控制台。模型运行在本机回环地址，关闭云端，输入只有合成样本。预热后聊天与知识问答通过。预测分析返回 `INVALID_AGENT_RESULT`，问答可选，预测不开放。显式声明 JSON Schema 和默认导入两种方式均实测。默认导入经「模型服务」发现、添加和测试，整页刷新后保留一条诊断记录，工作流能力列表仍为空。
- **普通分析的额外诊断**。同一本机 Qwen 和一份合成预测，按 4 组设置各试 3 个种子。JSON 对象模式温度分别为 0、0.2、0.6，另有温度 0 的文本请求。12 次预测编号都正确，11 次结论为空，1 次字段不完整，全部被原校验拒绝。另在控制台外用 6 个合成输入试验 4 种写法。仅用通用 JSON Schema 约束返回字段时，6 次通过字段校验，4 次方向与预测冲突。换用普通任务字段，再试 3 种写法。两种按上游方向约束词表的方案各 6 次结构合规，仍都在净利润问题上引用了人为放入的员工餐厅资料。这两组共 42 次为诊断，未经过实际检索，未纳入产品或独立问答成绩。保留现有分析准入和冲突校验。仅通过结构测试的模型也须核对实际引用。
- **真实回答与拒答**。合成晨湖股份年报可用日为 2025-04-12。取消确认没有发送回答请求。确认后请求携带模型 ID、配置版本和授权。浏览器混合检索取到 1 段，实际模型返回“合成晨湖股份2024年度营业收入为87.61亿元，同比上升11.07%。”展开可见同一文件、版本和第 1 行，点「打开引用版本」进入对应文档，金额与增幅一致。单独询问收入和增幅，两项数字与单位正确。提前一天、改查归母净利润、改问上年度及无关天文问题，4 次均无命中，检索层直接返回证据不足，不向模型发送空材料。
- **22 题检索与回答**。保留第 5.2 节检索配置和结果，首次 14 次生成中两条回答引用了同一主体的其他事项。补强问答校验并精简输入后，用 12 份合成资料、温度 0、45 秒超时实测。8 题没命中，2 题误召后在发送前拦下。其余 12 题各发起一次生成。11 题返回能由对应原件支持的答案，11 个引文全部回查，另 1 题模型拒答，失败 0。查询向量请求 20 次。独立脚本在另一空库复测，22 题命中顺序、状态、回答及引文来源与控制台完全一致。此前默认参数和输入不同，不能把全部差异归因于单项修改。完整口径见[问答对照](knowledge-retrieval-quality.md#12-月-23-日本机问答复测)。
- **同段跨年**。另外 9 个合成问题用同一本机生成和向量模型复测两次。针对 2023、2024 两年的营业收入和归母净利润，4 个单项、当年两项、跨年营收的 6 个回答均包含目标金额，6 条引用均可查。两个短答只返回了金额，一次多列了未要求的上年数据。未列明的年份、缺失的研发费用和可用日前一天都没有命中。补上短答检查后复跑，9 道结果与上轮一致。该检查没有计入上面的 22 题。
- **从拒答到补问**。在新临时库的同一页面先问“青冈检测的设备保修期为几年？”，软件支持期限仍在召回区，生成请求为 0。再问“锌”，有命中且请求了模型，页面提示补充具体问题。改问“黄铜由哪两种金属组成？”后返回“黄铜由铜和锌组成。”并打开 `alloy.txt` 的原始版本。每次均先取消并核对没有生成请求，再确认并核对配置版本。补问未替换原题。
- **真实专业流程**。同一份合成资料形成 2 条全文和 2 个向量。通过 gstack 上传预先绑定本机模型的示例，校验、保存 7 个节点和 6 条连线，从「在对话中使用」运行“光锥仓位复核需要几人，记录留存多久？”。实际混合检索和本机重排，1 次查询向量、1 次生成。回答包含两人及七天。对话点击原文、画布回放检索节点、检查模型上下文，三处均对应 `knowledge-rag-sample.txt` 的第 3 行。展开 JSON 与任务保存的结果逐项一致。改问 `ZephyrMuonTelescope`，1 次查询向量、0 次生成，显示“知识库证据不足。”，无来源按钮。整页刷新重查两条运行记录，版本与输出一致。另用确定性测试在条件分支前和模型取用前分别撤回来源，验证不会带出失效资料。
- **回环服务及离线测试**。普通模式、预测分析、专家、协作角色、其余专业自动化中的模型输出使用 Mock 或可记录调用的回环 HTTP 服务。MCP 经过本机 HTTP 或 stdio 进程，数据由合成工具提供。故障、超时、重试、撤回及格式错误由测试程序注入。Notion 和网页使用受控来源，未向生产系统取数。规模和旧库升级测试使用确定性向量。以上结果不能证明生产模型的分析水平或外部账号可用性。

### 6.4 复现、修复与复跑

- **时点、身份和接收者**。重现了表头空格导致跨行取到次日数据、显式日期扩大可见范围、撤回后重试、同 ID 模型换端点、其他角色读取 A2A 任务等问题。修复点和测试名称见[问题索引](knowledge-enhancement-audit.md#复现与回归索引)。Windows 旧会话写入的独立复跑 24 次中有 4 次连接中断，修复后连续 40 次均取得拒绝响应，重启真实控制台后 10 次旧请求也全部被拒绝。
- **追加两页财报**。独立于第 5 节的 126 题，用 gstack 打印带文本层的合成年报。把文档可用日故意早填为 2025-12-31，首页写明“披露日为 2026 年 4 月 20 日”。首次试验在 4 月 19 日五问合计错误返回 7 条。旧规则漏识别短标签与排版空格，部分章节也会重置披露范围。修复后重新入库，32 段的文字和位置与预览一致，9 行表格保留单位。词法检索、股票预设、K=3、本机重排，4 月 19 日共 0 条。20 日营业收入、归母净利润、研发费用、投资与筹资活动现金流量净额均以正确行排第一，逐项核对两个年度的数字、正负号、页码和行号。5 条引用的直接打开与报告复核各测一次，提前一天均拒绝，披露日均通过。
- **时间写法扩展**。另取 34 个临时库，以同一条合成财务指标检验点分、紧凑、全角、分行、复合字段、时区、计划日期和报告期间。故意早填导入可用日期。初次有 11 个样本提前命中、2 个披露后仍未命中。修复后 34/34 满足预期。八位数字需有明确时间标签，未命名列中的八位金额不作日期。旧库按文档、位置和相邻分段复核，测试覆盖乱序和跨页。无时区的精确时间仍需人工处理。另有 2,040 项自动生成的边界检查，包括披露声明与结构化行各 300 项、跨时区的微秒边界 1,080 项、精确时刻缺失时区 360 项。修复后未见失败。这两批未计入固定评测。
- **实际上传和定位**。CLI 启用必需向量，在浏览器上传上述两页 PDF。确认预览未入库、后台进程启动后完整发布，全文和 768 维向量均为 32 条。刷新后再查投资活动现金流量净额，19 日 0 条、20 日 1 条。修复了引用编号中的冒号经 URL 编码后无法定位的问题，重复编码和错误库仍被拒绝。卡片直接显示人民币万元。点击「打开文档」聚焦列表第 2 页的第 24 段，PDF 第 2 页第 2 行为 −1,748.50 万元，上年为 −986.40 万元，可回查首页第 4 段的披露原句。
- **跨日和档案**。第四轮全浏览器为 135/137。北京时间零点后用当天 09:30 测试会误用未来时间，个人自选页在资源重建期间也未通过。分开复跑两项均通过。继续检查发现了真实的跨日问题。统一非预测场景的北京时间日期，历史区分隐式整日和手填微秒时刻。另加 `kb-settings`，重现并修正库改名后恢复草稿显示旧名，核实默认返回 2 条、同样条件显式指定上限时返回 3 条，以及 11 条检索历史翻页。
- **多库节点保存**。第五轮全浏览器通过 137/138。`run-1y_myaaf/knowledge-multi/debug.png` 显示第二次调试尚未结束，测试读到第一次匹配的结果。改为等待新的调试记录、可见结果及窗口关闭，再检查股票代码与已移除的筛选，最后保存。`run-l8y8ytef` 的单库、多库、知识节点和时点 4 项通过。第六轮 `run-ut6n_267` 全量回归 138/138。逐项比对场景清单、测试日志和结果文件，未见失败或跳过。
- **第七轮全站复测**。完成 KB-025 至 KB-028 后再跑 `run-amu_e1y1`，清单中 138 个场景各有通过日志及结果文件，失败 0，跳过 0。`finance-context-mcp` 的 11 条检查包括风险与预测角色的逐条引用、停用提示、撤回、工具超时和汇总范围。真实本机向量和布局由 `run-l215zxnw` 单独检查。
- **页面状态**。修正 Esc 被全局处理、详情仍显示处理中、跨库结果遗漏原库、历史里相同问题条件无法区分、回包覆盖新预览及引用收起后复用旧原文。财报模板测试等待任务结束和文字显示完成，再核对两份版本、文件名和摘要。预测导入测试先等待会话切换并断言原草稿有效，避免初始化覆盖输入。
- **本机模型**。冷启动时曾超过请求超时，预热后发现问答误用预测准入。新增独立合成问答检查。未声明 Schema 的 Qwen 最初返回格式错误，现在连接测试会单独验证问答格式，服务拒绝参数时仅尝试用合成样本验证备用格式。实际资料不会为尝试不同格式而重复发送。回环测试另覆盖数字错误、伪造编号、配置变化和复测过程撤权。
- **生成质量复核**。最初复现错题后，另用门禁、停车和现金流问题检验。即使编号正确，错符号、单位或比例也不放行。复测的中间轮次还出现超时、无效编号、原样回显输入，以及把检索截止日末当成可用时刻。保留失败结果。用另 15 个合成问答比较三种输入方式共 45 次，三组都对 3 道无答案题拒答，正例目标事实分别为 12/12、11/12、12/12。采用减少无关字段的方式，保留有助于理解的时间和标题。对明确标注的日期和时刻检查来源与精度。限于可识别表达，不能证明全部语义或计算正确。
- **数字配对**。回环测试中，同一段写有 2024 年营收 18.8 亿元、归母净利润 1.16 亿元和上年两项 16.5 亿元、0.91 亿元。原先三个其他金额都能通过当年营收的校验。补上指标与年份复核，继续用问题中的标注检查短答。另做 4 种格式 × 3 个年份 × 5 个指标 × 15 个金额的组合测试。60 个正确组合保留，840 个错配被拦截。详见[跨年数值配对复核](knowledge-retrieval-quality.md#跨年数值配对复核)。未标明年份或同段有多个主体时仍需人工核对。
- **测试环境**。早期 Windows 全量有结构指纹过期、旧会话连接重置和内存不足导致的子进程退出。前两轮浏览器分别为 135/135 和 134/137。第三轮 134/137，转换请求中断、工具恢复截图和临时目录清理分别失败。测试控制台退出时改为等待已接收请求，给空闲预连接设置超时。`run-iiyxb5f_` 中三项原用例和另 4 项全部通过。另一次额外模型刷新验证因浏览器未启动失败，隔离模型进程并分开运行重型测试后通过。Linux 的旧 SQLite 兼容限制见第 9 节。

- **协作报告**。第六轮截图中四步全部完成，降级提示却写成角色失败。新增断言在 `run-53i08gfi` 复现。按回执拆分提示后 `run-h7zpbhod` 的 3 项通过。角色只有编号的问题在 `role-source-red.log` 中复现，修复后 `role-source-green.log` 的 6 项通过。`run-xizls4nz` 初次误将下架视为停用，纠正测试后 `run-dao2dp5l` 的 3 项通过。实际按角色点开两个库，核对 6 次请求各自的库、权限和结果，覆盖停用可查、归档拒绝、恢复可查、下架拒绝。服务端维持已有撤回规则。

- **多库名次**。真实向量截图中两条结果都显示“重排第 1”。`run-p7y0aaiy` 复现，`W/knowledge.js` 对结果卡标注合并顺序，把重排前的融合分与重排分分开。`run-ghba03ll` 复验 4/4。`tests/browser_knowledge_workbench.js` 逐行核对接口返回的最终序号、库内融合分与名次、重排分与名次。

- **窄屏实际提交**。`run-1f14qgba` 在 390×844 上提交成功后仍只看到表单。`run-t2kzi6mh` 的首个修复又将标题滚到固定栏下。`W/knowledge.js`、`W/desktop-library.js` 和 `C/web/knowledge-workbench.css` 按导航高度定位，清理失效内容。`run-z10or2gy` 复核真实手机宽度的查询、返回、无重复请求、注入 HTTP 503、重试和慢响应下的焦点，1024×768 实测无命中和改回日期后的命中，再切回双列。截图没有替用户滚到结果。

### 6.5 安全与可靠性复核

| 检查范围 | 行为与依据 |
|---|---|
| 访问范围、私有身份和库 | 联查先校验所有库的归属与可访问性，切换身份后不复用旧响应。见[身份与多库](../tests/test_knowledge_mode_integration.py)和[并发读取](../tests/test_knowledge_resilience.py)。 |
| 文件路径、类型和大小 | 批量入口跳过链接、重解析点和隐藏项，清单限定相对路径。核对类型、文件大小和实际读取长度。见[清单与上传](../tests/test_knowledge_import.py)和[格式检查](../tests/test_knowledge_parsing.py)。 |
| 网页、Markdown 和指令 | 合成文档包含图片事件和发信指令。浏览器检查分段区没有活动图片或脚本。资料作为引用数据，与系统指令和工具参数隔离。见[工作台](../tests/browser_knowledge_workbench.js)和[工作流隔离](../tests/test_knowledge_mode_workflows.py)。 |
| 凭据、日志和存储 | 核对密钥不回显、错误主密钥拒绝、密钥轮换不复制到索引、错误日志脱敏。见[控制台](../tests/test_control.py)、[诊断测试](../tests/test_diagnostics.py)及[异常恢复](../tests/test_knowledge_resilience.py)。需另行保护磁盘上的索引。 |
| Embedding、回答和重排 | 向量服务地址、模型和权限分别校验。召回与回答授权分离，连接测试不用原件。本机规则重排没有对外请求。见[私有资料](../tests/test_private_knowledge.py)及[问答模型](../tests/test_knowledge_answer_models.py)。 |
| 工作流、外部角色和历史 | 单步、回放、恢复、重试和二次发送复核资料、接收者和有效权限。A2A 按角色和域收窄，旧任务或猜到的编号不授予新访问权。见 [A2A](../tests/test_a2a_knowledge.py)及[角色与节点](../tests/test_knowledge_mode_guards.py)。 |
| 删除、索引和中断 | 原件暂时无法删除时保持待删除且禁止回读。成功后移除分段、全文、向量、关系及关联状态，不重新启用旧内容。失效认领不能覆盖新任务。见[时点与删除](../tests/test_knowledge_point_in_time.py)、[索引发布](../tests/test_knowledge_publication.py)和[生命周期](../tests/test_knowledge_lifecycle.py)。 |
| 代码和示例的敏感信息 | 仓库检查包含未跟踪文件。另对本轮 127 个文件的新增行查找个人目录、非样例邮箱、密钥、令牌和含凭据的地址，未发现匹配。这是格式检查，不能识别任意字段里的敏感内容。测试进程的配置、密钥、数据库及原始日志保留在隔离环境内。 |
| 兼容、预演、还原和回滚 | 独立端口、临时密钥与示例目录，分开证明新程序能读旧库、旧程序能读升级前快照。详见第 7 节。 |

### 6.6 本地证据

下列路径均从本次工作树起算。首行的只读页面不需要启动知识库、连接互联网或提供任何凭据。原始测试目录含临时数据库和进程状态，不应打包或分享整个 `.tmp` 目录。

| 证据 | 路径 |
|---|---|
| 逐题对照、本机问答、性能与分段、布局、操作截图及验收清单 | `.tmp/qa/review-20261222/index.html`。离线包 `.tmp/qa/knowledge-review-20261222.zip`，解压后打开 `index.html` |
| 自动化与文件核对 | `.tmp/qa/release-checks.json`、`.tmp/qa/release-evidence.log`、`.tmp/qa/test-trace.log`、`.tmp/qa/static-release-final.log`、`.tmp/qa/new-lines.log` |
| 验收页与截图检查 | `.tmp/qa/review-7-file.log`、`.tmp/qa/review-7-http.log`、`.tmp/qa/kit-7.log`、`.tmp/qa/review-pixels.json`，后者只保留文件名、校验值、识别字数和疑点类别 |
| 语义分段补充试验 | `.tmp/qa/` 下的 `topic-breaks.txt`、`topic-plan.json`、`topic_boundaries.py`、`topic_sensitivity.py`、`topic-result-{1,2}.json`、`topic-sensitivity-{1,2}.json`、`topic-crosscheck.log`、`topic-sensitivity-check.log` |
| 本机预测结构诊断 | `.tmp/qa/ordinary-model-config.json`、`.tmp/qa/main-comparison-1.json`、`.tmp/qa/main-comparison-2.json`。分别是 12、24、18 次独立试验。后两组直接输入合成材料，不属于应用运行记录 |
| 合成年报与时点核验 | `.tmp/qa/output/pdf/xingjia-2025-annual-sample.pdf`、`.tmp/qa/pdf_probe.py`、`.tmp/qa/pdf-metric-initial.log` 和 `.tmp/qa/pdf-after-chapters.log` |
| 日期扩展样本 | `.tmp/qa/disclosure_matrix.py`、`.tmp/qa/extra-filing-pre.json`、`.tmp/qa/filing-integrated.json`、`.tmp/qa/proof-calendar-release.json` 与 `.tmp/qa/pdf-calendar-release.log`，永久回归位于 `tests/test_knowledge_parsing.py` |
| 浏览器导入与回查 | `.tmp/qa/real-pdf-o23sywsi/` 的 `recall.png`、`position.png`、`detail.png` 和 `source.json`。`.tmp/qa/pdf-browser-3.log` 记录索引核验 |
| 本文第 8.2 节可下载的 `年度报告.md` | `.tmp/qa/manual-example-lexical.json`、`.tmp/qa/manual-example-auto.json`、`.tmp/qa/manual-local-1.log`。每份记录绑定同一文件内容校验值 |
| 本机生成与重载 | `.tmp/qa/real-rag-_wpwhvoj/` 验证显式 Schema。`.tmp/qa/real-rag-6tr0ozjr/` 验证同时发现本机向量及回答模型、只选择 Qwen 和默认导入，含 `receipt.json`、`refreshed.json`、`ui.json`、`probes.json`、`opened.json` 和 3 张诊断、回答及原文截图 |
| 独立问答对照 | `.tmp/qa/real-transfer-u56qa4m_/answers.json` 与 `.tmp/qa/real-transfer-uinpjsfg/answers.json`。`.tmp/qa/replay-answers-2.json`、`.tmp/qa/replay-answers-3.json` 为新命令两次复跑。`.tmp/qa/answer-pilot-1.json` 为 15 题输入对照 |
| 跨年数值复核 | `.tmp/qa/number-swap-real-1.json`、`.tmp/qa/number-swap-real-2.json`、`.tmp/qa/check_numeric_pairs.py` 和 `.tmp/qa/numeric-combinations.json` |
| 拒答与补问 | `.tmp/qa/real-followup-lw_xptqz/` 的 `missing-topic.png`、`short.png`、`clarified.png` 和同名 JSON |
| 专业模式实际生成 | `.tmp/qa/real-canvas-m88nxn1z/` 的 `answer.png`、`miss.png`、`playback.png`、`modelreceipt.png` 和同名 JSON。`.tmp/qa/real-canvas-3.log` 是最终复测记录 |
| 实际进程与重开 | `.tmp/qa/cli-release-3.log`、`.tmp/qa/cli-smoke-crim9hx1/` |
| 工作台与恢复 | `.tmp/workflow-browser/run-l215zxnw/kb-workbench/` 里有按界面、分辨率和主题命名的图片及布局检查 JSON。`single-column-mobile.png`、`single-column-empty.png` 和 `single-column-error.png` 分别展示单列下的结果、空命中和失败重试。`kb-recovery/` 里有 `offline.png`、`recoverable.png` 和 `passed.png` |
| 专业节点和回放 | `.tmp/workflow-browser/run-amu_e1y1/knowledge-multi/` 的 `manual-options.png`、`manual-result.png`、`model-context.png` 和 `node-knowledge/` 的 `multi-replay.png`、`withdrawn-output.png` |
| 专家、协作与工具 | `.tmp/workflow-browser/run-amu_e1y1/finance-context-mcp/` 的 `knowledge-role-grants.png`、`knowledge-role-review.png` 和 `knowledge-role-source.png` |
| 评测独立复核 | `.tmp/qa/recompute_published.py`、`.tmp/qa/published-audit.json`、`.tmp/qa/recompute-published.log`。从标注和逐题记录复算 Recall、Precision、MRR、nDCG、均值和 P95，核对排名差异及 22 题问答。 |
| 检索与未通过的题 | [脱敏指标与失败样本](knowledge-benchmark-results.json)。本机完整数据 `.tmp/qa/baseline-verify.json`、`.tmp/qa/final-verify.json` 和时点修复后的 `.tmp/qa/post-timefix.json` |
| 最后三轮复核 | `.tmp/qa/after-release-headers.json`、`.tmp/qa/after-release-retest.json`、`.tmp/qa/after-release-pairing.json`。原脚本另见 `.tmp/qa/benchmark-recall-{final,release,retest,pairing}.json` 和 `.tmp/qa/verify_recall_repeat.py` |

离线包有 178 个文件，包含 132 张工作台布局图、8 张原版对照、32 张业务实测图、一个交互页面和 5 份可下载材料。材料为指标 JSON、合成年报 Markdown 和 PDF、画布示例 JSON 及配套 TXT。压缩包 SHA-256 为 `0a8a1ba3c4c4d3be0b521d47e1e0a9e785da822eb4364e6973ae2590b31dd0be`。

- 使用 gstack `/browse` 分别从带中文和空格的实际解压路径、本机 HTTP 端口打开。六个页签、六种视口、28 条验收结论与筛选、126 道题、22 道回答、跨年金额、6 个手册步骤及 40×13 个补充分段对照均按原记录检查。172 张图片均能打开。检查加载记录未见外部资源，HTTP 下通过浏览器下载的 5 个文件与原件逐字节一致。
- 核对压缩包路径、大小及解压内容，对齐目录和文件清单，检查图片元数据、PDF 附件和活动动作及文本特征。另用 Windows 本机文字识别检查 172 张合成截图的可见文字，未发现匹配的个人目录、凭据或联系方式。1 张识别字数少于 30 的图片经目视核对为原版空目录。这是交付前的辅助检查，可能漏字，不代表产品已支持扫描件 OCR。

布局覆盖 1920×1080、1440×900、1366×768、1280×720、1024×768、390×844。11 个界面状态、6 种尺寸和明暗两种主题，共 132 组。累计 3,552 个可见控件实例均有名称。去掉禁用及不接收指针事件的 96 个实例，3,456 个通过中心位置检查，未记录布局错误。这里统计重复渲染，按钮业务动作另按场景检查。抽看长标题、表格、暗色、菜单、弹窗、原文定位和窄屏图片。自动化浏览器在真实页面上操作并核对请求、后端结果、刷新恢复与后续使用，截图供复核显示效果。

## 7. 数据兼容、迁移与回滚

### 7.1 已验证的数据变化

- 继续使用 `<workspace>/private-knowledge/knowledge.sqlite3` 和受保护原件。增量创建 `library_options`（归档、分段规则和修改时间）、`document_state`（文件大小、更新、发布和进度）、`generation_jobs`（索引代任务和进度），为按库读取索引代和取待处理文档增加 `generation_scope`、`document_queue` 索引。见 [management.py](../src/stock_predict_mailer/private_knowledge/management.py)、[service.py](../src/stock_predict_mailer/private_knowledge/service.py) 和[结构目录](../src/stock_predict_mailer/operations/schema_catalog.json)。
- 旧文档、逻辑标识、原件、分段序号、引用标识与原密钥保留。缺失的历史统计按已有字段推导或显示未知，不生成没有依据的发布时间。补公司标签属于人工修订。旧版本缺少独立修订时刻时按该版本上传时间保守处理。业务日期、披露时间、可用时间与本机发布时间分别保留。
- 同一逻辑文档的已发布版本一直服务到新版本发布成功。**停用**暂停整条版本历史参与新检索，原用户仍可按旧引用核对版本。**下架**撤回所有版本的检索和引用读取，有管理权限的用户仍可核对原件。**删除**移除指定版本的原件和索引，无法用“重新启用”找回。**归档**暂停整个库的访问，可从归档列表恢复。已经保存的独立报告不会被自动删改。
- 无需为界面升级重建全部索引。向量模型、版本、地址或维度变化时，应先检查连接和外发授权，再重建并校验。旧版已丢失的表头、结构或可用日期无法通过重算向量恢复。先暂停存疑文档，核对原件和时间，再重新解析并审阅新版本。同名服务替换权重时应更新模型版本。
- 本机索引里的正文、关键词和元数据在磁盘上可读，应限制工作区权限。原件和凭据沿用原密钥机制。本次没有迁移用户库。

### 7.2 正式切换前的准备

1. 核对程序、配置、工作区和原密钥。按原有方式停写，确认控制台、入库、采集等写入者已退出。保留开发库配套密钥。正式主密钥 `STOCK_PREDICT_MAILER_MASTER_KEY` 与独立备份密钥 `STOCK_PREDICT_MAILER_BACKUP_KEY` 分开保管，不要把密钥填进示例文件或命令行。
2. 按[工作区备份](workspace-backup.md)执行 `backup plan`，确认来源、端口、采集目录、锁和 `ready`。确认计划后用 `backup create --expected-plan` 绑定本次 `plan_id`，输出到来源目录外的新文件。参数或来源变化时重新预演。
3. 用 `backup verify` 校验，再用 `backup restore` 恢复到**此前不存在**的路径。检查生成的 `restored-agent.toml`，运行 `doctor`，复核开发或正式库、文档数、原文、历史引文、可用时间及索引覆盖情况。恢复不会代为启动服务或投递。
4. 在副本上用同一版本控制台和 Worker 抽检。较早的 `state.sqlite3` 资料按[历史资料切换手册](knowledge-cutover-runbook.md)核对，不自动跨身份导入。正式切换须另行安排。
5. 若需回滚，停写并保留失败现场。用**升级前的备份、原密钥和对应旧程序**恢复到另一新目录，核查无误再切换。旧程序不理解新版本的停用、归档和修订限制，不能直接接管已升级的库。回到快照后还需核对快照以后的写入，按需重新导入。

本次运行 [check_knowledge_upgrade.py](../scripts/check_knowledge_upgrade.py) 从 `git archive ff71b8e` 创建合成旧库。结构预演源库写入 0 次，升级前后分别创建、校验并恢复一份加密包。新程序能读两个版本，旧程序可读升级前的原件、原引文和 42 units，修订版保留 43 units。索引、历史和 SQLite 完整性检查通过。演练使用确定性向量。

## 8. 如何体验本次改动

### 8.1 启动独立的本地工作台

验收时在独立工作树中运行，未替换既有实例。在包含本次更新的仓库目录打开两个 PowerShell 窗口，两个窗口应使用同一配置和同一密钥环境。示例配置指向本目录下的 `data/agent-local`，邮件传输使用本地文件模式。若电脑上已有服务占用 18767，可改用其他空闲回环端口。

首次用合成资料体验时，若未配置 `STOCK_PREDICT_MAILER_MASTER_KEY` 且未设置旧版兼容的主密钥变量，示例按开发模式创建本机开发密钥及开发数据库。不要把它们放进分享包。已配置密钥的工作区请沿用原来环境，不要在两个窗口分别生成新值。若想保留当前虚拟环境里已安装的其他可选组件，可直接用 `.\.venv\Scripts\stock-research-workbench.exe` 替代下文的 `uv run --locked --extra knowledge stock-research-workbench` 并跳过同步。

```powershell
Set-Location -LiteralPath (git rev-parse --show-toplevel)
uv sync --locked --extra knowledge --python 3.11
uv run --locked --extra knowledge stock-research-workbench --config config/agent-example.toml console --port 18767
```

另一个窗口运行入库进程。

```powershell
Set-Location -LiteralPath (git rev-parse --show-toplevel)
uv run --locked --extra knowledge stock-research-workbench --config config/agent-example.toml knowledge-worker --poll 2
```

使用本机向量前核对 `ollama list`。若服务未运行，可用另一窗口启动 `ollama serve`。本机已有 `embeddinggemma:latest`。打开[知识库](http://127.0.0.1:18767/#knowledge)或[站内入门指引](http://127.0.0.1:18767/#overview/knowledge)。先核对「本机工作区」或「当前私有空间」。本机范围可由使用同一工作区的本机用户共享。私有范围需要恢复匹配的访问身份。两个范围不交叉联查。

- 进入库设置，选 Ollama、`http://127.0.0.1:11434` 和 `embeddinggemma:latest`。核对连接、维度、授权和活动索引。正式入库进程要求新分段完成向量化。首次导入前请确认测试连接成功。服务中断时，已发布的资料仍可用关键词检索。新入库失败项需在服务恢复后重试。
- 生成文字需要另选回答模型。进入「模型服务」，点「添加模型」，选「本机 Ollama」，展开「从 Ollama 发现并添加模型」。点「检测服务并发现模型」，勾选已安装的对话模型，再点「添加选中模型」。在卡片点「测试连接」，确认显示「知识问答可用」。冷启动超时时，先用无敏感内容的提示预热再重试。普通分析另有独立要求。本次验证的 Qwen 在临时模型目录，不会出现在用户原来的模型清单。
- 若控制台重启导致会话失效，先保留未提交输入，刷新整个页面并核对已提交任务，避免重复提交。

**在这台电脑复用验收模型**。测试用的模型文件保存在本工作树的临时目录，未放入 Git 或离线验收包。可另开一个 PowerShell 窗口，从下列专用目录启动 Ollama。环境变量只作用于这个窗口和它启动的子进程。请先确认 11439 空闲。结束试用时在此窗口按 Ctrl+C，再关闭窗口。

```powershell
Set-Location -LiteralPath (git rev-parse --show-toplevel)
$env:OLLAMA_MODELS = (Resolve-Path -LiteralPath '.tmp\qa\ollama-eval\models').Path
$env:OLLAMA_HOST = '127.0.0.1:11439'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '4096'
ollama serve
```

在**新建测试库**设置向量端点 `http://127.0.0.1:11439`，模型选 `embeddinggemma:latest`。在「模型服务」用同一地址发现 `qwen2.5:1.5b` 并测试。已有索引继续沿用原来的服务和模型，避免因改地址而需要重建。此处的本机模型用于问答和变量流程，不能直接承担要求预测结果结构的分析节点。

### 8.2 通过一份合成年报核对全过程

1. 点「创建知识库」，填“年报演练”，点「创建空知识库」。从离线包的「业务实测」下载 `年度报告.md`，或将下面的合成文字另存为同名 UTF-8 文件。

```markdown
# 星瀚科技 2024 年年度报告
## 主要经营指标
星瀚科技 2024 年营业收入为 28.65 亿元，同比增长 12.2%。
经营活动现金流量净额为 4.10 亿元。
```

2. 点「添加资料」，选本地文件。分段选「财报与公告」，试用每段 600 字、重叠 60 字。核对公司“星瀚科技”、文档日期 `2024-12-31`、财报期间 `2024FY`、可用日期 `2025-03-18`。检查章节、原始数字、单位和分段，点「开始导入」。在「导入与索引」核对进度。若长时间排队，核对 Worker 的配置目录和心跳。
3. 在「召回测试」输入“星瀚科技 2024 年营业收入”。选「股票研究」，Top K 3，候选数 12，两个阈值和精确截止时刻先留空。日期设 `2025-03-17` 时不应出现该报告。改为 `2025-03-18` 后点「运行测试」，应看到 28.65 亿元。开启「本机规则重排」，对照名次、匹配词、向量信号、用时和降级提示。分数不能视为结论可信概率。
4. 点「汇总证据」看本机生成的摘录。需要回答时展开「基于资料回答」，选择已验证的模型，点「生成带引用的回答」，核对接收方后确认本次发送。点引用核对原文和来源版本。检索和汇总可能调用向量服务，只有最后的回答需要生成模型。
5. 用同一文件名上传第二版。只在演练库里把 28.65 改为 38.88 亿元，修订版的可用日期设为 `2025-03-20`。重新发布前应仍可查到首版。发布后以 `2025-03-19` 为上限应见 28.65 亿元，改到 `2025-03-20` 应见 38.88 亿元。打开首版的旧引用，仍应查到 28.65 亿元。若新版本失败，检查原因后重试，不删除旧原件。继续体验分段拆并、禁用、版本切换、恢复和原件重解析，详见[解析和修订](knowledge-parsing.md)。

**示例文件实测**。对离线包的同一份 Markdown 文件分别使用关键词和本机混合检索。首版与换版均由后台处理逻辑实际发布，预览和发布后的文本及位置一致。3 月 17 日两种模式均无命中，未请求查询向量。18 日重排前后各 1 条，开启重排后 Qwen 回答 28.65 亿元、同比增长 12.2%。修订版发布后，两种模式按 19 日、20 日检索分别取到旧版和新版。此时共 2 条全文记录、2 个 768 维向量，本机模型在 20 日只返回“38.88亿元”。首版引文重开后仍能查到 28.65 亿元。在离线包「业务实测」中展开「跟着示例试一次」，可逐步切换 6 次实测结果。该页面不会再次请求模型。

**试用离线包的跨页表格**。解压后从「业务实测」下载 `xingjia-2025-annual-sample.pdf`。选择「财报与公告」，公司填“星岬精密股份有限公司”、报告期 `2025FY`、报告类型“年度报告”、文档日期 `2025-12-31` 和实际可用日 `2026-04-20`。预览时打开「财报原文提示」，核对首页披露日。上文故意提前填写日期的做法只用于检测异常。

导入后选股票研究、关键词、K=3、本机规则重排，问“星岬精密 2025 年投资活动产生的现金流量净额”。在只导入样本的库中，4 月 19 日应无结果，20 日应定位到第 2 页现金流量表的第 2 行。点「打开文档」，核对「当前引用」的原文、人民币万元和披露时间。2025 年为 −1,748.50 万元，上年为 −986.40 万元。若无命中，先核对索引发布状态、时间、资料范围和额外筛选。

### 8.3 连接分析和工作流

- **普通模式**。新建分析并载入合成预测，确认预测生成时刻在所需资料可用之后。打开「知识资料」，选择主库、填写问题，可增加至同一范围共 4 库。点「预览本轮证据」。核对接收方、库和截止时间，再授权提交。在报告里打开「查看知识证据」和「查看来源定位」，从历史任务重开核对。恢复草稿或再次分析需重新确认权限。
- **专家与角色**。选择已启用的专家。可把年报分给预测角色，把另一库的公告分给风险角色。核对主分析与汇总的接收范围、模型及预算。在工具中心审核只读 MCP 工具并按本轮勾选，打开「角色结论核对 → 分工与引用」查看角色所引文件，点「查看来源定位」核对原文，另查工具回执。两份同市场、同证券的专家报告可在报告中心对照。详见[操作与授权示例](knowledge-modes.md)。
- **专业模式**。先导入[样本](../examples/workflows/knowledge-rag-sample.txt)，再在画布导入[问答流程](../examples/workflows/knowledge-rag.json)，绑定可用的库和模型。把入口 `message` 接入知识检索，问“光锥仓位复核需要几人，记录留存多久”。单节点检查是否写明两人、七天。在对话里运行，点「查看来源定位」核对原文，再展开「查看完整输出 JSON」核对编号。用 `ZephyrMuonTelescope` 验证无命中分支，重开并查看运行记录。点节点说明可进入[站内知识检索节点指引](http://127.0.0.1:18767/#overview/node-models/knowledge)并返回编辑上下文。
- **预测复核**。导入[财报和公告示例](../examples/workflows/knowledge-prediction-review.json)，核对有效预测、财务和风险分析、合并和报告。把截止时刻移到公告之前，该公告不得进入检索、关系扩展或下游模型。更晚的资料只能用于之后的复盘。

### 8.4 站内使用指引速查

以下链接面向第 8.1 节启动的示例，如更换端口请相应调整。控制台未启动时可先看[知识库文档](private-knowledge.md)和[联动示例](knowledge-modes.md)。

| 想完成的操作 | 控制台章节 |
|---|---|
| 理解适用范围、首次使用、创建和管理多个库 | [知识库](http://127.0.0.1:18767/#overview/knowledge) |
| 添加文件和网页、选择数据源、预览清洗及分段、核对公司和时间 | [资料导入与发布](http://127.0.0.1:18767/#overview/imports) |
| 连接向量模型、启动后台进程、看进度、排查失败、建立或切换索引 | [向量模型与入库任务](http://127.0.0.1:18767/#overview/knowledge-index) |
| 查看或修订资料、比较版本、停用与撤回、备份及恢复到新目录 | [文档、分段与版本](http://127.0.0.1:18767/#overview/knowledge-documents) |
| 试关键词、纯向量和混合检索，理解 Top K、阈值、重排和过滤，检查误召、空结果和带引用回答 | [召回调试与引用](http://127.0.0.1:18767/#overview/knowledge-search) |
| 在预测时点限定资料，给普通分析、专家、角色和工具分配权限，回查历史 | [分析中使用资料](http://127.0.0.1:18767/#overview/knowledge-analysis) |
| 在画布绑定变量、检查节点输入输出并返回编辑 | [知识检索](http://127.0.0.1:18767/#overview/node-models/knowledge) · [多库知识检索](http://127.0.0.1:18767/#overview/node-models/knowledge-retrieval-v2) |

## 9. 剩余不足与下一轮优先级

| 顺序 | 已知限制与未验证范围 | 影响与建议 |
|---|---|---|
| 1 | 仍有 2/48 负例误召，纯关键词和纯向量都有漏答。原项目 23 题需要 70 份私有资料，空工作区全部阻塞 | 近似业务关系容易互相替代。保留失败样本，优先扩充同主体、不同关系的盲测题，评估证据能否直接回答。只有在获得资料及授权后再测真实分布。 |
| 2 | 直接问答针对可辨时间、数值和引文核对，仍可能误拒改写、近似值和单字查询。中文问英文材料偶尔得到英文回复。相对年份、多个主体和模糊表头下，模型仍可能把数字归错指标或期间。本机试用规模小，未评估生产级模型的投资分析能力 | 保留金额、单位、期间和原文核对步骤。下一轮用多来源冲突、单位换算、披露时点及缺失指标样本评估事实一致性和拒答。 |
| 3 | 资料时间与标签仍需上传者确认。复杂 PDF 双栏、跨页表和合并单元格可能错位，扫描件没有集成 OCR。语义分段仍可能拆散证据，见第 5.4 节 | 优先核对源文件、整理表格或补文本层。若新增 OCR，先用脱敏页测数字、负号、单位和页码，再决定部署要求。 |
| 4 | 精确向量检索受单机 CPU 和内存制约。重建增加检查和写入成本，真实向量 P95 没有稳定下降 | 在目标规模继续测 P95、峰值内存、锁等待和并发，达到容量瓶颈后再评估近似索引。迁移前验证过滤、撤回、时间和版本一致性。 |
| 5 | Linux 系统 SQLite 3.40.1 在关闭可信模式时拒绝含 `json_valid` 的旧结构检查，影响导入预演。Windows 当前账号不能创建符号链接 | 在同一 Linux 镜像用独立 Python 3.11.15 和 SQLite 3.53.1 复查。保留安全设置，使用验证通过的解释器并先在副本演练。Windows 权限差异仍在。 |
| 6 | 未接入真实 Notion、Jina、付费模型、远端 A2A 生产部署和邮件。未在正在使用的工作区升级 | 回环服务覆盖协议、超时、错误、撤权和恢复，不能证明生产侧的权限、费率、稳定性和限流。需授权与隔离账号后再验证。 |
| 7 | KB-018 仍延期，未引入独立图数据库、常驻向量服务、远端重排、自动同步或跨机器任务调度 | 当前保留基于关系记录的一至两跳检索、手动更新和可选本机规则重排。复杂多跳、持续同步和服务部署需先确认数据要求、费用和运维条件。 |

已保存的独立报告、备份、用户下载的文件及发送给获准接收方的历史内容无法从外部撤回。撤权用于阻止后续访问、发送和生成。发现误发时还需另行处置相应副本。

## 10. Git 工作区与文件范围

- 启动时核对 [GitHub 项目](https://github.com/Yyk-Lqh/Stock-Research-Workbench) 的 `ls-remote`、`fetch --no-tags origin main` 和各工作树。远程主线为 `ff71b8ea3cd1dbfb39c6a7cf6cbb393bd53b6554`。12 月 23 日 06:17 UTC 用 `git ls-remote --exit-code origin refs/heads/main` 再查，提交号相同。主目录的本地 `main` 为 `9bdda7d`，落后 9 个提交。专业模式、使用指引、专家分工、工具及双语说明已包含在开发基线。
- 原目录 `codex/account-pages-full-width`、`3f62fdb` 的 218 个未暂存和 132 个未跟踪文件是既有状态。交付复查时分支、HEAD 和状态计数与开始时一致，暂存 0 项。只核对了 Git 状态，未逐字节读取私人文件。运行实例使用另一份检出 `.tmp/workbench-37`，未切换到本次代码。工作树和未合并历史的初始核对见[基线记录](knowledge-enhancement-audit.md#基线核对)。
- 本次独立目录位于原检出的 `.tmp/kb-20261222`，分支 `codex/knowledge-upgrade-20261222`，创建时工作树干净。本地验收结束时相对 `ff71b8e` 有 **77 个已跟踪文件变更、50 个新增文件、0 个暂存文件**。以上记录为首次交付时的快照，之后经授权执行的提交与合并以 Git 历史为准。

下表按目录列出本次文件，可从该工作树运行 `git status --short --untracked-files=all` 复核。普通 `git diff` 不包含右列文件。

| 目录 | 已跟踪文件变更 | 新增文件 |
|---|---|---|
| `.` | `CHANGELOG.md`、`README.md`、`README.zh-CN.md` | 无 |
| `docs` | `console-workbench.md`、`control-api.md`、`knowledge-retrieval-quality.md`、`private-knowledge.md`、`professional-workflow-acceptance.md`、`professional-workflow.md` | `knowledge-benchmark-results.json`、`knowledge-enhancement-acceptance.md`、`knowledge-enhancement-audit.md`、`knowledge-enhancement-delivery.md`、`knowledge-enhancement-plan.md`、`knowledge-modes.md`、`knowledge-parsing.md` |
| `examples/knowledge-eval` | 无 | `financial-validation.json`、`ranking-validation.json`、`transfer-validation.json`、`variants-validation.json` |
| `examples/workflows` | `knowledge-rag.json` | `knowledge-prediction-review.json` |
| `scripts` | `build_console.py`、`build_schema_catalog.py`、`run_workflow_browser.py` | `benchmark_knowledge_answers.py`、`benchmark_knowledge_quality.py`、`benchmark_knowledge_scale.py`、`check_knowledge_upgrade.py` |
| `src/stock_predict_mailer` | `cli.py` | 无 |
| `src/stock_predict_mailer/agent_service` | `agent_review.py`、`analysis.py` | 无 |
| `src/stock_predict_mailer/control` | `a2a.py`、`expert_tools.py`、`knowledge_rag.py`、`model_catalog.py`、`models.py`、`ollama_models.py`、`orchestrator.py`、`prediction_review.py`、`report_comparison.py`、`role_tools.py`、`server.py`、`workflow_agent.py`、`workflow_chat.py`、`workflow_knowledge.py`、`workflow_llm.py`、`workflow_runtime.py`、`workflow_session.py`、`workflow_tools.py`、`workflow_values.py` | `knowledge_scope.py`、`knowledge_support.py` |
| `src/stock_predict_mailer/control/web` | `app.js`、`index.html`、`memory.js`、`report-comparison.css` | `knowledge-import-fields.mjs`、`knowledge-import-flow.css`、`knowledge-workbench.css`、`workflow-knowledge.css`、`workflow-knowledge.js` |
| `src/stock_predict_mailer/control/web/modules` | `desktop-interactions.js`、`desktop-library.js`、`desktop-workbench.js`、`knowledge-import.js`、`knowledge-time.js`、`knowledge.js`、`model-directory.js`、`report-comparison.js`、`role-tools.js`、`workflow-chat.js`、`workflow-node-guide.js`、`workflow-node-ui.js` | `knowledge-bootstrap.js`、`knowledge-controls.js`、`knowledge-documents.js` |
| `src/stock_predict_mailer/operations` | `backup_inventory.py`、`schema_catalog.json` | 无 |
| `src/stock_predict_mailer/plugins/builtin` | `report.py` | 无 |
| `src/stock_predict_mailer/private_knowledge` | `aliases.py`、`availability.py`、`companies.py`、`document_formats.py`、`evaluation.py`、`importer.py`、`parsing.py`、`service.py`、`sources.py`、`worker.py` | `financial.py`、`indexing.py`、`management.py`、`query.py`、`retrieval.py`、`revisions.py` |
| `tests` | `browser_console_fixture.py`、`browser_finance_context_mcp.js`、`browser_knowledge_general_rag.js`、`browser_knowledge_time.js`、`browser_model_services.js`、`browser_prediction_import.js`、`browser_workflow_default_templates.js`、`browser_workflow_knowledge.js`、`model_service_fixture.py`、`test_mode_isolation.py`、`test_schema_planning.py`、`test_usage_guide.py`、`test_workflow_nodes.py` | `browser_knowledge_expert_comparison.js`、`browser_knowledge_import_flow.js`、`browser_knowledge_recovery.js`、`browser_knowledge_runner.js`、`browser_knowledge_settings.js`、`browser_knowledge_workbench.js`、`test_knowledge_answer_models.py`、`test_knowledge_lifecycle.py`、`test_knowledge_mode_chat.cjs`、`test_knowledge_mode_comparison.py`、`test_knowledge_mode_guards.py`、`test_knowledge_mode_integration.py`、`test_knowledge_mode_workflows.py`、`test_knowledge_parsing.py`、`test_knowledge_qa_pairs.py`、`test_knowledge_quality.py`、`test_knowledge_quality_benchmark.py`、`test_knowledge_resilience.py` |

其中 `memory.js` 和 `schema_catalog.json` 由现有脚本更新，对应源文件也在本次范围内。独立虚拟环境、隔离运行目录、模型文件、截图、验收网页、浏览器和测试日志属于本地验证材料，不属于提交范围。后续整理提交时应同时检查新增文件，保持运行材料和私人配置留在本地。

**本地补丁**保存在 `.tmp/qa/knowledge-upgrade-ff71b8e.patch`，含上表全部修改和新增文件。旁边的 `knowledge-upgrade-ff71b8e.manifest.json` 记录基线、补丁 SHA-256、文件清单及逐文件校验值。验收时从同一基线提取原文件，在不属于任何 Git 仓库的临时目录通过 `git apply --check`，实际应用后按 UTF-8 统一 CRLF/LF 核对 127 个文件，并执行反向适用性检查。只在该临时副本应用补丁。本工作树已经包含全部变更，无需重复应用。

如需在 PowerShell 中核验本地副本，在本工作树根目录执行以下只读检查。

```powershell
$manifest = Get-Content -LiteralPath '.tmp/qa/knowledge-upgrade-ff71b8e.manifest.json' -Raw -Encoding UTF8 | ConvertFrom-Json
$patchHash = Get-FileHash -LiteralPath '.tmp/qa/knowledge-upgrade-ff71b8e.patch' -Algorithm SHA256
$patchHash.Hash -eq $manifest.sha256
```
