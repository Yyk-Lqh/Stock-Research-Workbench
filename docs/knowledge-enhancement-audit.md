# 知识库专项审计与选型

2026-12-22，审计对象为 GitHub main 的 `ff71b8e`（Stock-Research-Workbench 0.6.0）。这是**改动前**快照。[开发方案](knowledge-enhancement-plan.md)和[复测记录](knowledge-enhancement-acceptance.md)分别跟踪实施和结果。示例均为合成内容。

## 基线核对

- 用户打开的目录为 `codex/account-pages-full-width`，HEAD `3f62fdb`，暂存 0、未暂存 218、未跟踪 132。源仓库 16 个工作树，另查到运行实例所在的独立克隆及其 7 个工作树。实例从 `.tmp/workbench-37` 的虚拟环境运行，代码检出 `118f391`。不切换其分支，不重启实例。
- 远程为 [Yyk-Lqh/Stock-Research-Workbench](https://github.com/Yyk-Lqh/Stock-Research-Workbench)。`ls-remote` 与 `fetch --no-tags origin main` 一致。源目录本地 main `9bdda7d` 与 origin/main 左右差 0 / 9，另一克隆的 main 已是 `ff71b8e`。已核实专业节点及指引 #33、#34，专家、角色和工具 #35，双语 README #36。未见仅在本地的修复 `8ab4e3f`、`4b779ec`、`369bfca` 需要整体覆盖新基线，后两项有同主题合入版本。保留所有未合并分支和暂存历史。
- 新工作树 `.tmp/kb-20261222`，分支 `codex/knowledge-upgrade-20261222`。初始工作树干净。Python 3.11.15、Windows、独立依赖、临时 SQLite 和合成资料，不加载现有工作台配置。实测本机 Ollama 只有 embeddinggemma，生成模型须单独标明。

## 官方依据与适用范围

全部网页于 2026-12-22 通过 gstack `/browse` 打开。核实 [Dify 仓库](https://github.com/langgenius/dify)与[最新稳定发布 1.21.0](https://github.com/langgenius/dify/releases/tag/1.21.0)（2f409bc）。下表区分 [Dify Cloud 经典库与 Agent 库](https://docs.dify.ai/zh/cloud/use-dify/knowledge/overview)（概述更新至 12 月 17 日）。Cloud 的功能、配额与自托管发布不能直接等同。经典库 [Notion 专页](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/import-text-data/sync-from-notion)与概述对自动同步说法有差异，只采用可确认的授权和选页机制，不推定同步周期。

[RAGFlow 仓库](https://github.com/infiniflow/ragflow)与[稳定发布 v1.1.0](https://github.com/infiniflow/ragflow/releases/tag/v1.1.0)（43ee1ef，12 月 7 日）。[无版本文档](https://ragflow.io/docs/)默认 DEV，已同时查看 [DEV 配置页](https://ragflow.io/docs/dataset_configuration)。下面 R 链接采用 1.1.0，避免混用。比较依据为官方产品操作说明、参数页、流程及发布记录，未用云账号运行付费服务。未核实的功能保留未知。

| 功能分类 | 具体能力 | Dify | RAGFlow | 当前项目 | 实际差距 | 优化建议 | 优先级 | 官方依据 |
|---|---|---|---|---|---|---|---|---|
| 管理 | 多库、权限、概览 | 名称、图标、成员权限，Agent 库提示异常 | 创建时选模型与解析，卡片列文档量和时间 | 已实现但需要优化 | 可切换本机和私有库，卡片仅版本量和待审数 | 显示活动文档、分段、模型、异常、最近变更，按状态筛选 | P1 | [D 设置](https://docs.dify.ai/en/cloud/use-dify/knowledge/manage-knowledge/introduction) · [R 目录](https://ragflow.io/docs/v1.1.0/dataset_list_and_creation) |
| 管理 | 复制、归档、删除 | 经典文档可归档、启停、删除 | 文档可批量启停与删除 | 部分实现 | 有单版撤销和删除，无可恢复禁用，整库管理缺入口 | 空库安全删除、整库归档和恢复，拒绝隐式清空 | P1 | [D 内容](https://docs.dify.ai/en/cloud/use-dify/knowledge/manage-knowledge/maintain-knowledge-documents) · [R 文档](https://ragflow.io/docs/v1.1.0/files_dataset_document_management) |
| 接入 | 多文件、网页、Notion、文件夹 | 经典本地配额分套餐，支持网站和 Notion | 文件、连接源、同步及清除周期 | 已实现但需要优化 | 控制台 5 个文件，每件 10 MiB，目录走 CLI，Notion/Jina 需手动刷新 | 保留预览后确认，改进逐件错误与重试，明确第三方边界 | P1 | [D 本地](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/import-text-data/readme) · [D 网站](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/import-text-data/sync-from-website) · [R 连接](https://ragflow.io/docs/v1.1.0/add_data_source/overview_and_page_management) |
| 解析 | 版面、清洗、OCR | 经典可清理连续空白等，可配流水线 | DeepDOC、可选 OCR、结构化列角色 | 部分实现 | 有文本 PDF、Office、网页、结构化行，扫描 PDF 拒绝，无 OCR 和多栏保证 | 先保时间、单位、表头与来源，保留明确的 OCR_REQUIRED | P1 | [D 流水线](https://docs.dify.ai/en/cloud/use-dify/knowledge/knowledge-pipeline/readme) · [R 解析](https://ragflow.io/docs/v1.1.0/dataset_configuration) |
| 分段 | 标题、财报、父子 | 经典可选通用或父子，Agent 库按节、表格按行 | 长度、重叠、分隔符、子块召回 | 存在功能错误 | 部分表跨行混时，重复数值跨章节丢失 | 表格行隔离，财报模板，清洗预览与入库同函数 | P0 | [D 分段](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/chunking-and-cleaning-text) · [D 分节](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/review-indexed-documents) · [R 解析](https://ragflow.io/docs/v1.1.0/dataset_configuration) |
| 分段 | 编辑、拆并、停用 | 标记编辑，父子变更有独立语义 | 异步编辑、增加和启停，需复核结果 | 尚未实现 | 已有查看、下载原文和历史接口，分段只读 | 通过新版本发布人工修订，保留原始引用并标记人工内容 | P1 | [D 内容](https://docs.dify.ai/en/cloud/use-dify/knowledge/manage-knowledge/maintain-knowledge-documents) · [R 分段](https://ragflow.io/docs/v1.1.0/chunk_parsing_results_and_knowledge_fragment_management) |
| 索引 | 切换、兼容、失败恢复 | 换嵌入模型重算，Agent 库更新失败保留旧版 | 已有向量时抽样核维度和平均余弦 ≥0.9，保存不自动重算 | 已实现但需要优化 | 代际切换和修订号已存在，缺少构建明细和中断处置 | 延续整代切换，显示覆盖、指纹及失败原因，防止半成品可见 | P0 | [D 维护](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/maintain-knowledge-base) · [R 配置](https://ragflow.io/docs/v1.1.0/dataset_configuration) |
| 任务 | 排队、取消、重试 | 处理失败可查看原因并重试 | 文档级和库级日志、取消和重新解析 | 部分实现 | Worker 和断点已存在，流水线页只有图，暂无取消 | 按范围显示真实任务与恢复操作，撤销认领 | P1 | [D 维护](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/maintain-knowledge-base) · [R 日志](https://ragflow.io/docs/v1.1.0/dataset_logs) |
| 检索 | 关键词、向量、融合、重排 | 经典高质量有全文、向量和混合，支持权重或模型重排 | 测试可调相似度百分比、关键词权重、重排模型、候选 64–256 与 Top N | 已实现但需要优化 | FTS5、精确向量和 RRF 可用，显式纯向量、候选和重排缺失 | 保留默认混合，增加可诊断的本机排序，分开余弦与融合阈值 | P1 | [D 索引](https://docs.dify.ai/en/cloud/use-dify/knowledge/create-knowledge/setting-indexing-methods) · [R 测试](https://ragflow.io/docs/v1.1.0/retrieval_testing) |
| 检索 | 元数据、组合筛选 | 系统与自定义字段，手动/自动筛选 | 手工或提取字段，先限制检索范围 | 部分实现 | 公司、可用时刻、格式、主题已有，财报期间和来源筛选不足 | 结构化字段先筛候选，保留旧库空值，校验交集 | P1 | [D 元数据](https://docs.dify.ai/en/cloud/use-dify/knowledge/metadata) · [R 元数据](https://ragflow.io/docs/v1.1.0/metadata_management) |
| 检索 | 低置信度、问题拆解与关系 | Agent 库有不同深度和冲突体检 | 支持跨语言、关键词权重、空回复 | 存在功能错误 | 短词和主体命中掩盖错主题，股票关系需要时点约束 | 用独立正负例校验主题、年份与无答案，不默认使用推理模型扩写 | P1 | [D 深度](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/retrieval-settings) · [R 对话](https://ragflow.io/docs/v1.1.0/chat_configuration) |
| 问答 | 证据、引用、权限 | 引用和归属、上下文变量，可关闭工作流访问 | 引用和无结果文案，组件结果给下游 | 存在功能错误 | 已有精确 ID 校验，多轮撤回与正文伪引未完全覆盖 | 发送前和报告前复查，文档内容隔离 | P0 | [D 应用](https://docs.dify.ai/en/cloud/use-dify/knowledge/integrate-knowledge-within-application) · [D 访问](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/use-knowledge-in-apps) · [R 对话](https://ragflow.io/docs/v1.1.0/chat_configuration) |
| 评测 | 试验、历史、批量与指标 | 经典参数仅本次，Agent 库有参考问题和失败用例 | 测试参数独立，按来源和排名排查 | 已实现但需要优化 | 已有加密历史、CLI、MRR 和负例，欠缺精度、时延和独立金融集 | 冻结对照，分开引用一致性、切题性与语义忠实度 | P1 | [D 经典](https://docs.dify.ai/en/cloud/use-dify/knowledge/test-retrieval) · [D 质量](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/test-and-tune) · [R 测试](https://ragflow.io/docs/v1.1.0/retrieval_testing) |
| 工作流 | 多库、变量、分支与调试 | 文本变量、多库及结果数组，节点和库两级控制 | Retrieval 可作组件或 Agent 工具，候选与 Top N 分离，Switch 可判断空值 | 已实现但需要优化 | 专业节点具备多库、变量、调试、回放，普通仅单库，过滤不一致 | 统一选项校验，保持各库独立检索，合并时标记库和版本 | P1 | [D 节点](https://docs.dify.ai/en/cloud/use-dify/nodes/knowledge-retrieval) · [R 组件](https://ragflow.io/docs/v1.1.0/basic_component) · [R 分支](https://ragflow.io/docs/v1.1.0/flow_components) |
| 业务特有 | 时点、复盘、角色预算 | 股研时点尚未验证 | 股研时点尚未验证 | 存在功能错误 | 显式当日 as_of 可绕过实时上限 | 由服务端取更早约束，按每行核验，角色只得本轮授权子集 | P0 | [D 工作流访问](https://docs.dify.ai/en/cloud/use-dify/knowledge-base/use-knowledge-in-apps) · [R 组件](https://ragflow.io/docs/v1.1.0/basic_component)，时间语义取自本项目 |

## 基线实测

- `scripts/run_workflow_browser.py` 的 node-knowledge、knowledge-multi、knowledge-single 和 knowledge-time 4/4 通过。手动用 gstack 在一次性控制台创建库，选择文件及拖拽，确认空文件与错误后缀分项失败，查看分段、文档、流水线、召回、证据、配置，执行模型连接与索引重建并刷新。实际 POST documents 202，search、answer、test、rebuild 200，活动代更换为 768 维。页面截图在独立工作区 `.tmp/qa/before-*.png`。当时未配置对话模型，页面提示先启用模型。
- 原 holdout 17 问，本机自动检索正例召回 1.000、MRR 1.000、误召回 0/8。关键词正例召回 0.778、MRR 0.722、误召回 6/8。冷启动第一次请求超过 30 秒，原命令返回 EMBEDDING_UNAVAILABLE，预热后重跑成功。
- 新增 22 份、2 库、42 问，K=3，26 正例、16 负例。真实向量自动模式 Recall 1.000、Precision 0.3846、MRR 0.9423、NDCG 0.9574，误召回 13/16，引用位置与内容核对 93/93，切题 30/93。这个集合未发现时间越界，另建跨行复现揭示问题，不能用整体指标替代边界回归。旧 seed 23 问在无对应私有语料的空临时库为 blocked，排除在汇总之外。

## 问题清单

位置相对 `src/stock_predict_mailer/`。复现均在隔离身份/临时工作区。依赖列中的「检索」「文档」「分段」「问答」「工作流」「任务」对应上表同名或同类官方依据。严重度以数据和授权风险优先。

| 编号 / 优先级 / 复杂度 | 模块及代码位置 | 实际表现与复现 | 根因与用户、数据影响 | 对照方式、方案及依赖 | 验收标准 |
|---|---|---|---|---|---|
| KB-001 P0 高 | 时间 / private_knowledge/parsing.py、availability.py | 4 月 18 日导入 19、20 日两行，19 日查 20 日的唯一标记，父子 Markdown、HTML、带空格日期列的 CSV 三份均命中，标准 CSV 未命中 | 表头未规范，表格作段落，父内容夹带未来行，历史分析误用 | 借鉴按行分段，解析时保留时点，兼顾旧块；依赖行可见性和引用再验 | 四种载体截 19 日 0 个未来行，20 日按时放行，父块和关系不越界 |
| KB-002 P0 高 | 专业 / control/workflow_knowledge.py、A2A | 当天 23:59:59Z 可用的资料，当前处于白天，显式 as_of=今天即命中 | 显式日期清空实时上限，预报及复盘引用未来披露 | 在检索前求预测、节点和实时上限的交集；依赖时间解析 | 默认、显式、带偏移时点一致，跨日跨年和等号边界通过 |
| KB-003 P0 高 | 外部角色 / control/a2a.py | 本机无会话知识任务，另一角色 tasks/get 无域授权看到原文；查询过程中撤回仍返回 | 任务归属和返回时检查不足，越权泄露 | 参照按入口授权，检索及返回复验身份、域、版本；依赖任务记录 | 无权角色无正文、已撤回不返回，合法调用仍能读 |
| KB-004 P0 高 | 多轮 / control/orchestrator.py、models.py | 首轮主模型收到证据后下架，汇总仍收到原文并生成报告 | 缺少逐次外发和报告前核对，撤回失效 | 每次模型发送含重试、助理和汇总均核对；依赖预算和引用 | 撤回后没有下一次正文发送、没有新报告发布 |
| KB-005 P0 高 | 工作流 / control/workflow_llm.py、workflow_knowledge.py | system 引用 lookup.result 令文档进入指令；文件提取后暂停，下架再继续仍送原文 | 仅对部分绑定复核，资料与指令混合，工具和模型可能误用 | 文档按不可信数据处理，沿变量和暂停边界核实；依赖运行图 | 模型系统指令无原文，撤回后继续被阻止 |
| KB-006 P0 中 | 引用 / control/knowledge_rag.py | 合法 sources 含 S1，正文另写 [S99] 仍通过 | 只验结构字段，阅读者误认虚构出处 | 对照引用归属，核对文内编号与已交给模型的集合 | 无效或错配引用拒绝，空证据不调用模型 |
| KB-007 P0 中 | 清单 / private_knowledge/importer.py | 相同字节更新可用日期时导入被跳过，重复日期列取末列 | 仅按内容查重，错误时点沿用，预演与执行不等 | 完整语义去重、表头校验、元数据校验复用；依赖 service.metadata | 修订建新版本，精确重复跳过，冲突数据拒绝 |
| KB-008 P0 高 | 任务和代际 / private_knowledge/service.py、worker.py | 断点恢复仅处理 processing，构建中强退可留 building；忙时超过 90 秒无新心跳；撤回时仍可能有排队更新 | 重建缺持久进度和失效判断，后台状态失真，已撤回资料可能重新启用 | 参照旧代继续服务与任务状态，分批校验并防旧任务覆盖；依赖 SQLite 短事务 | 构建取消、失败和竞态均无半代，进度可查，旧活动版保留 |
| KB-009 P1 中 | 财报 / private_knowledge/parsing.py | 不同公司章节相同指标被去重，PDF 相邻表复用表头，XLSX 前导零和百分比丢失 | 去重键缺位置，格式单元丢语义，用户可能把数值归错主体 | 参照章节和结构化列保留来源与格式；依赖解析器 | 数字、单位、工作表、章节和行列可核对 |
| KB-010 P1 中 | 清洗 / private_knowledge/sources.py、parsing.py | 清洗为空预览成功而入库失败，跨切点 URL 截断，损坏或非标准输入报错不一 | 预览前后边界和错误处理不一致，用户误提交 | 统一清洗和异常，显示来源与清洗片段；依赖同一切分函数 | 预览首批等于发布片段，空内容及损坏材料有明确原因 |
| KB-011 P1 高 | 检索 / private_knowledge/service.py、aliases.py | 股票研究提天文问题勉强返回财报，搜 source companies topics 命中内部字段，查 2023 净利润返回 2025 报告 | 单字、JSON 键、主体和正余弦可压过主题，错误证据进入问答 | 关键词与结构化主题共同核对，候选先隔离，保留语义和别名；依赖固定验证集 | 核对正例与误召回、跨语言、时点和延迟，逐项记录得失 |
| KB-012 P1 中 | 检索设置 / control/server.py、web/modules/knowledge.js | 检索面板只有自动和关键词，无法分别考察向量、候选、财报期；同一文档分组后 UI 分值看似乱序 | 选项和诊断有限，用户难复查和比较 | 参照测试页，补组合字段、实际排名、耗时和未命中原因；依赖统一检索契约 | 可见参数传至引擎、历史回填、降级可见，解释组内排序 |
| KB-013 P1 高 | 生命周期 / private_knowledge/service.py、control/web/modules/knowledge.js | 点击文档只见查看、下架、删除，没有暂停、编辑和重解析；历史端点已有 | 无可撤销停用和分段修订路径，修改原分段会破坏报告 | 参照文档管理，保留原件和版本，按源版本校验；依赖队列、索引 | 修改失败旧版可用，旧引用不变，停用无正常召回，启用恢复 |
| KB-014 P1 中 | 目录和任务 / web/modules/knowledge.js | 目录无搜索、模型或故障，流水线仅流程图，详情排在列表末尾，设置恒显示通用分段 | 统计不足、信息分散，难判断需处理的资料 | 参照目录和日志，增加统计、筛选、入口及真实任务；依赖列表、队列 | 刷新与切库不串数据，移动端可操作，状态对应真实索引 |
| KB-015 P1 中 | 导入 / web/modules/knowledge-import.js | 每批只能设主题和逐件公司，缺股票、行业、财报期等完整核对，未保存复用规则 | 前后端能力不对等，后续筛选无数据 | 增加按件复核、规则保存、状态恢复；依赖 sources 和分段 | 后退输入不丢，提交前可核对，部分成功可恢复 |
| KB-016 P1 高 | 跨模式 / control/orchestrator.py、workflow_knowledge.py、控制台 | 普通单库、专业多库，角色可分查工具但无法逐轮收紧资料，检索参数不统一 | 授权和调试成本高，用户难判断取自哪个库 | 多库先验权限、标记 ID，角色收窄；依赖 KB-002 至 006 和选项 | 角色无跨库，工具、知识、推断来源可区分，节点保存重放一致 |
| KB-017 P2 中 | 质量 / private_knowledge/evaluation.py、脚本 | 现有 holdout 自动 17/17 仍未覆盖新样本中的 13 个错召 | 样本偏小，缺 K 精度、排序和时延口径 | 对照参考问题，新增独立验证集、可选本地重排 | 同机同 K 对照，保留旧集、负例和失败记录 |
| KB-018 P3 高 | 规模、图谱、OCR / 架构 | 本轮未验证大规模向量检索、复杂扫描件、自动跨租户同步 | 当前中小规模本机部署，无足够语料或配额证明投入收益 | 参照解析和连接源，先测长尾和内存，另行明确费用及删除传播策略 | 达到[方案](knowledge-enhancement-plan.md)中的启动条件才引入 |

## 复现与回归索引

下表按同一组审计编号给出最短复核路径。对照列对应前面功能表的「具体能力」，可直接核对两款产品的出处。个股历史时刻、角色预算等规则由本项目定义。测试均使用隔离身份或合成文档，单个入口代表一个具体断言，更完整的集成证据见[交付报告](knowledge-enhancement-delivery.md)。

| 编号 | 复核步骤 | 对用户及数据的影响 | 对照项 | 代表性回归入口 |
|---|---|---|---|---|
| KB-001 | 同一父段放入两条可用日不同的记录，只问较晚一行独有的数据。 | 早期复盘读到晚披露数值。 | 标题、财报、父子 | [`test_old_rows_and_parent_windows_never_reveal_future`](../tests/test_knowledge_parsing.py) |
| KB-002 | 节点显式填今天，用一份今天稍晚才可用的资料，分别测试当前时刻和训练快照。 | 模型引用预测时还不存在的信息。 | 时点、复盘、角色预算 | [`test_today_is_capped_even_when_date_specified`](../tests/test_knowledge_mode_guards.py) |
| KB-003 | 用两个角色分别查询同一任务，收窄域后再回读。 | 另一角色可读取未获授权的历史原文。 | 证据、引用、权限 | [`test_a2a_lifecycle_cannot_access_anonymous_local_knowledge`](../tests/test_knowledge_mode_guards.py) |
| KB-004 | 首次模型请求后撤回材料，检查重试及汇总的实际请求。 | 撤权后再次发送私有片段。 | 证据、引用、权限 | [`test_ordinary_retry_does_not_send_withdrawn_passages_again`](../tests/test_knowledge_mode_workflows.py) |
| KB-005 | 节点系统消息引用上游资料，或暂停后下架来源再恢复。 | 不可信内容获得指令地位或通过暂停记录继续传播。 | 多库、变量、分支与调试 | [`test_system_instructions_never_contain_passages`](../tests/test_knowledge_mode_guards.py) |
| KB-006 | 结构化来源给 S1，正文额外声称 S99。 | 报告把没有依据的文字误标为已验证来源。 | 证据、引用、权限 | [`test_inline_citation_cannot_rename_an_allowed_reference`](../tests/test_knowledge_mode_guards.py) |
| KB-007 | 先预演清单，再用相同原件、更正后的时间重新预演并导入。 | 同字节误判为旧数据，复盘时点不能修正。 | 元数据、组合筛选 | [`test_folder_manifest_metadata_revision`](../tests/test_knowledge_parsing.py) |
| KB-008 | 工作进程向量化中取消或退出，恢复旧认领并尝试发布。 | 已取消的任务覆盖可用版本或重建长期卡住。 | 排队、取消、重试 | [`test_stale_claim_cannot_change_new_attempt_or_publish_after_recovery`](../tests/test_knowledge_cutover.py) |
| KB-009 | 相邻表分别改公司和单位，再导入含前导零、百分比的工作簿。 | 同名指标被错误合并，股票代码和数字含义改变。 | 版面、清洗、OCR | [`test_spreadsheet_display_and_date_structure`](../tests/test_knowledge_parsing.py) |
| KB-010 | 预览长文、多段问答、空正文和损坏文件，核对真实入库。 | 错误内容被当作成功，或可定位信息在切分后丢失。 | 版面、清洗、OCR | [`test_previews_have_auditable_coverage_and_boundaries`](../tests/test_knowledge_parsing.py) |
| KB-011 | 固定主体，改成不同年份、无关指标或与该公司无关的问题。 | 相关公司被当作问题答案。 | 低置信度、问题拆解与关系 | [`test_wrong_topics_and_relationships_cannot_stand_in_for_an_answer`](../tests/test_knowledge_quality.py) |
| KB-012 | 对两个库组合条件，查看请求、历史回填、候选信号和排序。 | 设置未参与召回，用户无法解释排序。 | 关键词、向量、融合、重排 | [`test_federated_recall_replays_filters_and_rejects_access_before_any_embedding`](../tests/test_knowledge_lifecycle.py) |
| KB-013 | 从旧引用开始，拆分、合并、停用再启用。 | 内容可能通过父段重现，或历史报告指向新文本。 | 编辑、拆并、停用 | [`test_split_merge_disable_and_reenable_never_reintroduce_hidden_parent`](../tests/test_knowledge_lifecycle.py) |
| KB-014 | 停止 Worker，导入后找队列，切库并刷新，再用键盘关闭详情。 | 看不到失败位置，易重复提交和在错误库操作。 | 多库、权限、概览 | [`kb-workbench`](../tests/browser_knowledge_workbench.js) |
| KB-015 | 同时上传合格和错误文件，逐件复核并重试，刷新后再看队列。 | 元数据串用，单个错误导致整批重新上传。 | 多文件、网页、Notion、文件夹 | [`kb-wizard`](../tests/browser_knowledge_import_flow.js) |
| KB-016 | 同轮启用专家、预测与风险分工、只读工具。检查每次实际模型输入和历史出处。 | 不同接收方越过本轮最小资料范围。 | 多库、变量、分支与调试 | [`test_standard_console_expert_with_scoped_roles_and_stdio_mcp_then_reopen_original_report`](../tests/test_knowledge_mode_workflows.py) |
| KB-017 | 用旧留出题和独立核验题分别跑两版，以摘要校验输入。 | 只看旧题满分会掩盖同主体错主题。 | 试验、历史、批量与指标 | [`test_post_tuning_check_uses_the_archived_inputs`](../tests/test_knowledge_quality_benchmark.py) |
| KB-018 | 对无文字层扫描件检查失败提示，再隔离模型耗时测向量扫描。 | 不可靠 OCR 会损坏数字，大规模索引会增加内存。 | 版面、清洗、OCR | [规模实验](../scripts/benchmark_knowledge_scale.py)，[延期条件](knowledge-enhancement-plan.md#中长期取舍) |

## 集成验证追加问题

以下编号记录本轮实测中新定位的具体问题。它们与前 18 项存在交集，未逐一在未修改的旧程序上重放，故不回填基线统计。对照项对应上方官方对照表的具体能力。实际修复、限制和原始证据见[交付报告](knowledge-enhancement-delivery.md#模型与浏览器联调中补充的修复)和[验收记录](knowledge-enhancement-acceptance.md)。

| 编号 / 优先级 / 复杂度 | 入口与复现 | 原因及影响 | 对照项、修复和依赖 | 验收依据 |
|---|---|---|---|---|
| KB-019 P1 中 | 本机模型。发现 Qwen，测试连接和问答，再检查股票分析准入。原先问答也被预测失败拦下。 | 不同任务共用诊断结果。用户无法选用能处理带引用摘录的小模型。 | 证据、引用、权限。`control/ollama_models.py` 与 `model_catalog.py` 对合成材料单独验证并保存问答结果。 | [模型测试](../tests/test_knowledge_answer_models.py)和真实 Qwen 均能选作问答，预测失败仍不放行。 |
| KB-020 P0 中 | 问答引用。展开原文再收起，另行下架，重新展开时仍能读到先前内容。 | 浏览器复用了已显示的旧结果，撤回后误示来源可用。 | 证据、引用、权限。`web/modules/knowledge.js` 在收起时清空，重新请求受权限检查的版本。 | [浏览器复查](../tests/browser_knowledge_general_rag.js)在下架后不再显示原片段。此前用户已取得的副本无法撤回。 |
| KB-021 P1 中 | 专业画布。本机示例先问有资料的问题，再问不相关的问题。模型未抄全来源，空命中也发起生成。 | 依赖模型还原来源编号，缺少无命中分支。增加费用并影响回查。 | 多库、变量、分支与调试。[工作流示例](../examples/workflows/knowledge-rag.json)增加分支。`workflow-knowledge.js` 用实际入模记录核对版本。 | 已命中时能查看原始第 3 行，无命中时生成调用 0 次，[流程回归](../tests/browser_workflow_default_templates.js)检查示例执行。 |
| KB-022 P0 高 | 两页合成年报。早填资料可用时间，表首标注实际披露日期，提前一天询问五项指标。 | `private_knowledge/availability.py` 和 `financial.py` 对短标签、跨章节及日期格式识别不足，早期检索可读到未来数字。 | 标题、财报、父子。保留披露范围，结合行、相邻段和旧块复查可用时点。 | [解析回归](../tests/test_knowledge_parsing.py)、34 个库、2,040 项时间边界、两页 PDF 原文与历史核查通过。 |
| KB-023 P1 高 | 直接问答。检索同一主体的不同事项，或让测试模型引用正确材料但错用另一年度数字。 | 只校验引用归属无法保证内容切题。错误答案可能有真实出处。 | 证据、引用、权限。`control/knowledge_support.py` 核对特定问题是否有对应时长或钟点，逐段核对明确标注的时间、金额与财务指标。 | [问题及数字组合](knowledge-retrieval-quality.md#跨年数值配对复核)与[问答回归](../tests/test_knowledge_answer_models.py)通过。不推断全部语义，单独记录真实模型的拒答。 |
| KB-024 P1 中 | 库设置。改名、更新召回上限、恢复普通分析草稿，旧名称仍留在草稿中。 | 界面沿用旧库描述，容易在错误的范围确认发送。 | 多库、权限、概览。`web/modules/knowledge.js` 及普通分析选择界面按当前库 ID 复核显示名称和默认值。 | [设置场景](../tests/browser_knowledge_settings.js)检查重新载入、改名、默认 2 条与显式指定 3 条的差别，以及 11 条检索记录翻页。 |
| KB-025 P1 中 | 普通分析。主分析、预测、风险及汇总均完成，角色保留意见触发降级。 | 通用提示误报角色未完成并声称由主模型补写，误导使用者重试。 | `web/app.js` 和 `web/modules/role-tools.js` 分开显示执行失败、证据不足、权限、预算与冲突。 | [单测](../tests/test_knowledge_mode_chat.cjs)与[分工回执](../tests/browser_finance_context_mcp.js)分别核对真正超时和四步完成但依据不足。 |
| KB-026 P1 中 | 角色结论核对。给预测和风险角色分派不同库，展开「分工与引用」。 | 只显示引用编号，跨库核对需要离开该行查找。通用来源提示还混淆停用与下架。 | `web/modules/role-tools.js` 用提交范围、实际使用的版本与双份授权记录匹配，复用 `knowledge.js` 的即时读取。收起移除原文。 | [双库浏览器测试](../tests/browser_finance_context_mcp.js)检查请求头、分工、停用提示、归档、恢复与下架。[单测](../tests/test_knowledge_mode_chat.cjs)排除可疑或不完整的记录。 |
| KB-027 P1 低 | 召回测试。各选一个只命中一段的库，开启本机重排。 | 两张结果卡都写成“重排第 1”，且顶部的“排序分”实际上是重排前的融合分。 | `web/modules/knowledge.js` 显示合并顺序和库内名次，说明轮流取值、去重和分数适用范围。排序算法及 API 数值不变。 | [工作台](../tests/browser_knowledge_workbench.js)从各库返回的真实行分别对照 `combined_rank`、`score`、`fused_rank`、`rerank_rank` 和 `rerank_score`。 |
| KB-028 P1 中 | 召回测试。将视口切到 390×844，提交已展开筛选条件的查询，不主动滚动。 | 请求成功后仍只见表单。把焦点直接移到页面顶端还会让标题和返回受固定栏遮挡。读取失败时保留上轮命中也容易误读。 | `web/modules/knowledge.js`、`desktop-library.js` 和 `knowledge-workbench.css` 在单列提交后定位结果。可原样往返，条件改变即清除结果，慢响应保留新焦点，错误留在提交区。 | [工作台](../tests/browser_knowledge_workbench.js)用手机、平板各自提交，先检查不滚动的实际视口，核对焦点、0 命中、重试、保持筛选、无重复请求及返回双列后的状态。 |
