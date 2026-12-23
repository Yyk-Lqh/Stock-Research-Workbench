# 控制台配置、MCP 与 A2A 接口 v1

## 控制台写入被拒绝时

控制台写入须通过本机 Host、Origin、会话和 CSRF 校验。同一会话缺少有效 CSRF 令牌时，服务端先返回 `403 FORBIDDEN`，再用最多 1 秒读取并丢弃长度明确且未超限的 JSON，避免 Windows 关闭连接时丢失错误响应。被拒绝的正文不会进入 JSON 解析或业务处理。

使用 `python scripts/run_workflow_browser.py --case console-rejected-save` 可核对拒绝后的模型草稿。重试只创建一项 Mock 配置。

## 校验预测导入文件

POST `/api/predictions/validate` 接收原始 v1 预测对象，大小上限为 1 MiB。使用任务提交的预测契约，成功返回规范化的预测。请求校验依赖同源会话和 CSRF，不创建任务、保存草稿或调用模型。过期、重复字段及无效值沿用服务端错误码。

## 如何使用事件还原节点路径

沿用现有事件格式。变量流程的 `step.active_parents` 是本次实际进入的上游节点 ID 集合。区分同一来源的多个出口时，结合 `branch.selected`、`model_exit.selected` 与快照端口。普通命名字段可以叫 selected 或 error。不要把任意业务字段当成分支信号。旧的条件和分类记录缺少分支事件时，可以核对该节点结果内的 selected。没有证据时保留未知状态。

`agent_failure`、`workflow_http_failure` 可先于实际出口和 `node_result` 出现。它们表明一次失败及处理策略。需继续读取同一任务的后续事件以判断路径、最终状态和输出。临时缺失的结果不能当成空对象交给下游。

### 聚合事件的判读

同一执行步骤按节点 ID 查找 `workflow_aggregate` 事件。分组读取 `selected` 中的组名与字段路径。互斥、对象、列表读取 `sources`，其中 `source` 是引用路径，`name` 是可选的对象键，`binding` 在事件上说明来自连线还是配置。

| status | 运行含义 |
| --- | --- |
| `hit` | 找到引用路径，不能因值为 0 或 false 忽略 |
| `inactive` | 来源连线本轮未激活 |
| `null` | 未取到字段，按空值策略留位 |
| `omitted` | 本轮未取到且不保留空位 |

存在来源数组且没有 `hit` 才能推断未命中。历史记录缺事件时保留未知。事件描述来源，不再复制实际值。此次修正仅读已有事件，不改图、任务、接口和旧版本。

## 预测流程对话取消与重试

手动提交 `POST /api/workflows/definitions/{id}/runs` 时，若当前所有者在该预测流程会话的上一任务已取消、工作线程尚未退出，服务会释放任务锁并等待该线程，最长一秒。然后再次确认流程版本可用，按原有权限、提交标识、容量和会话规则处理。工作线程仍未退出时，新提交保留可重试的 `BUSY`。若等待期间删除了流程，返回 `NOT_FOUND`。

新任务使用新的 `key`。网络中断后用原版本、原内容和原 `key` 重取同一任务。运行中的任务不会因新请求被取消或挤出并发计数。普通分析、变量流程与自动触发不使用这段等待逻辑。请求和响应字段均未变。

## 可运行版本上的兼容资料

工作流定义的 POST、PUT 和读取接口继续接受现有图格式。无执行器的 `model`、`trained`、`review`、`custom` 与未知类型只允许作为草稿保存。草稿节点的 `data.legacy` 与 `data.modelVersion` 保持原位。可运行定义若含这类资料，响应可附加顶层 `legacy_nodes`，按节点 ID 保存同名编辑字段，纳入所有者的 `revision`。它不参与 `graph_version`，不进入任务图、模型、工具或触发输入。没有旧资料时省略此字段。读取会继续校验两个版本标识。

只改名或图像且回传原图时服务端保留对应记录。显式恢复旧版本时采用来源版本的记录。编辑图内容后提交时，将要保留的记录填回对应节点 `data.legacy` 与 `data.modelVersion`。不要把响应的 `legacy_nodes` 当作顶层写入参数或并入 `config`。同 ID 重新建卡不按名称继承旧资料。原草稿大小、凭据检查与版本冲突规则继续生效。

## 专业运行记录的增量快照 · 2026-12-20

`GET /api/tasks/{id}/events?after=0&snapshot=1` 供专业画布使用。沿用任务归属和模式校验，需要显式 `X-Analysis-Mode: professional` 和该任务对应的会话权限。在同一个 SQLite 读事务内重新检查归属、任务和事件。无权访问仍拒绝。仅支持单个 `snapshot=1`，附带的 `after` 不可重复。省略 `snapshot` 时沿用原来的仅事件响应。

- 按 `seq` 升序读取大于游标的至多 100 条。满 100 条只返回 `events`，用末条的实际 `seq` 继续。游标有间隙时不要以数量推算。即使正好有 100 条也要再取一次。
- 少于 100 条的尾页同时返回 `task`，包括没有新事件的空页。任务和事件使用与独立读取相同的公开投影，隐藏本机业务库位置和旧检索预览中的正文。保留引用、可公开来源和无关的业务字段。此读操作不更新原始记录。
- 等待期间沿用当前游标。任务结束后停止轮询，重开另一运行时重新取该运行的事件。报告步骤完成与最终任务产物可用可能有先后，以同批返回的任务为准。读取不会确认人工动作、重跑步骤、重发通知或追加归档。

## 预测资料、原件和回放 · 2026-12-20

- `POST /api/workflows/predictions/validate` 使用当前专业身份，仅检查传入的资料。必填 `prediction`，可选 `evaluation_definition`。仅提供这两项时仍返回 `{"valid":true}`。传入 `context`、`chart_data` 或布尔值 `historical` 任一项时，另返回 `material`，含标的、生成与到期时刻、版本、周期、合成标识、事实和来源计数、最晚可用时点、图表单位、各序列点数及定义标识。无评价定义但需核查历史资料可传 `historical=true`。任务受理独立按实际图判断，不信任预检标志。请求不接受通知、收件人、工具或会话选项。
- 资料校验失败仍沿用原错误代码，能定位的契约错误在 `error.field` 返回固定字段路径，例如 `chart_data.series.forecast.points.1.lower`。下标从 0 开始，未知键不原样拼入提示。没有对应字段的授权或服务错误按原状态处理。
- `forecast` 事件保留 `forecast_id`、`forecast_record_id`、`created`、`registered_at` 并携带模型版本、生成时点、目标、单位、时区和基准可用时点。工具的 `series_use` 分组列出 `points` 与 `added`、`kept_input`、`unit_mismatch` 三种状态。按运行实际步骤读取 `workflow_merge` 或系统分析的 `agent_review`。多条来源不得按相同内容抹掉。
- 图表事件的 `figure` 含渲染器、单位、分组来源、点数和首尾时点。报告摘要列出各节数量及可用的 `report_bytes`、`report_text_bytes`、`report_sha256`。新结果保存 HTML、文本和各自摘要。审批时再次核对原件及待交付内容，材料发生变化时拒绝入队。任务与调试查询隐藏 SQLite 文件路径，有权编辑的版本保留原始配置。
- `GET /api/tasks/{id}/report` 按原身份和模式授权。含 `analysis` 的预测报告响应头 `X-Report-Source` 为 `original`，或在没有旧版校验记录时为 `reconstructed`。变量流程的回答报告沿用原渲染方式，不提供上述头。已登记原件丢失或不匹配返回 `NOT_READY`。重放和下载不重新分析、调用工具或投递。

## 专业流程图 v2 的模板预览和数据回执

`POST /api/workflows/template/preview` 要求当前专业会话。只接受 `template`（非空，至多 4,000 字）、可选 `bindings`（别名到 JSON 样例，至多 12 个）和可选 `variables`（以 `节点ID.字段` 为键）。例如 `{"template":"{{ n }} / {{ vars[\"a.score\"] }}","bindings":{"n":0},"variables":{"a.score":2}}` 得到 `{"value":"0 / 2"}`。不读取所选流程、会话值、文件或模型，不创建任务。使用与执行器相同的受限 Jinja2、绑定校验和 UTF-8 计量。样例合计及结果分别最多 12,000 字节，未引用的样例也计入请求预算。拒绝凭据、非有限数、违规表达式和缺失变量。错误沿用流程问题结构，能定位时提供字段与行号。

在 `GET /api/tasks/{id}/events` 读取以下增量字段。旧记录没有的字段保持缺省。

- `workflow_document.files[].bytes` 是本轮实际保留的 UTF-8 字节数。`extracted_bytes[]` 是逐文件的解析文本原长，非上传文件大小。另有 `encoding`、`byte_limit` 和 `per_file_limit`。
- `workflow_aggregate` 保留分组的 `selected`。其他模式按 `binding=port|config` 输出有序 `sources`，每项带引用、状态和可选对象键。状态 `hit` 表示本轮有该字段，`inactive` 为未激活的连线，`omitted` 为缺失且略过，`null` 为按规则补位。
- `workflow_assign.rules` 仅含顺序、目标名、类型、作用域、操作和适用的来源引用。对话暂存事件 `workflow_session` 增加 `value_type` 和 `previous_step`。同名变量的末次写入随整轮成功提交一次。调试为 `temporary`，不能作为持久化凭证。

## 图 v2 的检索、策略与恢复

工作流定义的 `draft_edits` 与图中旧版 `data.legacy` 都接受凭据检查。未映射节点、待替换节点或容器内部也不能夹带凭据。错误位置指向节点和配置区，例如 `body.nodes.1.data.legacy`，拒绝后不新增定义或修订。

检索结果供当前有权的步骤消费，模型调用前按实际来源复查授权。运行事件中的检索摘要使用引用。读取旧回执时过滤原文，已存快照不改写。顺序策略在新 `agent_strategy` 事件记录 `max_iterations=1`，启动时预算见 `remaining_tool_calls`。旧定义里的轮数不会被回看覆盖。未提供用量时不得推算消费。

分支记录包含 `skipped_cases`、`skipped_conditions`，与条件为假不同。人工恢复同时检查任务所有者、动作、截止时间与填写内容。子图失败定位包含可获得的 `child_node`、`child_field`。历史回放只读。

## 专业节点图 v2 · 2026-12-20

`POST /api/workflows/validate` 按当前模式校验。保存定义用 `/api/workflows/definitions`，更新时保留 base_revision。结构合法的语义缺失项可随 draft 和 draft_edits 进入目录，存在问题时不能执行。未完成节点同样检查默认值、参数和局部子图里的凭据。字段错误返回 issues，包含可确定的 node、field 或 edge_index 等定位信息。导入的图作为自定义副本处理。

输入节点旧连线省略 field 且 output 为 value 时取 message。需要把名为 value 的声明字段接到下游时显式传 `"field":"value"`。依赖边与命名参数映射分别判断。输出 source 或 template 的定位分别为 fields.i.source 和 fields.i.template。可选、默认值、0、false 和显式 JSON null 按声明的类型区分。详见[业务复测](professional-node-acceptance.md)。

## 运行记录

两种保存版运行详情均会返回 [trace](workbench-37.md)。它是按首次步骤排序的节点数组，无顺序证据的节点排在末尾。id 与 state 对应历史节点。parents 为经图校验的实际来源，null 表示缺少可核实记录，空数组表示记录明确为空。calls、call 分别是可见终态调用数及最近事件编号字符串。retries 只统计工具及 HTTP 的后续尝试，models、tokens、duration_ms、code、shape 分别为关联模型记录数、用量、步骤耗时、错误码和摘要顶层类型计数。未知量可能为 null 或省略。调用编号不能单独作为访问凭证。

工具接口的增量契约见[工具开发与接入](plugin-development.md)。`GET /api/workflows/tools/mcp` 兼容原有字段，新增 `definitions`。`GET /api/memory/tools/{binding}/history` 返回当前身份和模式下的近期调用摘要。绑定标识按单个路径段编码，专业模式发送 `X-Analysis-Mode: professional`。

这是现有 [预测/事实/分析契约](interfaces.md) 的扩展。所有接口仅在本机服务开放；JSON UTF-8，请求/业务响应最大 1 MiB；未知配置字段拒绝。时间沿用 UTC offset/Z 约定。错误为 `{"error":{"code":"…","message":"已脱敏说明","retryable":false}}`。HTTP 400 表示输入/配置/服务调用失败，403 越权，404 不存在；任务失败使用其 status/metadata，不把 failed 当成 HTTP 成功分析。

## 知识库管理与检索

以下相对路径均以 `/api/knowledge` 开头。复用同源控制台会话与写入防护。`X-Knowledge-Scope` 选 `local` 或 `private`，后者还需相符的 `X-Memory-Key`。`X-Knowledge-Library` 选当前库，省略为 `default`。库 ID 只在所属身份内解析。不同访问范围不能混查，调用方也不能指定数据库中的 owner。

| 操作 | 方法与路径 | 请求与结果 |
|---|---|---|
| 库目录 | `GET /libraries?include_archived=1` | `items` 提供活动文档和分段数、处理状态、索引状态与更新时间。省略参数时隐藏归档库 |
| 新建或修改 | `POST /libraries`，`GET/PUT /profile` | 新建至少传 `name`。在目标库头下读写名称、说明、`retrieval`、`top_k` 等。更新时先读回完整配置 |
| 生命周期 | `POST /libraries/{id}/archive`、`POST /libraries/{id}/restore`、`DELETE /libraries/{id}` | 默认库受保护。须先完成或取消进行中的任务。删除只接受没有任何文档版本的库 |
| 预览与复用 | `GET /import/options`、`POST /import/segments`、`PUT /import/rules` | `GET` 返回当前库的 `library_name`、默认规则与索引状态。预览传 `filename`、`data`（Base64）或相应来源的预览 ID，另传 `chunk_size`、`segmentation`、`detailed=true`。保存规则仅提交长度与选项。可选 `general`、`parent_child`、`heading`、`financial`、`qa` |
| 文件与任务 | `POST /documents`、`GET /documents`、`GET /queue` | 提交参数见[文档接口](private-knowledge.md#http-接口)。服务器先筛选再分页。`q` 支持名称、来源和研究标签。`status` 支持处理状态和 `enabled`、`disabled`、`history`、`retired`。队列的 `jobs` 提供处理进度 |
| 批量操作 | `POST /documents/batch` | 例如 `{"action":"disable","ids":["版本ID"]}`。操作可为 `enable`、`disable`、`cancel` 或 `retry`。每次限当前库的 1–50 个不同版本，先检查整批操作条件 |
| 不可变修订 | `POST /documents/{id}/revisions` | `edit` 传 `index,text`，`split` 传 `index,offset`，`merge`、`disable`、`enable` 传 `index`。`metadata` 传 `metadata` 对象，`reparse` 传 `chunk_size,segmentation`。通过 `action` 选择其一，成功返回新版本或已有重复任务 |
| 配置与连通 | `GET/PUT /config`、`POST /test` | 提供方、地址、模型及版本界定向量兼容性。密钥只返回 `has_secret`，同一服务下留空保留，显式提交 `clear_api_key=true` 清除。`timeout_seconds` 为 1–120 的整数。远程使用还需 `allow_external=true` |
| 索引 | `POST /rebuild`、`GET /indexes`、`POST /indexes/{id}/cancel`、`POST /indexes/verify` | 重建请求同步等待完成，可并行另查 `completed,total` 或取消。校验只读本地数据，核对 `compatible,ok,chunks,fts,vectors,dimension`。失败、取消或版本改变时保留原活动索引 |
| 检索及历史 | `POST /search`、`GET /recall-history?page=1` | 可传 `record=true` 保存条件、计数和耗时到主库的加密历史。重放仍按当前权限和资料重新检索 |
| 分析预览 | `POST /analysis-preview` | 使用与普通任务一致的 `prediction`、`evaluation_definition`、`knowledge_query` 和可选的 `knowledge_library,knowledge_libraries,knowledge_options`。不创建任务也不调用对话模型。自动或向量模式仍可能调用已授权的向量服务 |
| 汇总与生成 | `POST /answer`、`POST /rag` | 前者按规则汇总。后者另需 `model_id` 和本轮 `send_to_model=true`。建议一并发送从 `GET /api/models` 核对的 `config_revision`，字段名 `model_revision`，32 位小写十六进制。版本过期时 `rag.code` 为 `MODEL_PROFILE_CHANGED`，不向变更后的服务发送证据。无可用证据不生成 |
| 引用 | `GET /citations/{document_id}:{ordinal}` | 使用命中的资料范围和库请求原版本。分隔符可以用 `:` 或 URL 编码 `%3A`，只解码一次。下架、归档、删除或撤权后不再提供对应引用。纯提问分段不能在带时点的分析中作为证据 |

直接问答的 `rag.status=insufficient` 返回空 `sections`。无命中时不请求生成服务。`rag.reason` 为可选说明，界面显示 `rag.message`，检索结果仍可核对。

| `rag.reason` | 已请求生成 | 处理 |
|---|---|---|
| `time_evidence_missing` | 否 | 所问钟点或时长在可发送片段中缺少相应证据 |
| `citation_time_missing` | 是 | 所用的引文子集不足以确认所问钟点或时长 |
| `model_abstained` | 是 | 返回空段落或明确表示证据不足。请先核对召回原文，再补充具体问题 |
| `unverified_date` | 是 | 不能根据该段原文和时间字段证实回答标出的披露或可用时间 |
| `unverified_figure` | 是 | 该段金额或比例在所引原文中无法核实，或可识别的年份、财务指标与该数值冲突。单个数值的短答会参考提问中的明确标注。整份回答不展示 |

无命中或未能把证据放入预算时也返回 `insufficient`，调用方需兼容没有 `reason` 的情况。模型协议、调用或引用编号校验失败则返回 `failed` 与 `code`。回显模型输入的包装标志或成组字段时返回 `INVALID_RAG_RESPONSE`，不会将其当作回答正文。这些检查限于 `POST /rag`，不会改写 `search` 的候选与排序。具体数值范围见[知识库与模型](knowledge-modes.md)。

修订的 `index` 为文档中从零起算的原序号，含停用段。详情的 `disabled_chunks` 提供停用段与原序号。`offset` 按 Unicode 字符计，不按 UTF-16 码元。旧版 `citation_id` 使用各自版本的已发布序号，不能直接把旧序号用于修订新版本。普通文本可改写，表格行和配对问答请更新原件。重复修订请求以源版本和参数去重。遇到 `REVISION_CHANGED` 需重新读取当前版本。`BUSY` 可稍后重试，`INDEX_CHANGED` 需核对最新配置和资料。

以下请求可在已导入示例资料的默认库试用。将 `libraries` 增加到最多 4 个不同的库时，首个 ID 必须与请求头一致。后端先解析所有库权限，然后在各库内按截止时间、可用版本、资料域、文件与行条件筛选，最后合并结果。版本过滤只能进一步缩小范围。

```json
{
  "query": "星瀚科技 2024 年营业收入",
  "libraries": ["default"],
  "preset": "general",
  "retrieval": "auto",
  "limit": 3,
  "candidate_limit": 12,
  "rerank": "local",
  "as_of": "2025-03-18",
  "metadata_filters": {"company": "星瀚科技", "report_period": "2024FY"},
  "record": true
}
```

- `preset` 支持 `general` 和 `stock`，股票场景另可传 `stock_code`。`retrieval` 支持 `lexical`、`vector` 和 `auto`。`limit` 为 1–20，`candidate_limit` 从返回上限到 200。`rerank` 默认为 `off`，`local` 只使用本机规则。`min_similarity` 和 `score_threshold` 范围均为 0–1，前者只限制向量候选，关键词模式不得设置。后者限制归一化融合分，两个值都不是置信概率。
- 顶层可组合 `document_format`、`topic`、`entity`、`start_date`、`as_of` 和含时区的 `cutoff_at`。`metadata_filters` 接受 `filename`、`source`、`company`、`industry`、`report_type`、`report_period`、`version`，以及 `document_date`、`published`、`available`、`uploaded` 分别加 `_from` 或 `_to` 的日期区间。遗漏已知日期的文档不能满足相应的区间。精确检索还要核对实际可用时刻。
- 结果中的 `ranking` 解释关键词、向量和主体信号。`fused_rank`、`rerank_rank`、`display_rank` 分别反映融合、本机重排和分组展示位置。单库 `diagnostics` 提供候选、降级和未命中信息。单库和多库结果均应核对 `library_id`、`document_id` 和 `citation_id`。跨模型的原始分数不能直接比较。汇总证据中的 `conflicts` 列出可比字段的不同取值和来源，只反映本次命中。
- 普通任务在 `POST /api/tasks` 中另设 `knowledge_to_model`。用 `role_knowledge` 缩小本机各角色的授权子集。可选的 `knowledge_model_targets` 将本轮授权绑定至具体接收模型。浏览器发送该字段，服务端逐一核对主模型及获授权的角色配置。配置改变时须刷新并重新确认，详见[多模式示例](knowledge-modes.md)。只有在两份报告的专家证据仍可访问时，报告对比才附带 `expert_comparison`。

## 配置 API 与会话

`GET /api/session` 返回稳定的 `workspace_id`。请求携带有效记忆密钥时也返回 `owner`，用于浏览器按工作区与身份保存本地状态。浏览器恢复接口 `POST /api/memory/browser-access` 返回 `key`、`owner` 和表示身份是否由已有密钥恢复的 `restored`。浏览器对会话、任务及记忆请求发送 `X-Analysis-Mode: standard` 或 `professional`。任务响应在 `metadata.mode` 返回归属，会话和记忆条目使用 `mode`。带模式的读取会校验归属，列表按模式过滤。省略请求头可汇总可访问的历史。新会话和维护操作默认使用普通模式，旧的任务提交仍可通过有无 `workflow` 推断模式。未能归类的记录可通过 `legacy` 读取和导出。

普通模式的 `POST /api/tasks` 可以在已创建的会话中携带 `submission_id`，需用会话所有者的 `X-Memory-Key`。标识可包含 1 至 128 个 ASCII 字母、数字、横线或下划线。在同一工作区、身份和会话中，用相同参数及标识重试会返回原任务当前的收据，只记录一次会话消息。复用标识但更改输入会收到 HTTP 409 `TASK_CONFLICT`。任务记录保留期间可在重启后重放收据。主动重新执行须使用新标识，省略标识的既有提交仍按原方式处理。

普通和专业任务的受理回执随任务及归属在同一事务保存。专业模式继续使用工作流的 `key`。接收成功、响应丢失时，保留原身份、会话、版本、请求和标识重试。任务已删除时，仅保留该作用域的提交摘要用于拒绝迟到的重试。原任务、绑定或输入冲突会返回 `TASK_CONFLICT` 或 `WORKFLOW_CONFLICT`。未设置标识时不保证去重。旧库在首次识别时登记可读提交，两条记录声称同一标识时不任选其一。

`task-owner:v1:` 与 `task-submit:v1:` 是控制库 `state` 内部记录，不是 API 请求参数。私有任务丢失绑定时不变成本地共享任务。任务编号错位或结构损坏会被排除在个人列表、复盘、统计和工作流回放之外。直接按编号读取异常任务返回 404。历史工具事件允许任务没有状态块，但必须有匹配的任务编号、模式和归属。

任务记录使用 `GET /api/tasks/records` 查询可访问的主任务。支持 `mode`（`all`、`standard`、`professional`、`legacy`）、`state`（`all`、`active` 或任务状态）、`q`（最多 128 字）、`day`（`YYYY-MM-DD`）、`limit`（1–100）与 `before`。关键词按字面匹配标的、任务或流程名称、任务 ID 和错误码。传入 `day` 时按任务状态更新的 UTC 日期筛选，仅返回当前身份明确拥有的任务，与个人资料活动图的统计口径一致。结果按状态更新时间倒序分页，保持筛选条件并为下一页传入 `next_before`。`counts` 统计当前模式、关键词和日期下各状态的完整匹配数。原 `/api/tasks` 继续按提交顺序提供游标。

`GET /api/session` 的 `task_records_activity: true` 表示当前进程支持任务贡献图。贡献图请求 `activity=1`，返回 `activity.start`、`activity.end` 和有任务的 `activity.days`（`date`、`count`）。统计最近 365 个 UTC 日，沿用任务记录的身份、模式、状态和搜索条件，覆盖全部分页。点选日期用 `updated_day=YYYY-MM-DD` 筛选同一记录范围，图表仍展示整个期间。`updated_day` 和 `activity` 均不可与个人资料使用的 `day` 同传。旧后端缺少该能力标记时，控制台使用原任务列表参数。

普通分析可在 `POST /api/tasks` 提交 `expert_id`。`GET /api/session` 的 `analysis_experts` 返回内置目录，提示词由服务端登记。当前身份用 `GET /api/memory/experts` 读取 `catalog` 和 `installed`，并用 `PUT /api/memory/experts/{id}` 安装、`DELETE` 卸载。安装和卸载幂等，使用现有身份和 CSRF 校验。省略字段或提交 `general` 沿用通用分析，未知 ID 或专业任务携带该字段返回 `INVALID_INPUT`，未安装的专科返回 `EXPERT_NOT_INSTALLED`。配置了外部 A2A 主 Agent 时，专科请求返回 `EXPERT_MODEL_REQUIRED`，该服务可继续处理通用分析。

专家发现可选填 `expert_review.findings[].section`。当本轮至少有一条发现归入专题时，服务端将该提示词版本的有序 `expert_review.sections`（`id`、`title`）随报告保存。阅读和导出按保存的顺序显示有发现的专题，未归类的发现显示为补充研判。缺少专题字段的报告继续使用原有发现列表，证据引用仍按本轮授权范围校验。

目录条目还返回分类、别名、能力标签、必需及可选输入、交付结果、示例和工具前提，用于设置和普通模式显示。新分析始终由服务端按当前注册表解析提示词。

设置为 `tool_calls` 的工作区模型可按需使用本轮已授权的标的 MCP 上下文工具。可使用行情的专科须显式传 `expert_market: true`，且当轮标的是工具支持的沪深代码。工具执行时复核主 Agent 与 MCP 的只读授权，只传当轮标的；私有资料依旧使用本轮独立的知识查询与外发开关。专科最多执行两轮补查，在现有模型、工具次数、时间和费用限额内工作。只有真正返回的证据可被专家研判引用。无能力、无结果或调用失败时，报告使用已有证据并记录限制。

普通任务的 `metadata.request.expert` 保存提交时的 `id`、`name` 和 `version`，报告用同一快照。`analysis.expert_review` 区分来源陈述、推断、情景和风险。`analysis.expert_tools` 保存本轮补查的状态、来源、截止时间和有界结果，`execution` 保存实际模型。相同 `submission_id` 与原输入直接返回现有任务，更换专家属于新输入。卸载只影响新提交，运行中任务仍使用提交时的提示词，历史报告读取原快照，旧任务可以没有专家字段。

专业任务提交包含 `workflow`。带有效 `X-Memory-Key` 提交的新任务由该所有者访问，包括独立普通分析、独立画布和单节点调试。旧无主任务及省略密钥的兼容预测入口沿用既有规则。两种模式均可传入 `model_id` 和 `tools`，后者只接受主 Agent 已授权的 MCP 工具。工具配置、模型配置和知识库仍使用原有权限。使用知识检索的任务在 `metadata.request.knowledge_scope` 写入实际检索范围。任务已保存但执行器无法启动时，任务收据为 `failed` 并带有可重试的 `TASK_START_FAILED`。重放原提交标识可读取原收据，重新执行使用新标识。`DELETE /api/tasks/{id}` 删除指定模式的终态任务及其进度，保留会话消息。取消、删除、人工继续及邮件回执更正均校验模式及原有权限。`GET /api/forecasts` 也接受模式请求头，在扫描和分页前过滤关联任务。

### 个人预测复盘

普通模式携带当前 `X-Memory-Key`、`X-Analysis-Mode: standard`。原 `GET /api/forecasts` 继续支持按任务扫描。带 `review` 的个人查询先核对普通模式主任务、所有权、登记和回执，按预测去重并筛选后分页。其他身份、未归属、专业任务和单节点调试均不纳入个人统计。

|调用|结果|
|---|---|
|`GET /api/forecasts?review=summary`|按状态计数和最近三条评价，冷读超预算仅提示同步|
|`GET /api/forecasts?review=1&state=due&subject=600519.SH&limit=20`|个人列表。可附上海生成日期 `start`、`end` 和上一页的 `next_before` 作为 `before`|
|`GET /api/forecasts?review=stats`|以组分页，按个人列表的证券与日期条件筛选，拒绝状态参数。每条取最新评价|
|`GET /api/tasks/{id}/forecast`|原记录与修订，读取不发起查询或写入|
|`POST /api/tasks/{id}/forecast/market-observation`|按本次工具授权查询，由 `subject`、`forecast_record_id`、`market_revision` 绑定。候选短时有效|
|`POST /api/tasks/{id}/forecast/preview`|提供观测对象、导入内容或已选择的候选，仅计算预览|
|`POST /api/tasks/{id}/forecast/evaluate`|提交 `preview`、`forecast_record_id`、`observation_id`、`preview_id`，确认并追加回执|

所有 POST 沿用 CSRF 校验。`needs_sync` 表示本页未准备好，不能从进度推断状态或得分。传输格式、过期和并发处理详见[预测复盘](workbench-48-forecast-review.md)及[观测导入](observation-preview.md)。

日线查询成功时，`state=candidate` 的响应带 `source_id` 和临时 `candidate_id`。预览请求传 `candidate_id` 和可选 `as_of`。服务端核对来源编号、备用顺序与当次授权，返回 `input.market_evidence`。采用后首次保存写入 `evaluation.market_evidence`，字段为 `source_id`、`provider`、`fallback`、`queried_at`、`collected_at`，详见[评价回执兼容性](forecast-evaluation.md#评价回执兼容性)。手工评价和历史版本 1 沿用原格式，客户端须容忍缺少该字段。

普通分析的可选字段 `knowledge_library` 接受当前访问范围内的库 ID，省略时使用 `default`。请求的 `X-Knowledge-Scope` 和私有身份凭据决定可访问范围。任务回执保存 `metadata.request.knowledge_library` 与 `knowledge_scope`。历史任务缺少库 ID 时仍可按默认库查引用。

普通分析的 `knowledge.status` 取值为 `matched`、`no_hits` 或 `unavailable`。最后一种表示已提交的运行无法继续访问所选库，分析报告记录降级原因。提交时发现所选库无权访问会直接返回错误。专业变量流程的知识检索配置可选 `preset: "general" | "stock"`，省略时沿用 `stock`。检索事件记录实际场景、状态、库 ID 和版本引用，模型上下文事件记录实际保留的引用及排除数量。

`POST /api/knowledge/documents` 接受 `metadata.companies`，`POST /api/knowledge/import/submit` 接受 `companies`。每份资料最多 40 个公司标签，每个最多 100 个字符。`POST /api/knowledge/companies/preview` 是同库只读预检，接受 `companies`、`limit` 和 `offset`，候选名单留空时使用本库已有标签。返回 `items`、`total` 和分页信息。`items[].status` 区分单一候选、多公司或名称重叠、未匹配、只检查部分分段、无候选和无分段。`items[].matches` 给出公司名称、摘录和 `citation_id`。该入口沿用库 ID、身份与会话校验。

`POST /api/knowledge/documents/{id}/company-labels` 接受 `{"companies":["公司全称"]}`，将人工确认的标签提交为一个版本化处理任务。`{id}` 指预检时选中的已发布版本。待处理返回 `202`，已处理的同一确认可返回 `200` 和原任务回执。源版本变化或同一资料已有处理中版本时返回 `409`。预检列表通过 `label_version` 返回已提交版本的状态，文档详情的 `metadata.company_labels_from` 指向补标前版本。

### 跨任务调用记录

`GET /api/memory/tools/history` 属于个人控制台接口，要求会话与有效的 `X-Memory-Key`。`X-Analysis-Mode` 可选 `standard` 或 `professional`，缺省只读普通模式。拒绝 `legacy`。返回当前身份在该模式下按事件倒序排列的执行尝试和邮件结果。响应禁止缓存，缺少归属的任务不在列表内。

|查询参数|含义|
|---|---|
|`limit`|每页 1 至 50 条，默认 20|
|`before`|上一页返回的 `next_before` 字符串，首次不传。游标对应不包含在下一页内的事件序号，不提供访问授权|
|`binding`|区分大小写的完整工具标识，最多 193 字符，在分页前匹配，如 `demo:price`|
|`q`|按工具或插件标识查找字面子串，最多 128 字符，ASCII 忽略大小写|
|`source`|`mcp`、`local`、`market`、`http`、`check`、`chart`、`report` 或 `mail`|
|`status`|`completed`、`failed`、`canceled`、`simulated`、`submitted`、`partial`、`uncertain`、`retry` 或 `not_due`|

例如 `GET /api/memory/tools/history?limit=10&source=mcp&q=price`。筛选可以组合，修改条件后从第一页开始。重复、未知参数及越界游标返回 400。响应含 `items` 及 `next_before`，后者为 `null` 时到达末页。每条记录含 `task`、`timestamp`、`step`、`source`、`binding`、`status`、`duration_ms`、`attempt` 和 `code`。无耗时、尝试序号或错误码时相应字段为 `null`。HTTP 及邮件仅显示通用标识。记录表示执行层的结果，业务结果和分收件人状态仍需打开原任务核对。

专业模式下，包含可识别流程、保存版本、任务及节点标识的记录可附带字符串 `event_id`。它对应单条已结束的调用事件，同一节点重试的编号不同。编号仅供本工作区的这条任务使用。没有编号时仍可查看原任务，不能据工具名称推断节点。读取时还要重新校验保存版本和任务是否可见。

完成的工具事件可能额外返回 `argument_count`、`fact_count`、`point_count`，分别表示参数项、有效事实和序列点的数量。只返回该次调用实际采集的计数。未记录时省略字段，零值表示已采集且数量为零。Agent 回执的 `input_count` 和 `output_count` 仍按回执字段计算。

[统一记录的范围和兼容性](tool-history-20261213.md)列出了事件来源与验收步骤。

### 预测报告交付复核

专业模式自定义预测图的 `delivery.config.review_seconds` 接受整数 900、3600 或 86400。省略保持原有行为。保存有效的复核流程会补齐可选输入 `notify` 和 `recipients`。任务启用通知时必须有所有者。预检显示条件执行，调试不投递。

- 运行中的 `step` 事件带 `status=needs_input`、`dialog=prediction_review`、`step`、`request_id`、`expires_at` 和操作列表。任务本身仍为 `working`。
- 所有者使用原会话的 `X-Memory-Key` 和 `X-Analysis-Mode: professional` 请求 `GET /api/tasks/{id}/delivery-review`。仅在等待期间返回 `request_id`、`analysis_id`、`sender`、`recipients`、`transport`、`synthetic`、`report` 和 `charts`。报告是纯文本，图表元素含标题、说明与 SVG。响应禁止缓存，图表按图片显示。
- 经原会话 CSRF 保护的 `POST /api/tasks/{id}/continue` 接收 `{"node":"mail","request_id":"事件中的标识","action":"send","values":{}}`。节点 ID 用实际事件中的 `step`。操作仅限 `send` 和 `skip`，不接收新的地址或正文。`timeout` 只能由服务端触发。重复处理返回 `WORKFLOW_CONFLICT`。
- 终态结果仍由 `report`、`analysis`、`mail` 接口读取。查看 `delivery_review` 事件区分确认、跳过和超时。投递结果以邮件回执为准。详见[使用与验证](prediction-review-20261213.md)。

### 专业模式的流程对话

`GET /api/workflows/definitions` 返回当前所有者的命名流程、系统模板、开始节点的参数定义和可运行状态。`POST /api/workflows/definitions` 保存流程，`PUT /api/workflows/definitions/{id}` 使用 `base_revision` 更新，并保留以前的版本。提交 `draft: true` 可保存未通过执行校验的图，`draft_edits` 可保存尚未提交的节点表单。运行前会重新校验所提交的流程快照。

自定义流程卡片的「版本记录」使用 `GET /api/workflows/definitions/{id}/revisions`，按保存顺序倒序返回，使用 `next_before` 继续分页。追加 `/{revision}` 可读取该版本的定义。向 `/{revision}/restore` 提交当前的 `base_revision`，可将旧定义按现行校验规则保存为同一流程的新版本。新版本的 `restored_from` 指向来源版本，保留原版本和独立的运行记录。

在「对比两个版本」中，客户端并行读取两份已有的版本定义和 `GET /api/workflows/definitions/{id}/revisions/compare-tools?from={基准版本}&to={目标版本}`。流程结构沿用版本预览的比较逻辑。接口返回工具引用变化、获准查看的字段差异和目标版本下游影响。只接受两个不同的 64 位小写十六进制版本号，各出现一次。需要专业模式、有效记忆身份及同一未删除流程的两个可见版本。缺失、跨身份或跨流程的版本返回 `NOT_FOUND`。

响应含 `from`、`to`、`tools` 和 `impact`。`tools` 每条记录含节点 ID 列表 `nodes`、工具 `binding`、引用变化 `change` 和字段状态 `status`。同一绑定与同一组指纹的同类变化合并展示。只比较明确启用的绑定。

| 字段 | 取值 | 含义 |
|---|---|---|
| `change` | `added`、`removed`、`changed`、`retained` | 新增、解除、指纹变化或保留 |
| `status` | `compared`、`partial` | 可对比或部分可对比，附带 `field_diff` |
| `status` | `denied`、`unreviewed` | 当前授权或服务不可用、当前发现结果未复核，隐藏字段 |
| `status` | `missing`、`single`、`builtin` | 记录不足、仅一侧有绑定、内置行情，不提供字段差异 |

`impact.targets` 按目标版本的节点顺序列出待复核的启用节点，即使 `tools` 为空也会分析。每项含 `node`、入线变化标记 `rewired`、存在条件路径标记 `conditional` 和 `causes`。仅入线发生变化时，原因列表可能为空。每条原因含变化节点 ID `source` 和关系 `relation`。

| 关系 | 含义 |
|---|---|
| `reference` | 变量或有效输入端口直接引用，允许跨越中间节点 |
| `route` | 变量流程有直接连线，未识别出直接引用 |
| `state` | 预测流程直接传递上游状态 |
| `indirect` | 经过中间节点可达，未识别出直接引用 |

当历史摘要可见且工具既有输出发生变化，直接引用可附带 `fields` 列表，含顶层字段名 `name` 和 `change`（`removed` 或 `changed`）。`whole: true` 表示引用整个结果，不能据此认定读取了某个字段。未返回字段提示也不能证明兼容。检测到环、断线或引用解析失败等情况会标记 `impact.incomplete`。此标记不替代流程校验。详见[下游影响](workbench-32.md)。

有待复核节点时，`impact.links` 是与目标版本 `graph.edges` 等长、同顺序的数组。按数组下标关联，不能按端点去重，也不能与当前画布或另一版本的连线混用。缺少此字段的旧响应仍能展示下游摘要。

| `links` 中的值 | 对应连线 |
|---|---|
| `plain` | 普通连线 |
| `condition` | 预测流程条件 |
| `branch`、`classifier` | 条件分支、分类出口 |
| `human`、`error` | 人工操作分流、错误处理分流 |
| `unknown` | 可追踪但入口条件无法解析，同时标记 `incomplete` |
| `null` | 端点无效或不可通过，跳过该连线并保留数组位置 |

服务端不返回路径组合、条件表达式或节点参数。客户端从对应版本的已授权定义读取节点和分支显示名称，按需计算可选出口。详见[只读路径与节点定位](workbench-33.md)。

比较不触发远端发现、执行、保存或恢复。字段来自两个指定版本，不用当前声明补齐缺失字段。详见[版本对比验收](workbench-31.md)。

**对照目标版本的运行记录**

- `GET /api/workflows/definitions/{id}/revisions/{revision}/runs` 返回 `revision`、`items` 和 `next_before`。每次按任务插入顺序从新到旧读取至多 20 条，下一页传 `?before={next_before}`。每条只含任务 `id`、`state` 和状态时间 `timestamp`。
- `GET /api/workflows/definitions/{id}/revisions/{revision}/runs/{task}` 默认返回 `revision`、`run`、`trace` 和以节点 ID 为键的 `nodes`。可选参数 `call` 用于下文的单次调用定位。流程版本号为 64 位、任务 ID 为 32 位小写十六进制。格式不符或重复游标返回 `INVALID_INPUT`。
- 需要专业模式、当前记忆身份、未删除的自定义流程及可见的保存版本。任务必须由该身份持有，记录中包含相同流程 ID 与版本号，且为非调试的独立任务。无显式归属或仅图指纹相同的旧任务不纳入。目标不存在或无权访问则返回 `NOT_FOUND`。
- 最新版本损坏时，目录和版本列表保留 `invalid=true`、`draft=true` 的占位项，不展示损坏正文。不能用该项发起新运行。恢复已核实的旧版本时，在写事务中复查来源和基线，冲突返回 `WORKFLOW_CONFLICT`。
- 不带 `call` 的详情在同一个只读快照中读取任务和事件。无节点事件时返回空对象。每个节点的字段都可能缺失，不能将缺失解释为跳过。

| 字段 | 证据来源 | 含义 |
|---|---|---|
| `state` | `step`、`node_result` | 最近可辨认的节点状态。已终止任务只有启动或等待记录时不推断最终结果 |
| `selected` | 条件分支或分类的 `branch` | 被选出口对应的目标图连线下标数组，索引从 0 开始。该出口下游是否执行需单独看节点事件 |
| `inputs` | 工具节点 `node_result.tool_trace` | 按上游节点 ID `source` 与解析结果 `state` 去重。只提供可识别的显式来源，不含字段路径、参数值或错误正文 |

`inputs` 的 `resolved` 表示读取并解析了上游参数。`omitted`、`fallback_null`、`missing`、`wrong_type`、`unavailable` 分别表示省略、填空值、缺失、类型不符或未能解析。参数解析成功无法证明外部工具收到了数据或业务执行成功。详见[历史运行与路径对照](workbench-34.md)。

**定位单次调用**

`GET /api/workflows/definitions/{id}/revisions/{revision}/runs/{task}?call={event_id}` 只接受一个正整数事件编号，范围为 1 至 9223372036854775807。响应包含 `revision`、`run`、`call`、`location`、`trace` 和 `timeline`。其中 `call` 使用与调用记录相同的字段投影。此参数仅适用于单项任务详情，不能用于运行列表。

`location.name` 是历史流程名称。`location.node` 含节点 `id`、`label` 和任务内节点状态 `state`。缺少状态时为 `null`。`upstream`、`downstream` 按保存版节点顺序列出直接邻接或有明确参数解析证据的节点，另含 `linked` 布尔值和 `inputs` 状态列表。上游用来核对当前节点读取了什么来源，下游用来核对其他节点是否读取当前节点的输出。空列表表示没有可用的读取证据。

`timeline.items` 按事件编号升序返回同一任务和节点的终态调用。以 `call.event_id` 为中心，两边各取最多 20 条。`more_before` 和 `more_after` 标记窗口外是否还有记录。每项包含字符串 `event_id`、`source`、`binding`、`timestamp`、`status`、`attempt`、`duration_ms` 和 `code`，沿用历史记录的 Agent 回执字段和 HTTP 目标隐藏规则。

- 工具或 HTTP 节点的相邻尝试编号连续且来源与绑定相同，才用 `retry_of` 关联上一次事件。缺少对应前序记录时标记 `gap: true`，窗口起点外的记录不作判断。Agent 轮次和调用序号独立显示。
- 工具节点匹配到紧随调用的恢复或调整回执时，可附带 `decision`，取值为 `retry`、`value`、`empty`、`error` 或 `stop`。`interval_ms` 表示配置的重试间隔。重试决定本身不能证明下一次调用已经发生。详见[时间线验收](workbench-36.md)。

`call.status` 对应一次尝试，节点状态和输入证据属于该次任务，可能覆盖多次尝试。服务停用或执行授权撤回不影响有权查看的本人历史，也不会触发重新发现、执行或授权。无关任务的事件、进行中的调用、缺失或重复的节点、已删除流程均不可定位。详见[历史调用节点验收](workbench-35.md)。

`DELETE /api/workflows/definitions/{id}` 接收当前的 `base_revision`。流程所有者确认删除后，目录移除该自定义流程，自动触发停止，运行记录保留。内置流程受保护。

「与当前版本对比」读取打开版本记录时确认的当前版本和所选版本。对比方向是当前版本到所选版本，节点以 ID 匹配，连线按端口、字段和条件匹配。对比读取已保存的定义，恢复时仍以服务端校验为准。

`POST /api/workflows/validate` 接收 `workflow`，可附带本轮 `model_id` 和 `tools`，返回 `runnable` 和 `issues`。自定义图提供 `workflow.debug` 时，按实际调试范围校验目标节点及其上游。问题包含严重级别、原因，以及适用的节点、连线和端口定位信息。错误阻止创建任务，提醒可在运行前核对。

请求附带布尔值 `include_dependencies=true` 时，`dependencies` 返回当前校验范围内的依赖。已有合法锁定指纹且可核对的工具可返回 `current_contract`（64 位小写十六进制）。仅使用本地定义。MCP 须已获只读授权，并在指定本轮工具时入选。工作区契约与画布不一致时依赖标记为 `blocked`。未返回指纹不能推断契约相同。详见[契约预览与定位](workbench-28.md)。

`POST /api/workflows/tools/replacement` 只读预检接收 `graph`、`node`、原工具 `before` 和候选工具 `after`。默认要求两个不同的 MCP 工具。若明确传入 `rebind: true`，则要求前后为同一工具、旧指纹有效且已失配、服务可用并已复核当前只读契约。此时额外返回 `current_contract`。应用前重新请求预检，并核对 `revision`、`current_contract` 和 `errors`。此接口不会更新草稿或保存版本。详见[原工具重新绑定](workbench-29.md)。

同名重绑可选传入 `baseline`，仅含保存版流程的 `id` 和 `revision`。仅当该版本属于当前身份、未删除且节点、工具、旧指纹均匹配时读取历史摘要。未找到本人版本返回 `NOT_FOUND`。基准缺失、节点或指纹不匹配、没有可用摘要时省略 `field_diff` 并保留旧版指纹提示。

- `field_diff.changes[]` 含 `side`（input 或 output）、`name`、`before`、`after`。两侧记录含 `types` 数组与 `required` 布尔值。新增项的 `before` 为 null，移除项的 `after` 为 null。
- `field_diff.partial` 列出记录不完整的方向。空变化列表只代表没有可确认的顶层字段变化，不能据此跳过复核。摘要及权限边界见[字段版本对照](workbench-30.md)。

流程定义可带 `image: {mime, data}`。服务端只接受不超过 512 KiB 且文件头匹配的 PNG、JPEG 或 WebP，图像随流程版本持久化。省略图像会保留原图像，传入 `null` 会恢复默认图标。

`POST /api/workflows/definitions/{id}/runs` 接收 `revision`、`key`、`message` 与 `parameters`，可附带 `model_id`、`tools` 和 `reasoning_effort`。响应是既有任务对象，其中 `metadata.workflow` 保存执行图快照、流程归属与本轮选择。同一个提交标识在同一流程内重放会返回原任务。用户主动重试使用新的标识。执行状态、事件、取消和报告沿用 `/api/tasks/{id}` 及其子接口。

`GET /api/workflows/definitions/{id}/runs` 按最近运行分页，使用 `before` 继续读取。`GET /api/workflows/definitions/{id}/runs/{task_id}` 返回该次输入、版本与任务产物。运行记录可带 `entry: "canvas"` 或自动触发信息 `trigger`。流程对话用运行记录恢复活动手动会话，并允许继续待确认或取消运行。已绑定流程的历史按稳定 ID 归属，早期历史在图版本能唯一匹配时接入。每个流程使用独立的专业会话，普通和画布会话继续使用原有入口。

`GET /api/tasks/{id}/report` 也为已保存最终回复的内置股票流程提供 HTML 报告。已完成运行读最终产物，失败或取消的运行读已保存的回复和来源事件，报告标明终态。运行中、单节点调试及尚无最终回复的运行返回 `NOT_READY`。报告、行情来源、图表沿用同次运行的快照和任务权限。`GET /api/tasks/{id}/mail` 支持读取变量流程的投递回执，包括原先只存入投递节点输出的历史回执。

#### 变量工作流

手动输入节点可通过 `config.session_variables` 声明 `[{name,type,default}]`。这些字段出现在输入节点的输出中，流程对话的 `parameters` 仍只接收普通输入字段。赋值节点配置 `scope: "conversation"`、`name`、`value_type` 和可选的 `operation`。`overwrite` 使用上游 `source`，`reset` 使用本版本默认值。

已保存的手动流程通过定义运行接口启动对话时使用当前所有者的流程会话。`conversation: false` 的画布运行及单节点调试从默认值开始。成功任务和会话更新原子提交。并发更新后，使用旧快照的写入任务终态为 `failed`，错误码为 `WORKFLOW_SESSION_CONFLICT`，可用新的提交标识重试。`workflow_session` 事件记录会话版本、变量名称和读写状态。历史查询不会重新执行该任务。

专业模式的「流程目录 → 新建流程」可创建以自定义字段开头的变量流程，「分析模板」可打开预测分析画布。仍使用第 2 版流程图。开始节点的 `config.fields` 声明字段 `name`、`label`、`type`、`required` 和可选 `default`。类型包括 `text`、`number`、`boolean`、`object` 和 `list`。已保存定义回显 `fields`。需求正文自动映射为开始节点的 `message` 字段，补充字段放在运行请求的 `parameters` 中。没有 `config.fields` 的旧流程继续使用原有预测参数和报告执行契约。

画布可直接运行变量流程。未保存的图通过 `POST /api/tasks` 提交，附带 `message`、`parameters` 和 `workflow` 图快照。已保存且没有草稿修改的流程使用定义运行接口，结果归入该流程历史。

- 变量引用使用 `节点ID.字段名`。模板与 LLM 提示词使用 `{{节点ID.字段名}}`。服务端检查引用属于上游及类型匹配，实际运行只传递命中路径上的值。
- 画布新建分类器初始为 `config.strategy: "model"`，模型必须返回已声明的分类 ID 或显式启用的默认出口 ID。`config.strategy` 省略时与显式 `keyword` 一样在本地按配置顺序匹配，不调用模型。升级可编辑副本时补 `keyword` 并保留 `cases[].match`、出口 ID 与连线。新版条件分支按 IF、ELIF 顺序评估 AND／OR 条件组，只执行首个命中的分支。每个出口有稳定 ID，连线使用 `output` 保存其 ID，默认出口的 ID 为 `default`。普通数据端口可使用字段名，`input` 将数据映射到目标字段，`value` 表示默认依赖。
- 输出节点可用 `config.fields` 声明结构化返回字段。单值字段可以汇合互斥路径，列表字段按连线顺序收集本轮活跃路径的值。多条可能同时写入同一单值字段的连线会产生校验错误。
- 聚合器能省略缺失值、保留 `null` 或报错。赋值节点声明本次运行中本节点的输出变量。参数提取器校验 JSON 对象中的声明字段。列表操作支持等值筛选、升序、切片和取值。
- 知识检索和文档提取沿用本机或私有知识库的运行授权。检索事件 `knowledge_search` 保存各库实际采用的检索方式、降级提示和引用版本。多库检索一旦有库返回检索错误即停止，事件通过 `failure.library_id` 和 `failure.code` 标明失败来源。文档输入为已处理文件的 ID。LLM 沿用配置的模型、调用和费用预算。原有分析型 Agent 支持本地模型的任务指令与显式选择已获授权的只读 MCP 工具。
- 变量输出写入任务产物的 `workflow_outputs`。每条输出包含节点 ID、名称、格式和值。变量流程执行记录由所属工作区保护，输入独立保存在该次运行内。分析报告仍使用原报告节点与接口。

访问 GET `/` 建立 HttpOnly/SameSite=Strict Cookie。GET `/api/session` 返回 csrf_token；所有 POST/PUT/DELETE 都需要同源 Cookie 及 `X-CSRF-Token`。不开放 CORS；校验 Host/Origin，拒绝 DNS rebinding。控制台假设本机账户可信，不是多租户登录系统，不应反向代理到公网。

- GET `/api/{models|mcp|agents}`：列出配置；POST 同路径创建，返回 201。
- GET `/api/{collection}/{id}`：查看；PUT 完整替换配置，未提交的凭据保留；DELETE 删除，无引用才允许。
- POST `/api/models/{id}/test` 使用示例预测测试连接与结构化输出，沿用调用及费用预算。可提交模型的 `config_revision`，成功响应标记测试对应的配置版本。配置更新会生成新的版本标识。
- POST `/api/mcp/{id}/test`：MCP initialize + tools/list + resources/list，返回工具输入/输出 Schema、资源及协商版本。此操作不赋予工具调用权限。
- POST `/api/mcp/{id}/call`：`{"tool":"get_context","arguments":{"subject":"DEMO.SZ"}}`，仅允许被用户标记 read 的白名单工具。
- POST `/api/mcp/{id}/read`：`{"uri":"stock://demo/contract"}`，精确 URI 白名单。
- GET/PUT `/api/settings`：默认模型、角色覆盖、温度、运行限额、邮件授权。
- POST `/api/settings/reset-temperature`：全局恢复 0.2，清空全部角色温度覆盖；模型 profile.parameters 中显式温度保留，可在模型编辑中清除。

配置 id 为服务端生成的 UUID hex。响应增加 id、has_secret、secret_mask、env_keys，绝不返回 api_key/auth_token/env 内容。PUT 时凭据为空字符串/null/未提交均保留；`clear_secrets:["api_key"]` 或 `["auth_token","env"]` 明确清除。API Key 仅在写入请求出现，经服务端 Fernet 加密保存，主密钥不存入数据库。原有数据和环境凭据不迁移。

## 模型配置结构

必填 name；其他字段默认值见 [示例](../examples/control-model.json)。provider 为 mock、openai_compatible 或 ollama；base_url 为 HTTPS 基础地址（例如 `https://api.openai.com/v1`，本机 HTTP 例外）；model 非空；timeout_seconds 1..120，retries 0..3，enabled 布尔。api_key 为写入专用字段。

supported_parameters 声明允许参数，当前支持 temperature、top_p、max_tokens、max_completion_tokens、response_format、seed、presence_penalty、frequency_penalty；parameters 为实际参数映射，须属于支持清单。输出上限 max_tokens 或 max_completion_tokens 必须且只能设置一个（1..32768）。response_format 仅支持 json_object；不支持时通过提示词要求 JSON 并严格解析。不支持任意透传工具调用或未知参数。

temperature_min/max 在 0..2 且 min≤max；不支持温度时从 supported_parameters 排除 temperature，适配器不发送它。实际温度优先级：角色覆盖 > 模型 parameters.temperature > global_temperature。全局默认 0.2，角色 null 表示继承；越界或对不支持模型设置角色覆盖会报 PARAMETER_UNSUPPORTED。模型能力来自用户按厂商资料声明和连接测试，不声称能自动发现所有厂商能力。温度只控制生成随机性，与股票置信度或准确率无关。

input_usd_per_million/output_usd_per_million 仅真实服务必需（每百万 token 的美元单价，非自动报价）；两者缺失时禁止真实推理。每次请求和重试预留 `(UTF8请求字节数+1024)*输入价 + 输出token上限*输出价` / 1e6，不回收预留预算，宁可提前降级。模型输入上限 16 KiB。此为应用侧保守额度，不是厂商账单/实际 token 保证，应同时配置服务商账户限额。

请求 POST `<base_url>/chat/completions`，Bearer API Key；system 指令固定，预测/事实/工具文本/同伴产物只出现在 user 数据中。模型必须输出 `{"conclusion_codes":["MODEL_UP"],"evidence_ids":["prediction:pred-001"],"uncertainty_codes":["MODEL_UNVERIFIED"],"delegate_roles":["prediction","risk","advice"]}`。允许的结论为 MODEL_UP/DOWN/FLAT、INSUFFICIENT、DATA_LIMITED、MARKET_RISK、VERIFY、WAIT、DIVERSIFY；不确定性为 NO_CONFIDENCE/NO_CONTEXT/MODEL_UNVERIFIED。未知内容和证据拒绝，自由文本不进入最终结论；方向冲突记录并排除。无效凭据不重试，429/5xx/网络超时仅在次数/时间/预算范围内重试。

请求的 `data.allowed_evidence_ids` 由适配器根据本轮预测、事实和主角色实际提供的知识片段生成。调用方传入的同名列表会被覆盖，历史记忆不加入当前证据；子角色不增加主角色知识引用。模型返回的 `evidence_ids` 必须为该清单的非空子集，即使结论是 `INSUFFICIENT` 也应标识正在评估的预测。引用预测只标识输入，不代表其准确性已验证。清单在记忆预算估算前生成，仍受同一16KiB输入上限约束。

### 统一模型目录

`GET /api/model-directory` 返回共享分析档案摘要 `analysis` 和当前身份可见的训练版本 `predictions`。分析摘要包括档案 ID、来源、用途、启用状态、聊天、普通分析与知识问答的可用性、有效能力和与配置版本绑定的测试回执。调用方继续通过原 `/api/models` 管理分析档案。Ollama 档案使用本机服务根地址和可选的本机报价，分析调用不发送 Bearer 密钥。

本机 Ollama 的 `POST /api/models/{id}/test` 在连接与声明能力检查后，以合成片段测试引用回答，沿用同一次测试的调用上限和超时预算，不从工作区取文档。`checks.knowledge_answer` 通过时，`verified_capabilities` 增加 `knowledge_answer`，并在 `checks.knowledge_answer.format` 记录这次问答实际通过的格式 `json_schema` 或 `json`。默认导入也会单独尝试约束问答格式。若服务拒绝这类参数，预算允许时仅以合成数据改试普通 JSON。错误数字、错误编号或无效回答不触发这类重试。实际问题和片段只发一次，独立格式判断不增加工作流能力。

问答选择器读取 `knowledge_answer_available` 和 `knowledge_answer_reason`。普通分析使用 `analysis_available` 与 `analysis_reason`，两者独立生效。配置变更后回执失效。升级前没有该项检查的旧回执，仍沿用此前已验证的聊天和分析能力，重新测试后以新结果为准。模型消失或服务不可用时，目录会标明原因。

- `POST /api/model-directory/ollama/discover` 接收 `base_url`。 `POST /api/model-directory/ollama/import` 另外接收 `models` 数组，每项包含 `model` 及可选的 `name` 和 `workflow_capabilities`。同地址同模型重复导入沿用原档案。
- `PUT /api/model-directory/predictions/{version}` 接收布尔 `enabled`，归当前控制台身份。 `GET /api/model-directory/predictions/snapshots` 列出该身份已登记的输入快照。
- `POST /api/model-directory/predictions/run` 接收 `version`、`snapshot`、`subject`、日期 `cutoff` 和交易日 `horizon`。返回 v1 `prediction` 和 `source` 回执。任务提交时校验来源回执归属和内容。
- 连接回执及训练版本启用状态使用现有工作区状态表。旧档案无需迁移。缺少测试回执解释为尚未验证，旧任务缺少新来源字段时照常回看。

## MCP 配置结构及授权

name 必填；transport=streamable_http（默认）或 stdio；前者 url 必填且是 HTTPS/本机 HTTP，可写 auth_token；后者 command 必填，args 字符串数组，env 字符串映射（写入专用、加密），不执行 shell，stdio 子进程在会话退出/超时后由 SDK 回收。命令行参数不是凭据字段，不应放密钥。timeout_seconds 默认 15，范围 1..120。

`POST /api/mcp/presets/local-finance` 接受 `{"source":"demo"}` 或 `{"source":"file","path":"本机 JSON 文件绝对路径"}`，创建一个未授予工具权限的本地金融 stdio 配置。保存前会校验文件结构。响应包含 `profile` 和 `created`。同一来源已存在时返回原配置，各项授权和启用状态随该配置保留。工具发现仍使用 `POST /api/mcp/{id}/test`。

enabled 默认 true；allowed_tools 和 allowed_resources 默认空数组。effects 是工具名到 read/email/deny 的映射，未声明等价 deny。工具白名单和效果类型必须同时匹配；角色工具权限必须是服务授权的子集。主 Agent tools 使用 `<server_id>:<tool_name>`。普通分析的上下文工具接收 `{"subject":预测对象}` 并返回 v1 上下文契约。其他结构需要薄适配器。子 Agent 仅收到预测和已校验事实，无服务密钥，不能再委派。普通模式下，选择通用分析或已安装的专家时，主任务均可代本机角色补查事实。

兼容请求与专业流程省略 `tools` 时，继承启用服务中仍具只读授权的主 Agent 工具。显式传入 `tools: []` 表示此次不调用继承工具。兼容请求显式引用已停用、未授权或用途变更的工具会返回 `PERMISSION_DENIED`。工作流工具目录由 `GET /api/workflows/tools/mcp` 提供。

普通控制台提交 `tool_selection: "installed"` 和显式 `tools` 数组。此路径需要有效的 `X-Memory-Key`，每轮最多 12 项，服务端去重。MCP 使用 `<server_id>:<tool_name>`。内置沪深日线使用 `stock:daily_bars`，并要求适用的已安装专家、本轮沪深标的及 `expert_market: true`。任务接收时校验安装、服务启用、只读白名单、当前契约复核、主 Agent 读取权限及本轮标的。调用前重新校验，并与实际服务发现的工具契约对照。旧请求保留原来的沪深日线授权入口。

- `GET /api/memory/tools` 返回普通分析工具目录及当前身份的 `installed`、`available`、`state` 和 `reason`。内置行情还需确认专家、模型和标的。
- 工具目录额外返回 `market`，包括 `enabled`、`refresh_seconds`、按配置顺序的 `sources` 和普通分析不可用时的 `reason`。配置无法解析时前两项为 `null` 且列表为空。各来源只显示 `label`、`quotes` 和 `bars`。这些字段反映本机声明及依赖状态，读取目录不会联系行情服务。大厅快照仍由原有展示接口独立维护。
- `stock:market_context` 和 `stock:daily_bars` 安装后，目录项包含 `market_revision`。普通控制台授权时记录此值，在 `POST /api/tasks` 中随工具选择发送。此可选字段为 64 位小写十六进制字符串，绑定本次安装和行情来源顺序。随其他工具单独提交、来源变更或卸载重装后沿用旧值都会被拒绝。旧客户端省略该字段时按请求接收时的版本校验。版本无法取代标的、身份、专家及本轮授权。见[数据源设置](workbench-48-sources.md)。
- `POST /api/memory/tools/preview` 接收 `subject` 和可选的 `generated_at`，返回 `checks`，每项含 `binding`、`reason` 及失败时的 `code`。仅检查当前身份已安装且获准读取的 MCP 工具，兼容项的 `reason` 为 `null`。预检读取本地发现契约并复用任务提交的参数校验，不连接 MCP 服务或修改授权。该接口适用于普通模式。
- `PUT /api/memory/tools/{binding}` 安装指定绑定，`DELETE` 卸载。操作幂等，都返回更新后的目录。安装状态按工作区与身份持久化。
- 行情计算工具 `stock:price_performance`、`stock:price_averages` 和 `stock:price_volatility` 读取最多 20 个已校验的观测点。`stock:price_volatility` 返回相邻观测区间样本数、下跌占比，以及至少三个价格时的对数收益样本标准差。普通分析获得本地计算事实，适用专家可按需提取结果作为工具证据。
- 预测复盘工具 `stock:forecast_history`、`stock:forecast_evaluations` 和 `stock:forecast_errors` 读取当前身份、同标的、同合成标记、普通模式下已完成的关联归档，最多使用 10 个去重预测。数据和评价均以本轮预测生成时间为截止点。`stock:forecast_errors` 限同一模型版本和周期，有本轮评价定义时使用其指标和单位，否则采用最近可比评价的指标和单位。结果包括样本数、平均绝对误差和实际值减预测值的平均偏差。
- 通用分析选择已安装的 `stock:market_context` 时，须同轮提交 `market_subject`，并与本轮预测的沪深代码匹配。工具先检查本轮是否已有至少两个可用的观测价格。已有时记录 `not_called`，其余价格工具继续使用原序列。需要补齐时，使用工作区 `market.json` 支持未复权日线的行情源，从最近 60 个自然日取最多 20 个截至预测生成时点的未复权收盘价，再执行选中的本地价格计算工具。已安装行情工具在发起查询前和结果返回时重新校验安装、来源和行情启用状态。
- `POST /api/mcp/{id}/test` 记录发现结果并返回 `discovery_token`。`POST /api/mcp/{id}/tool-review` 接受 `{"discovery_token":"…","tools":["get_context"]}`。复核仅适用于本次发现且已在服务中配置为只读的工具。端点、凭据或工具契约改变时须重新发现并复核。服务授权及主 Agent 设置仍由原接口管理。 连接配置写入与工具复核是两个独立请求。配置保存成功后，如果复核返回 `CONFIG_CONFLICT`，应重新测试、发现和复核，请勿重复创建服务。运行时在派发前及读取返回后复核当前授权。
- 使用 `tool_selection: "installed"` 时，若已复核的 MCP 入参 Schema 将 `as_of` 声明为必填的 `string`（`format: "date-time"`），主 Agent 执行适配器会传入本轮 `prediction.generated_at`。专家模型的工具声明仍只提供受限的 `subject`。服务端拒绝任何 `available_at` 晚于截止时间的事实，回执代码为 `TOOL_FUTURE_DATA`。通用上下文的 24 小时事实时效规则仍适用。仅接收 `subject` 的工具、旧请求和专业节点沿用各自的参数契约。可运行示例见 [本地金融资料 MCP](console-workbench.md#安装本地金融资料-mcp)。
- 新式普通任务的 `metadata.request.tools` 保存提交时的绑定、工具名和来源。报告的 `analysis.tool_receipts` 区分 `returned`、`empty`、`failed` 和 `not_called`。证据回执记录来源、数据截止时间及合成标记。专家的 `expert_tools` 保留可引用的证据 ID。卸载后仍可按任务原有权限读取历史。
- 专家每轮最多产生两条工具补查回执。模型可在同一次响应提出两项查询，服务端逐项检查授权和额度，再执行已选工具。专家沪深日线以 `prediction.generated_at` 为截止，使用未复权收盘价。新式选择中，未调用的工具可带 `EXPERT_TOOL_NOT_NEEDED`、`EXPERT_TOOL_UNAVAILABLE`、`EXPERT_TOOL_LIMIT` 或实际权限错误码。只有取得证据的 `expert-tool:*` 可作为研判引用。
- 专家同时请求 `stock:daily_bars` 与已选价格指标时，先执行日线查询。指标优先使用当前已校验的观测价格，所需样本不足时可消费本轮较早成功返回的日线。使用该来源的指标回执带 `input_evidence_id`，指向同一报告中的日线回执。
- `GET /api/tasks/{id}` 的 `metadata.tool_activity` 按提交顺序返回每个工具的绑定、来源、状态及本地客户端发起次数 `attempts`。调用前权限或契约校验失败显示 `before_dispatch_failed`，发起次数为 0。已发起的调用在任务取消或异常结束时仍无回执，分别显示 `canceled` 或 `interrupted`。任务尚未结束且未发起的工具显示 `pending`。旧任务沿用保存的回执，无法确定次数时返回 `attempts: null`。此视图沿用任务读取权限。

官方 SDK 负责 MCP initialize、版本协商、stdio/Streamable HTTP 会话、SSE 和回收。发现分页最多 10 页；输入/输出按 JSON Schema 校验，不接受会触发外部网络读取的 Schema 引用。支持 structuredContent 或单个 JSON text 对象；非 JSON 文本不能用作事实。资源内容按受限 JSON 包装返回 UI，作为不可信数据展示，不进入 system 指令。工具 schema/描述不授予权限，服务声明 readOnlyHint 也不替代用户授权。服务配置本身可启停/编辑/删除，停用后调用拒绝。

MCP 邮件工具须接受 `recipient,subject,text,html,idempotency_key`，返回 `{status:"submitted"|"sent"|"simulated"}`；其他状态按 uncertain 处理。工具不匹配此契约时需服务端薄适配，不假装通用服务都能发送。邮件调用同时要求工具白名单、effects=email、settings.mail 指定此服务/工具、recipient_allowlist 精确匹配和 synthetic 授权；每个任务最多一封。持久化发送标记避免重复；MCP 异常结果不确定时不自动重发。file/smtp 沿用原邮件 outbox 重试；普通 API 通过原适配器接入，不能在 MCP 配置里假称已经支持协议。

## 协作配置与任务 API

settings.default_model_id 可空（运行时将明确降级），agents 包含 main/prediction/risk/advice，每项为 model_id、endpoint_id、temperature（均可 null）和 tools 数组。main 固定本机编排，子 Agent 可指定外部 endpoint。外部 agents 配置必填 name/url，可选 enabled、timeout_seconds（默认20）、cost_ceiling_usd（默认0.01）、auth_token（加密）。远端调用按配置费用上限预留，向远端传同一额度，远端必须同意执行相应预算；不把第三方自报费用当可强制控制的账单。

limits 默认 `{max_subagents:3,max_depth:1,max_calls:8,timeout_seconds:90,child_timeout_seconds:20,budget_usd:0.1}`。支持最多3个叶子子 Agent、总深度上限0..3（当前叶子禁止递归，因此有效深度最多1），全局最多4个同时运行的主任务。所有模型尝试、MCP 工具及外部 A2A 委派均计入调用预算；发现/读取为用户直接操作，以各自超时控制；其连接测试单独计预算。本机子任务并发执行，共享预算并按计划顺序合并。未指定分工时，auto 在事实多于 1 条或 metrics 非空时视为复杂，complex 允许主 Agent 自行决定，simple 不委派。

子角色的 `settings.agents.{prediction,risk,advice}.budget_usd` 可省略或传 `null` 来使用共享上限，也可指定 0 至 100 的有限数。0 只允许免费请求。按独立上限和共享剩余额度中较小者约束，`children[].usage` 和 `step.role_usage` 可返回 `budget_usd` 及 `reserved_usd`。预留金额不等同账单。含子角色的报告可含 `analysis.agent_review` 和 `analysis.tool_receipts[].role`。参见[证据范围与冲突处理](workbench-round2-workflows.md#角色证据和资料时点)。

#### 角色时限和调用上限

现有 `GET /api/settings` 和 `PUT /api/settings` 的 `agents.prediction`、`agents.risk`、`agents.advice` 支持两个可空整数。`max_calls` 范围 1–50，`timeout_seconds` 范围 1–120 秒。缺省或 null 继承运行边界。主 Agent 使用 `limits`，不接受非空角色上限。无新路由或数据库迁移。保存设置仍需提供完整配置。

在角色启动时将其限制与父任务有效限制取小。工具、模型尝试、对端请求与轮询共同消耗角色和父任务额度。主任务的 `usage.calls` 已含子任务消耗，统计时不要再相加。子任务从启动到结束的步骤事件带 `role_usage`，报告的 `children[].usage` 返回 `calls`、`max_calls`、`timeout_seconds`。这里的时限是上限，父任务剩余时间可能更短。`ROLE_CALL_LIMIT` 表示子角色用完次数，`CHILD_TIMEOUT` 表示子角色超时。运行期间的权限变更仍需复核，修改限额从下一次提交生效。

#### 普通模式的单轮角色分工

在 `POST /api/tasks` 的普通模式请求里，保留原有 prediction 等必填参数，按需添加以下字段。工具标识使用本工作区实际服务 ID 和工具名。

```json
{
  "complexity": "auto",
  "reasoning_effort": "extreme",
  "tool_selection": "installed",
  "tools": ["svc:quote_snapshot", "svc:filing_snapshot"],
  "role_tools": {"prediction": "svc:quote_snapshot", "risk": "svc:filing_snapshot"}
}
```

- `role_tools` 仅限 prediction、risk、advice。每个角色最多一项，绑定不重复。分工显式启动这些角色，占用现有委派额度。需要 auto 或 complex，强度为 extreme 或 ultra，且工作区限额允许委派。
- 工具必须属于本轮 tools，且已在当前身份安装并通过契约复核。服务须允许 read，设置中 agents.main.tools 和对应本机角色的 tools 均须包含该绑定。撤销主 Agent 绑定会一并移除该绑定已有的角色授权。
- 未分派的工具仍按原路径处理。分派工具由主任务代查，仅给对应角色增加通过校验的事实。发现、发出请求、接收响应和汇总时会复核。可重试的 MCP 连接异常或超时最多补试一次，受共享预算限制。单角色失败时可降级，同编号内容冲突阻断成文。
- 可同时提交已安装的 `expert_id`。例如选用 `research-notes` 并只分派 `prediction` 的行情工具，专家按需补查剩余的财报工具。分派的绑定不进入专家的工具声明，角色也不会收到专家独立补查的回执。专家补查会为明确分工和汇总保留调用次数。角色事实和专家回执可在最终汇总时一同引用。
- `metadata.request.role_tools` 表示用户的分工意图。实际调用次数看 `metadata.tool_activity`，角色事实编号见 `analysis.tool_receipts[].evidence_ids`，角色引用见 `children[].result.evidence_ids`，专家引用见 `analysis.expert_review.findings[].evidence_ids`。专业模式与外部 A2A 对端不接收此项授权。

- POST `/api/tasks`：必填 prediction（v1）；可选 context=null、complexity=auto/simple/complex、notify=false、recipient=null、depth=0。返回202 A2A Task；状态持久化。
- GET `/api/tasks`：分页列出任务，默认升序（旧到新），`?after=<rowid>&limit=≤100`，响应为 `{items,next_after}`。传 `order=desc` 时改为从新到旧，游标改用 `before`，响应为 `{items,next_before}`；两个参数可跨页续取，不要同时理解成同一种语义。查询串只接受 after / before / limit / order，其他键或重复键返回 `INVALID_INPUT`。请求不带 `X-Memory-Key` 时只返回未绑定会话的任务。
- GET `/api/tasks/{id}`：任务与产物。POST `/api/tasks/{id}/cancel`：取消，终态不可再次取消。进程重启将中断任务标 failed/INTERRUPTED，不自动重新产生外部效果。

Task 为 `{kind:"task",id,contextId,status:{state,timestamp},artifacts:[]}`。state 为 submitted/working/completed/failed/canceled；失败有 metadata.error。metadata.request 是提交时的只读回显（subject/direction/horizon/confidence/synthetic/notify/recipient/goal/conversation_id），只用于列表展示，不参与执行，也不会据此重新校验输入。completed 产物 DataPart 含 analysis（原契约，mode=orchestrated_bounded）、children（每项角色/状态/依据/不确定性）、conflicts（排除的冲突）、usage（调用数和费用预留）、mail、report_path。analysis.status=degraded 是明确的降级结果，不伪装成正常 LLM 输出。

## A2A 0.3 互操作子集

发现 GET `/.well-known/agent-card.json`（main）或 `/a2a/{role}/agent-card.json`；JSON-RPC POST `/a2a/{main|prediction|risk|advice}`。Agent Card 声明 protocolVersion=0.3.0、preferredTransport=JSONRPC、streaming=false、pushNotifications=false。不声称兼容 A2A 1.0 或完整协议实现。

支持 `message/send`、`tasks/get`、`tasks/cancel`、`knowledge/search`；TaskIdParams `{id}`。message/send.params.message 为 `{kind:"message",role:"user",messageId,contextId?,parts:[{kind:"data",data:…}]}`。main data 为 TaskRequest；子角色 data 为 `{role,prediction,facts,depth:1,tools:[],cost_ceiling_usd?}`，返回 completed Task，其 artifact DataPart 是模型输出结构，经主 Agent再次校验。主任务非阻塞返回 submitted/working，调用 tasks/get 查询。子任务是同步非流式执行，有明确超时和结构化失败，不开放任意主机上的 Agent 创建。

`knowledge/search` 仅返回证据，`effect=read`。`params` 要求 `query`，可选 `library_id`、`as_of`、`cutoff_at`、`start_date`、`stock_code`、`entity` 以及[检索参数和 A2A 示例](knowledge-modes.md#5-外部-a2a-检索)中的过滤和排序条件。每次限一个库。需另带 `X-Memory-Key`。Bearer 令牌只证明能调用服务。通过 `knowledge-acl --role <role> --domains 研报,产业` 限定可读的一级域，如 `研报/行业/跟踪` 的 `研报`。默认无授权。检索前和返回前都检查角色、身份、授权域和来源。未授权、越权参数、缺少密钥分别返回 `PERMISSION_DENIED`、`INVALID_PARAMS`、`FORBIDDEN`。这些错误与检索成功但无命中分开处理。

响应的 `role`、`effect`、`domains` 用于核对实际权限。`aliases` 给出查询同义扩展，例如 `[{"alias":"营收","canonical":["营业收入"]}]`。`anchors` 标明主体，`source=query` 表示从问题识别，`source=param` 表示来自 `entity` 或 `stock_code`。遇到“该公司”等无明确主体的提问，应同时检查 `warnings`。读、取消或恢复历史任务沿用任务归属和资料权限检查。

JSON-RPC 错误 -32600 请求不合法、-32601 未支持方法、-32602 参数错误、-32001 找不到任务、-32002 不可取消、-32003 拒绝访问；不包含内部异常正文。浏览器使用会话/CSRF；外部 A2A 客户端使用服务端环境 STOCK_PREDICT_MAILER_A2A_TOKEN 对应的 Bearer token（未设置则不开放 Bearer 通道）。A2A 凭据是单独配置，不复用模型 Key。当前监听本机，外部远程部署需要另行实现 HTTPS、身份与网络隔离。

`knowledge/search` 也接受可选的 `library_id`，省略时兼容默认库。请求身份必须拥有所选库，角色一级域规则在排序和 Top K 之前生效。知识库维护、旧 ID 映射与证明材料见[知识库迁移、切换与回滚](knowledge-cutover-runbook.md)。

## 官方依据与兼容边界

- [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)：兼容请求结构与生成参数。温度支持须按具体模型声明。
- [MCP 官方 Python SDK](https://github.com/modelcontextprotocol/python-sdk)：本项目锁定 1.30.0，通过本地已安装 SDK 源码和真实会话测试核对 ClientSession、stdio、Streamable HTTP；主分支已出现不同版本接口，不混用。
- [A2A v0.3 规范](https://a2a-protocol.org/v0.3.0/specification/)：JSON-RPC、Agent Card、Message/DataPart、Task/Artifact 与生命周期。按此明确版本实现有限子集。


## 2026-11-08 修复后的接口补充

本节优先于旧版“未实现”说明；前端文件未修改。仍为可信本机同源 session/CSRF 模型。会话任务的以下所有资源均要求原 owner 的 X-Memory-Key；无会话任务属于本机控制台操作者。

- GET `/api/tasks?after=0&limit=50`：`{items:[Task],next_after:整数或null}`。after 是任务存储游标，递增读取，limit 1..100；过滤其他 owner 的任务。不是按更新时间排序的状态订阅，列表中的状态需重新读取。
- GET `/api/tasks/{id}/report` 提供 UTF-8 HTML。GET `/api/tasks/{id}/analysis` 提供预测报告的结构化 JSON。服务端从保存的任务产物渲染，内置股票报告也可使用已保存的最终回复及来源事件。产物尚未生成时返回 400/`NOT_READY`，未知任务返回 404，其他 owner 返回 403。
- GET `/api/tasks/{id}/mail`：读取该任务绑定的投递记录，返回当前公共状态（id/status/attempts/next_attempt/error）。多个收件人时，`deliveries` 包含各自的最新回执，状态不同时汇总为 `partial`。旧 MCP 回执仍能读取持久标记。未请求邮件为 `{status:"not_requested"}`，`submitted` 表示渠道已接收提交。
- POST `/api/tasks/{id}/mail/resolve`：`{delivered:布尔}`，仅 file/smtp uncertain 状态可人工留痕确认；不发邮件、不改写 EML。MCP 人工恢复和三队列统一管理仍按 mail-core-plan 独立迭代；没有浏览器批量 drain/send 接口。
- GET `/api/conversations/{id}?before=N&limit=20`：messages 按时间正序展示本页，next_before 非空时继续读取更早消息；before 为排他的 seq，limit 1..100，默认最后20条。
- GET `/api/{memory|conversations}?before=N&limit=100`：分页响应 `{items,next_before}`，limit 1..100，before 是排他的存储游标。没有查询参数时保留旧版数组响应。会话列表分页按创建存储顺序，不保证 updated 排序。
- DELETE `/api/conversations/{id}`：删除消息、摘要/检查点、待写记忆；运行中的会话返回 BUSY，先取消任务。已写长期记忆保留并可单独删除；任务归属绑定保留，删除会话不会公开私人报告。GET `/api/conversations/{id}/export` 返回完整消息 JSON（id/messages）；DELETE `/api/memory/access` 撤销当前访问密钥，运行中的私人任务会返回 BUSY。撤销不等于删除资料，不返回新密钥；应先完成导出和清理。pending 队列分页已补齐，见下节。
- `GET /api/memory/profile` 返回当前访问密钥对应的 `name`、`custom_name` 和 `avatar`。使用 `PUT` 可独立更新 `name` 或 `avatar`，也可一起保存。显示名称最多 40 个字符，空字符串恢复默认名称。头像接受最大 512 KiB 的 PNG、JPEG 和 WebP，传入 `{"avatar":null}` 移除。资料按所有者加密保存，普通模式与专业模式共享。修改需要同源会话和 CSRF。
- `GET /api/memory/profile/activity` 统计当前身份与 `X-Analysis-Mode` 的最近 28 个 UTC 日任务活动，未指定模式时读取普通模式。使用任务状态更新时间分桶，返回 `mode`、`completed`、`running` 和按日期排序的 `days`。工作流节点调试、子任务和没有个人归属的历史记录不计入统计。

任务字段补全：prediction/context（无会话首次必需 prediction）；complexity=auto/simple/complex；notify=false、recipient=null、depth=0；reasoning_effort=null（继承默认五档）；chart_data=null；goal=overview/risk/comparison；conversation_id=null；message 最多4000字符；constraints 最多12项；report_format=null/brief/standard；remember 最多10个 MemoryEntry；fresh_context=false；knowledge_query 最多4000字符；knowledge_to_model=false。未知字段拒绝，知识检索需会话与私有密钥。不是上游任意JSON的透传口。

`GET /api/session` 返回 `priority_model_calls: true` 时，普通分析可用 `priority_processing: true` 为本次主模型调用请求优先档。OpenAI 兼容模型须配置 `priority_pricing` 的每百万 token 输入及输出单价。控制台按优先档价格预留预算，随后发送 `service_tier=priority`。Mock 会在任务事件里记录模拟选择。

事件恢复：GET `/api/tasks/{id}/events?after=N` 每页最多100，客户端保存已处理的最后seq，循环排空，重连沿用游标。另读任务 status 判断 completed/failed/canceled；step completed 不代表任务成功。重启中断为 failed/INTERRUPTED；不要自动重发任务或邮件。不是 SSE/WebSocket。

知识证据：主模型只接收服务端从有权检索结果中选择、重新校验版本hash/元数据的完整片段；证据数组最多4000 UTF-8字节，并为主输入预留空间。放不下的片段整体跳过，KNOWLEDGE_BUDGET 明示；不截断财务句子、不移除来源定位。source_material 为不可信资料，模型仍只能选择预定义结论代码，只有包内 citation_id 加入主模型白名单。analysis.knowledge_evidence 包含 as_of/results/used_ids，HTML和邮件共用该快照。知识声明仍不等于独立验证事实，不能用于训练发布。超长用户约束、近期会话本身仍可能触发上下文限制，真实厂商token预算另待验。

提交图表数据的位置：`chart_data` 是**任务顶层字段**，不要塞进 `context`。`context` 只接受
`schema_version`/`context_id`/`subject`/`facts` 四个键，多一个 `chart_data` 就会被判 `INVALID_INPUT`。
`examples/context.json` 是 CLI（`run`）与 Agent 契约的样例，里面带 `chart_data`；把它原样 POST 给
`/api/tasks` 会失败——要么把 `chart_data` 提到顶层，要么删掉该键。图表时间也有约束：`observed` 必须
不晚于 `prediction.generated_at`，`forecast` 必须晚于它，否则报「图表时间与预测生成时间不一致」。

上游模型仍需交付 docs/interfaces.md 中严格 v1 prediction 和可选同标的 facts/chart_data；不交付任意权重让默认入口加载。真实模型、Embedding、第三方MCP/A2A与邮箱收件均未验证。上传继续是 JSON base64，不是 multipart；知识最大原件10MiB、上传请求15MiB，其他JSON请求1MiB。错误继续使用 `{error:{code,message,retryable}}`。


## 2026-11-08 续轮：pending记忆分页

GET `/api/memory/pending?limit=100` 返回 `{items:[待写条目],next_before:整数或null}`，使用原同源session和X-Memory-Key授权。条目保留 id/source_conversation/source_message 与记忆内容。limit默认100、范围1..100；before默认2^63−1、范围0..2^63−1，是排他的数据库行游标。按游标倒序读取，next_before非空时用于下一页；为空表示本次扫描已到末尾。读取不消费记录，不触发向量写入或模型调用。

无查询参数时兼容旧数组响应（最早100条）。使用带 limit 的分页形式获取全部待写记录。待写和会话列表分页接受单个 before、limit。未知、重复、空值、非整数和越界分页参数返回 400/INVALID_INPUT。游标适用于同一所有者、模式和查询条件。后台写入成功会移除待写记录。扫描中新加入的较大游标记录从下一次首页刷新获取。

## 记忆管理列表和来源

- `GET /api/memory?limit=20&q=铜价&kind=watchlist` 返回 `{items,next_before}`。可选 q 最多 80 字符。服务端先按所有者、声明的模式及可选 kind 过滤，再对正文、标签、标的和数据版本做 NFKC 和大小写归一化，空白分隔的词需全部命中。空 q 或空 kind 表示全部。游标按存储行倒序，同一时间戳仍有确定顺序。列表在并发写入时可刷新首页重新读取。无查询参数时继续返回旧版数组。
- `GET /api/memory/{id}/source` 返回 `{source_conversation,source_message,message}`。长期条目和源消息均须属于已验证所有者与同一模式。来源缺失、已删除或属于其他所有者时返回 404。请求显式声明了其他模式时返回 403。读取来源使用与管理列表相同的会话和身份凭据。
- `PUT /api/memory/{id}` 保留原始来源。更正命中另一条目的去重键时返回 409/`MEMORY_CONFLICT`，保留两条数据及原待写队列。历史兼容模式沿用现有只读规则。

HTTP联调覆盖205条记录、多页去重与完整性、删除后续读、新增后刷新、跨owner隔离、读取不消费和非法参数。超16KiB知识检索的预算回归与正式HTML/analysis JSON/本地模拟EML引用链路已补验。真实外部模型与邮箱收件仍不在本轮验证范围。

## 2026-12-18 普通模式历史报告对比

`GET /api/tasks/compare?left=<任务一>&right=<任务二>` 要求有效个人身份、`X-Memory-Key` 和显式 `X-Analysis-Mode: standard`。参数各一次，ID 为 1 至 64 位英文字母、数字、下划线或短横线，须互不相同。证券代码从已保存的预测读取，支持沪深北的前缀及点分后缀形式。

- 参数错误、同一任务、非标准证券代码或不同市场及标的返回 400。身份或模式无效返回 403。只要有一份不属于本人的普通模式已完成主报告，统一返回 404，包括已删除、调试与子任务。
- 返回 `symbol`、按左右顺序的 `items` 和 `issues`。每项含 `id`、`updated`、`analysis_status`、`analysis_model`、`generated_at`、`valid_until`、`horizon`、`model_version`、`synthetic`、`direction`、`value` 和 `value_unit`。时间使用带时区的 UTC 表示。字段缺失或无法识别时为 `null`。不返回会话内容、投递地址或模型配置。
- `incomplete` 表示缺少关键字段或有效期异常，`degraded` 表示存在降级分析。`source` 对应合成标记不同，`output` 对应预测类型不同。`horizon`、`generated_at`、`valid_until` 和 `value_unit` 分别表示预测周期、生成时间、有效期和数值单位不同。空数组仅表示未发现这些问题。

操作与复测见[历史报告对比](workbench-48-comparison.md)。

## 2026-12-17 普通模式快速股票查询

`GET /api/tasks/stock?symbol=SH600519` 需要有效控制台身份、`X-Memory-Key` 与显式 `X-Analysis-Mode: standard`。只接受一个 `symbol`，使用六位数字加市场前缀或点分后缀，支持 SH、SZ、BJ，忽略大小写及首尾空格。裸数字、重复参数和附加参数返回 400。无身份或模式不符返回 403。

响应包含标准代码 `symbol`、是否已在自选 `watched`、个人清单版本 `revision` 和 `latest`。无匹配时 `latest` 为 `null`，有匹配时结构同最近研究的单条摘要，含精确匹配份数 `count`。仅匹配本人普通模式已完成主报告。清单与摘要分别只读查询，不返回其他自选代码，不访问行情或校验证券是否实际上市。

加入自选时向 `PUT /api/memory/watchlist` 提交 `action=add`、`symbol` 和当前 `revision`。版本冲突返回 409，应重新查询后再由用户决定是否加入。历史回看和新建分析操作见[快速股票查询](workbench-48-lookup.md)。

## 2026-12-17 普通模式报告中心

`GET /api/tasks/reports` 逐份返回本工作区当前身份的普通模式已完成主报告。需要有效控制台身份、`X-Memory-Key` 及显式 `X-Analysis-Mode: standard`。缺少个人身份或模式不符返回 403。排除专业、旧模式、子任务、调试、无归属以及缺少有效标的的记录。

|查询参数|规则|
|---|---|
|`q`|最长 200 个可打印字符，忽略大小写，按标的字面子串匹配。沪深北完整证券代码支持前后缀归一，`%` 和 `_` 按普通字符处理|
|`start`、`end`|可单独指定。`YYYY-MM-DD`，上海日期按 UTC+08:00 换算，含首尾两天|
|`status`|`all` 为默认值，`ok` 正常，`degraded` 降级，`unknown` 状态缺失或未识别。这里筛选的是分析结果，任务本身均已完成|
|`limit`、`before`|每页 1 至 50 份，默认 10。保持原筛选条件，将上页 `next_before` 原样传回。错误或重复参数返回 400|

先组合筛选，再按 UTC 更新时间和记录行号倒序取页。每次读取独立快照。响应含 `items` 和 `next_before`，末页游标为 `null`。每项含 `id`、`subject`、`updated`、`analysis_status`、`model_version`、`synthetic` 和 `conversation_id`。时间不可解析时为空字符串，模型版本最多 100 字，分析状态或合成标记缺失时为 `null`。只有原会话的最后一轮会带可续接的会话 ID。预览仍使用 `GET /api/tasks/{id}/report` 并重新校验归属。

示例请求为 `GET /api/tasks/reports?q=SH600519&start=2026-01-01&end=2026-01-31&status=ok&limit=10`。完整操作与测试见[个人报告中心](workbench-48-reports.md)。

## 2026-12-17 普通模式最近研究

`GET /api/tasks/research` 需要有效控制台身份、`X-Memory-Key` 和显式 `X-Analysis-Mode: standard`。只返回当前工作区该身份的普通模式已完成主任务，排除子任务、调试、无归属任务及缺少有效报告标的的记录。分析降级的报告仍可查询。无新增数据表。

- 默认按报告中的预测标的归并，每个标的只返回最近一份。`subject` 可指定完整标的，此时逐份返回同一标的的历史。沪深北六位代码统一市场前后缀和大小写，其他可打印文本去掉首尾空格后精确匹配，最长 200 字。
- `limit` 默认为 10，范围 1 至 50。按任务更新时间和记录行号倒序。下一页保持原筛选条件并传回 `before`。分组在翻页前完成。过滤条件或游标格式错误返回 HTTP 400。各次查询独立，期间发生增删时可刷新查看最新状态。
- 响应含 `items` 和 `next_before`，末页游标为 `null`。每项含任务 `id`、`subject`、该标的报告总数 `count`、UTC 更新时间 `updated`、合成标志 `synthetic`、`analysis_status`、上游 `model_version` 与 `conversation_id`。模型版本显示前 100 字。分析状态为 `ok`、`degraded` 或未知时的 `null`。
- 只有该任务仍对应本人的普通会话最后一轮时才给出会话 ID。前端继续前还会核对原会话的当前任务和最后一轮。删除会话后原报告保留私有归属，仍可用 `GET /api/tasks/{id}/report` 回看。删除最新任务后刷新会回退到同标的上一份可读报告。

[使用说明和验证记录](workbench-48-research.md)包含复测命令与开销。

## 2026-12-16 普通模式个人自选股

`GET /api/memory/watchlist` 和 `PUT /api/memory/watchlist` 仅接受有效控制台身份和显式的 `X-Analysis-Mode: standard`。密钥沿用 `X-Memory-Key`，写操作须带 CSRF 令牌。未指定模式、其他模式或无有效身份时拒绝访问。清单按工作区与身份分开加密保存，独立于会话及长期记忆策略。

读取返回 `{"revision":0,"symbols":[],"limit":100}` 形式的快照。按添加顺序返回代码。更新时带上刚读到的版本，每次增删一只证券，例如

```json
{"revision":0,"action":"add","symbol":"sh600519"}
```

成功返回整个清单，例中代码保存为 `600519.SH`。`action` 可取 `add` 或 `remove`。沪、深、北市场代码接受六位数字加后缀或市场前缀加六位数字。版本必须是非负整数。字段、格式或容量错误返回 HTTP 400。旧版本写入返回 HTTP 409 `MEMORY_CONFLICT`，需重新读取后由用户决定是否重试。相同版本重复添加已有代码或移除不存在的代码不会递增版本。最后一只移除后保留版本号。

清单接口只做格式校验，不调用行情、模型或投递服务。[使用与验收记录](workbench-48-watchlist.md)列出了预填限制和重启回执。

## 2026-12-16 每日市场复盘模板

专业模式通过 `GET /api/workflows/definitions` 读取 `stock-daily-review`，沿用 `POST /api/workflows/definitions` 创建副本。用 `POST /api/workflows/definitions/{id}/runs` 运行，按 `GET /api/workflows/definitions/{id}/runs/{task_id}` 回看。沿用原身份和版本检查，无新增路由或数据库迁移。

`market_breadth` 节点绑定五个上游文本变量，分别是清单 `universe`、对照日 `previous`、复盘日 `session`、复权口径 `basis` 和行情表 `quotes`。输入格式见[示例](professional-workflow.md)。清单重复、日期非法、口径选项无效或表格格式错误等触发 `WORKFLOW_VALUE`。

- `value` 是 `market_breadth.v1` 对象。`expected` 等于 `valid_count`、`missing_count` 和 `excluded_count` 之和。`valid` 保存有效行、方向 `direction` 和涨跌幅 `change_pct`，以百分数表示。方向按原价比较，涨跌幅四舍五入至小数点后四位。`missing` 为未上报的代码列表。`excluded` 保存原因和该证券的全部原始记录。`outside` 及 `outside_count` 按清单外或无效代码的行数计算，不影响清单覆盖。
- `status` 取 `complete`、`partial`、`unavailable`，分别表示清单全部、部分、没有有效数据。`counts` 包含 `up`、`flat` 和 `down` 三个家数，全部无效时为 `null`。无法统计仍可成功生成说明。
- 节点另提供文本端口 `status` 及数字端口 `valid_count`、`missing_count`、`excluded_count`，供条件节点直接引用。默认模板的最终输出为 `breadth` 对象及 `summary` 文本。

## 2026-12-15 行业研究模板

`GET /api/workflows/definitions` 的专业模式目录新增 `stock-industry-review`。沿用既有流程副本、运行与历史接口。`industry` 节点配置将 `target`、`period`、`classification`、`samples` 分别绑定到上游文本变量。默认值为合成示例，正式使用请传全四项。[样本表说明](professional-workflow.md)列出格式和示例。

节点返回对象 `value`。模板最终输出 `comparison` 和 `summary`。`comparison.status` 为 `ok` 时有同业中位数 `median_pct` 和目标减中位数的百分点差 `difference_pp`。`unavailable` 表示目标缺失或无效，`insufficient` 表示有效同业不足两家，两种情况下统计值均为 `null`。`subject`、`peers` 和 `excluded` 记录目标、同业及排除行，包含输入行号和来源。格式、表头、行数或参数错误触发 `WORKFLOW_VALUE`。缺失的上游绑定由流程校验定位到对应字段。

## 2026-12-15 知识库精确截止时间

`POST /api/knowledge/documents` 支持在 `metadata` 中成对提交 `published_at` 和 `available_at`，时间须含时区偏移。可用时间须大于等于发布时间。字段不完整或与对应日期矛盾返回 400。

`POST /api/knowledge/search`、`/api/knowledge/answer` 和 `/api/knowledge/rag` 增加可选的 `cutoff_at`。传入时按绝对时刻检索，响应带 `cutoff_at` 及 `prior_day_only=true`。仅有日期的资料和表格行须早于截止日。`as_of` 可省略，填写时须等于截止时间在所给偏移下的日期。仅传 `as_of` 或省略两项时，实时检索按北京时间（UTC+08:00）解释日期，过往日期截到当日最后一微秒，今天截到请求时刻。未来日期返回 `INVALID_INPUT`。这种上限在响应中标记为 `prior_day_only=false`，可包含只有日期的同日资料。召回历史以 `effective_cutoff_at` 单独记录自动上限，`filters` 保留用户选的日期，载入时不把隐含上限变成手填时刻。兼容旧记录中附带 `prior_day_only=false` 的自动上限。RAG 保留原有显式发送授权。预测分析以预测生成时刻为准，评价定义决定所用时区。含知识证据的新报告记录截止时刻与仅日期资料的处理方式。

精确截止时刻会考虑同日表格行的可用时刻。没有时区或存在矛盾的行级时间不能作为历史证据。正常换版保留可验证的历史引用，撤销或删除资料会阻断再次使用。检索重排后与模型返回后复查原始版本、所有者和引用。长期记忆的历史筛选还检查实际录入、更正、停用与删除状态。

## 2026-12-15 插件兼容与确认恢复

- `GET /api/workflows/impact/mcp/{sid}` 支持 `?tool=get_context`。显式工具引用在 `flows[].nodes[].compatibility` 下以工具名返回 `status` 和 `message`。`matched` 表示复核且绑定一致，`changed` 需重绑，`blocked` 先处理服务或授权，`unverified` 缺固定契约或发现依据。只检查本地记录。当前保存版和启用触发器固定的旧版分别判断。客户端需兼容无此字段的节点。
- `POST /api/tasks/{id}/continue` 在消耗确认前复核所选路径。契约变更未复核可返回 403 `PERMISSION_DENIED`，复核后仍与锁定版本不符返回 400 `TOOL_CONTRACT_CHANGED`。确认仍待处理且未过期时可在恢复原契约并复核后重提原请求。已接受的确认不可重复使用。
- `POST /api/plugins/declarations/preview` 与 `POST /api/plugins/declarations/apply` 返回 `impact.level` 及 `impact.changes[]`，每项含 `field`、`before`、`after`。级别见[插件维护](plugin-development.md)。应用仍须携带最新预览的 `expected`。`changed` 表示声明或停启变化，`impact` 解释导出行为。

## 2026-12-14 增量接口

| 方法与路径 | 用途 | 范围 |
|---|---|---|
| POST `/api/workflows/predictions/validate` | [预测与评价定义只读校验](workbench-27.md) | 专业模式、有效记忆身份，仅传 prediction 和可选 evaluation_definition，失败时可返回 error.field |
| GET `/api/workflows/predictions` | [选择有效预测](prediction-1214.md) | 当前身份的专业模式 |
| GET `/api/workflows/impact/mcp/{sid}?tool={name}` | [单工具的工作流引用与版本](workbench-26.md) | 使用专业模式和当前身份，只查询本地保存的明确绑定 |
| GET `/api/memory/tools/history` | [时间、任务、流程、节点、错误码与使用统计](tools-1214.md) | 当前身份与模式，游标分页 |
| POST `/api/plugins/declarations/preview`、`/api/plugins/declarations/apply` | [清单预检和确认](plugin-development.md) | 工作区声明式导出插件 |
| POST `/api/mcp/presets/openapi-mock` | [规范预检、按指纹保存测试服务](openapi-1214.md) | 固定示例或显式许可本机 GET，首次保存默认无工具授权 |

预测复核在原恢复入口增加 `revise` 和 `reject`，保留 `send` 与 `skip`。所有写入沿用既有会话和防跨站请求检查。历史权限不授予新执行。
