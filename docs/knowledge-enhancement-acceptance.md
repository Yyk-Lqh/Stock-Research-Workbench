# 知识库专项交付与验收记录

本记录随实现更新。基准为 2026-12-22 取得的主线 `ff71b8e`，执行目录为 `.tmp/kb-20261222` 对应的独立工作树。报告中的本地证据路径均相对此目录。临时数据库和浏览器状态仅用于测试，不随代码分发。

可直接查看[28 条验收结论](#最终验收逐项核对)、[31 类自动化测试](#自动化测试对应表)、[30 项使用指引](#使用指引覆盖复核)和[浏览器操作](#浏览器操作与验收依据)。详细数据与未验证范围见[交付报告](knowledge-enhancement-delivery.md)。

## 阶段记录

| 日期（UTC） | 阶段 | 实际结果 |
|---|---|---|
| 12-22 | 基线与官方调研 | 核对远端 main、现有未提交改动、在用工作树及本地服务。经 gstack 访问 Dify 和 RAGFlow 文档、发布页并对照产品行为，见[调研及问题清单](knowledge-enhancement-audit.md)。 |
| 12-22 | 浏览器审计 | 四项既有知识库场景通过。手工导入与搜索、异常处理、队列、模型连接、重建及窄屏截图存于 `.tmp/qa/before-*.png`，批量记录在 `.tmp/workflow-browser/run-261kufb2`。 |
| 12-22 | 冻结基线 | 本机 Ollama 的 embeddinggemma:latest 用于合成文档向量化。两库 22 份合成文档共 42 问，K=3，有答案 26 问和无答案 16 问。优化前误召 13/16，MRR 0.9423。文件为 `.tmp/quality-before-ollama.json`，其它对照集见审计。 |
| 12-22 | 发布和生命周期首轮 | 先复现缺失能力，再加入增量表、分段修订、取消和批量启停。临时工作区 lifecycle、publication、queue、vector_publish、point_in_time、private_knowledge、sources 合计 94 项通过，0 失败，0 跳过。过程日志为 `.tmp/qa/lifecycle-1.log`。 |
| 12-22 | 重建与恢复 | 为中止、过期、在建互斥、损坏向量及启停补齐写出五项失败探针。修复后 70 项通过，日志 `.tmp/qa/lifecycle-2.log`。工作进程在耗时处理期间持续上报心跳。 |
| 12-22 | 真实 HTTP 与跨模式 | 首轮发现新建库还未提交前无法预览来源，注入的本地适配器被跳过。修复并改正一次错误的测试模块名后，临时加密双库及控制台接口、时点、队列、模式与跨域授权共 73 项通过，0 失败，0 跳过。日志 `.tmp/qa/lifecycle-4.log`。 |
| 12-22 | 召回与联动 | 本地 embeddinggemma 合成题集复测 42/42，误召 0/16。保留变体、留出题及 Top 1 等更严格独立对照，冷启动不用于推断性能提升。普通模式预览、实际授权、检索与浏览器运行器 38 项通过，日志 `.tmp/qa/preview-1.log`。 |
| 12-22 | 真实浏览器集成 | 复现并修复时间截断导致新网页证据被误拒、保存配置回包覆盖快速预览、历史加载影响连续查询。`.tmp/workflow-browser/run-5oi1wtz4` 六项通过，含普通问答、三种来源、角色协作、分析检查、专家准备、桌面导航。模型为测试适配器。另用 Ollama 手动检索三个合成库，继续核对多库归属和引用。 |
| 12-22 | 进程中断与专业节点 | 停进程后，六步导入、离线、取消、重试、并发回执与复用规则通过，见 `.tmp/workflow-browser/run-2rqf6cm8`。单库、多库、老式连接、帮助和窄屏帮助 5 项通过，见 `.tmp/workflow-browser/run-9_z7z6st`。 |
| 12-22 | 界面和证据复核 | 浏览器实测发现 Esc 被工作台全局拦截，且部分任务完成后详情仍显示处理中。已修复快捷键作用域，并按正在看的版本独立刷新。编辑、拆分、分段启停、合并、改标签、重解析、原件对比与刷新后重开在 `.tmp/workflow-browser/run-tbb_l2cn` 完成，最后普通样本加载失败，修正读当前模式时遗漏的参数后重新跑整链。 |
| 12-22 | 样本外发现 | 两份同名财报跨库检索，连续标题产生孤立证据，年份被当作数值。另外在有元数据条件时“月球背面玄武岩锆石结晶温度是多少”也误召两份年报。分别保留运行记录 `run-k_g0h6uf` 和 `run-3r4s08dn`。在原数据集外追加回归，结果另计。 |
| 12-22 | 指引 | 6 个相关章节包含本地合成年报复现实例、手动配置、处理、维护、检索和授权。路由与运行器测试共 25 项通过，桌面及窄屏指引目录浏览器测试通过。 |
| 12-22 | 浏览器复验 | 连续标题与中文无关提问均保留在自动场景，`run-gtl6yshh` 通过。`run-xvz37k68` 接入本机 Ollama 向量，9 处界面 × 6 种视口 × 2 个主题的 108 张截图及对应尺寸检查通过，普通报告使用测试模型。另见 `run-afhe79f7` 和 `run-xlnj9455` 的指引与工作台操作。 |
| 12-22 | 恢复与升级 | 先发现把新索引放入附表组会阻断旧版数据库结构识别。将两个索引归回核心组，锁争用、全文条目损坏、配置变化、归档并发与升级回归 114 项通过。离线安装包升级及以 `ff71b8e` 合成的加密备份、升级、还原和旧程序回退成功。日志 `resilience-2`、`wheel-2`、`upgrade-4`。 |
| 12-22 | 留出与性能检查 | 在规则冻结后新增 12 正例、10 负例独立集。自动混合命中要求通过 17→20/22，仍有 2 次误召，详见[质量说明](knowledge-retrieval-quality.md)。另以 32 份 CSV、3,072 行及同一 128 维单位向量量测执行开销，定位首页统计和重建回退，原始记录 `.tmp/qa/scale-{baseline,integrated}.json`。 |
| 12-22 | 性能回查 | 列表改为先确定当前页再读统计。向量分批读取、校验并紧凑保存，长任务在外发各批资料前复核授权，按首批、上限和时间持久化进度。3,072 行、768 维执行开销另计，未把恒定向量结果当作检索质量。`speed-integrity-2` 共 219 项通过。 |
| 12-22 | 并发复验 | 归档夹在库检查和读取之间的 10 种操作已用一致视图验证。锁阻塞致 Worker 写失败时，按原认领凭据限次补记，不越权改写重试后的任务。日志 `archive-race-green`、`worker-config-1`。 |
| 12-22 | 知识处理与回溯 | 中英文问答对及孤立问题、可用时点与来源位置加入预览、入库和自动测试。`run-lmewfi54` 用真实本机向量，普通报告保留 28.65 亿元，原件更正后当前检索显示 38.88 亿元，历史报告仍定位旧版。输入旧日期应查最初版本，不应返回今天重解析的版本，已分别核对两个 ID。 |
| 12-22 | 错误恢复与专家 | `run-xasz52tw` 覆盖 503、中断、取消、凭据切换、异常 JSON 部分失败、重载、重试和 35 条全文与向量校验。`run-7as0ai6x` 比较两个专家的来源并检验撤回。`run-dst25jxc` 首轮全站 135 个场景通过，随后新增用例另计。 |
| 12-22 | 首轮全量 | 早期全量暴露目录结构描述、工作区升级、引导文案和工具链问题，逐项复现、修正。集成中继续改动了数据库索引定义所在源文件，需要重新生成目录并在代码固定后全量验证。 |
| 12-22 | 第二轮全量 | `full-local-2` 共 2,223 项，2,220 项通过，2 项因 Windows 账号不能创建符号链接而跳过，1 项因同时修改入库实现导致目录指纹过期。已重建目录并复核。 |
| 12-22 | 端到端核对 | `run-z9_96gdk` 复核专家、主分析、分工、只读 MCP 和汇总。按角色检查实际接收的库、调用预算和未来资料排除，不以报告已生成代替取证。 |
| 12-22 | 版本与历史 | 先测出单库缺少来源库标识、版本未呈现原分段规则等问题。补齐库、版本和分段快照，`source-identity-green` 2 项针对性测试通过。两家公司两期年报的原件归属检查由 `run-6sk0b2c6` 复现，`run-othqsbly` 复跑通过。 |
| 12-22 | 时点与问答对 | 人工补标签写入独立修订时刻，旧记录按上传时刻保守判断，重新解析保留修订边界。补标联合回归 `integration-labels-3` 121 项通过。问答日期和孤立问题 `qa-disclosure-green` 77 项通过。真实向量版 `run-q1l8ylnt` 检查 120 个界面组合。 |
| 12-22 | 接收模型变动 | 验证已打开页面的接收配置过期、同 ID 模型在另一页面换地址及角色配置切换。先复现旧确认误用，再增加提交时配置版本核对。见 `recipient-stale-green`、`run-paicjxcy`、`run-lon2mf70`。 |
| 12-22 | 期间与来源差异 | `period-compare-green` 19 项通过。浏览器 `run-w51ikzxr` 验证跨库同一公司 2025 年两份报表取值分别为 1,634.58、1,640.51 万元，可逐项打开原行。2023 年的 713.26 万元不列为同一期间的差异。 |
| 12-22 | 查询可辨认性 | 连续按公司和年份检索“营业收入”时，原历史表只显示同一句问题。补上截止日、检索条件及可访问名称，增加三组区分断言。使用指引 7 项、Node 29 项和控制台构建预算通过。 |
| 12-22 | 独立启动验证 | 仅装 `--extra knowledge --no-dev`，用复制的示例配置、临时正式密钥及真实独立进程。先排队，启动 Worker 后 1 段全文、1 条 768 维向量。重启后旧页面拒绝访问，原提示未指出需要刷新整个页面。修正后重开仍返回同一 ID、引用和 87.61 亿元，披露前一天 0 条。见 `.tmp/qa/minimal-startup-4.log` 和 `.tmp/qa/cli-smoke-qv0k2i6o`。 |
| 12-22 | 同脚本复核 | 189 个 Python 文件与原提交按换行规范化后相同。相同输入摘要的六组共 126 题，各 378 次检索。98→124 题通过，误召 28/48→2/48，详见[逐组记录](knowledge-benchmark-results.json)。工作树两轮逐题结果除时延外一致。 |
| 12-22 | 第三轮全量 | `full-local-3` 共 2,238 项，2,236 项通过，0 失败。2 项因账号无法创建符号链接跳过。测试中补充了失效会话提示和对应验证，另在冻结代码后全量重跑。 |
| 12-22 | 浏览器异常 | `run-p1jbt1h1` 的定时触发轮询遇到本机连接中断，原用例 `run-fge7ep6u` 复跑通过。财报模板在任务终态后读到仍在打字的输出，失败截图显示完整来源。改为同时等正文显示完成，保留原断言并校验两份原件的版本、名称和摘要，`run-_pho7fum` 通过。 |
| 12-22 | 真实模型与布局 | `run-cq7tiwy1` 全部 12 个知识库场景通过。工作台接入本机 Ollama，11 个界面、6 个视口、2 个主题，132 张布局截图和逐项检查通过。文档格式标记、筛选和查询历史已有专门断言。 |
| 12-22 | Linux 检查 | 断网非特权容器。系统 Python 3.11.17、SQLite 3.40.1 下 2 项导入预演被安全设置拒绝，另 2 项因仅给父进程设置依赖路径而无法启动 stdio MCP。隔离安装后后两项通过。uv Python 3.11.15、SQLite 3.53.1 下 343 项全部通过，包括 Windows 跳过的两项。保留 `trusted_schema=OFF`，新增明确的兼容提示，`sqlite-compat-green` 14 项通过。 |
| 12-22 | 增补回归 | `run-p1jbt1h1` 全站 137 项中 134 项通过，另外一项预测导入在表单恢复期间写入草稿，随后被初始状态覆盖。`run-svr2j87u` 重现后修复测试就绪条件，新增草稿非空、未被无效输入改动的断言，`run-axbxgm75` 通过。 |
| 12-22 | 失效页面 | `full-local-4` 的 2,240 项中，2,236 通过、2 跳过、1 错误、1 失败。Windows 下重新发起写入可遇到连接重置，独立重复 24 次有 4 次复现。修正拒绝服务请求时的有界收尾，身份、来源和防跨站校验不变。`session-response-green` 共 42 项通过，含连续 40 次重试。`cli-release-3` 以实际 CLI 确认旧页面 10 次请求都被拒绝，重载后原引用和数值不变。 |
| 12-22 | 资源与复跑 | 同轮结构目录子进程以 `0xC000012D` 退出，复查目录校验和 `schema-release` 均通过。浏览器 `run-kdnvsh3s` 的转换流程遇到回环连接中断，`run-dcpdi3um` 原样通过。并行运行模型和多个浏览器后还出现内存分配、截图失败。后续重型任务依次运行。 |
| 12-22 | 本机生成模型 | 临时独立模型目录，`qwen2.5:1.5b` 初次加载超时，预热后聊天和 JSON Schema 通过，预测分析输出不合格。此前知识问答错误地要求通过预测测试。新增带引用的合成问题验证，保留原分析准入条件，分开显示两项结果。`answer-receipt-1` 的 25 项回环测试通过，真实联调另记。 |
| 12-22 | 复测撤权 | 独立验证发现合成答案中的 3170、负数和 1,317 被误判为 317，模型刚复测失败时原请求也可能发出。加强数值与回执检查，发送前同时复核证据和回答能力。第一次合并命令误用了不存在的测试模块，改用实际的 `test_knowledge_search` 和 `test_knowledge_mode_workflows`，`answer-receipt-green-3` 的 43 项通过。 |
| 12-22 | 退出时写入 | `run-kdnvsh3s/console-checkboxes` 操作完成后，销毁临时目录时仍有请求创建 `control.sqlite3`，报 WinError 145。`fixture-shutdown-red` 用本地延迟读取复现。测试控制台在退出前等待请求结束，并限制空闲预连接。普通请求与含预连接的两次复查都确认响应早于目录清理。 |
| 12-22 | 交付文件 | 14 份说明的 279 个本地链接和 44 个锚点通过首次检查。`check_repo_hygiene.py --include-untracked` 扫描 1,107 个候选文件通过。最终检查随完成报告重跑。 |
| 12-22 | 第三轮浏览器结果 | `run-kdnvsh3s` 全站 134 项通过、3 项失败。转换请求、工具恢复截图、临时目录清理分别核查。`run-iiyxb5f_` 三项原用例和问答引文、模型服务、宽窄屏使用指引共 7 项均通过。 |
| 12-22 | 首次真实生成闭环 | `rag-local-gen-5` 以真实 CLI、gstack、本机向量和单独声明 Schema 的本机 Qwen 实测。点击取消不发送。确认后正确回答 87.61 亿元、同比上升 11.07%，展开正确文件、版本和行。收入、同比单独两问均通过，另 4 题无证据不调用生成。模型预测分析未通过，仍禁止用于预测。 |
| 12-22 | 默认导入 | `rag-local-gen-plain-1` 中未声明 Schema 的 Qwen 返回格式错误，诊断拒绝问答。新增问答专用格式探测。仅服务拒绝参数时允许用合成片段在同一预算内验证普通 JSON，实际资料不重复发送。两个新增回归原先均失败，`answer-schema-green` 共 56 项通过。 |
| 12-22 | 引用收起再展开 | `run-ryx25bil` 复现收起后仍保留段落。改为关闭即清空，展开时使用原库重新取证，避免显示撤回内容或复用跨库上下文。使用另一请求下架后，`run-iiyxb5f_/kb-general-rag` 新增断言通过。 |
| 12-22 | 默认导入再验证 | `rag-local-gen-plain-2` 使用 gstack 点击发现、添加和测试模型，经真实 Qwen 生成并打开对应年报。发现同一诊断显示两遍，调整后在 `rag-local-gen-plain-4` 整页刷新，仍有一条诊断，普通工作流未新增能力。混合检索和金额、增幅，四种缺证据提问，打开同一文档 ID 和原文均通过。中间 `plain-3` 浏览器启动遇到资源不足，改为独立回收测试进程后重测。 |
| 12-22 | 同分与重新入库 | `paired_runs.py` 在 A1 检出与原提交对照轮不一致，保留该结果并用 `republication.py` 分别记录 B1、B2 和 A2。A1、A2 的 6 题和 8 题存在顺序或第三条命中变化，仍各 98/126。B1、B2 逐项复现 124/126。四轮共 1,512 次检索，向量错误和未来越界均为 0。单独运行随机版本 ID 截断与重排回归通过。真实模型测试结束后释放本轮临时服务。 |
| 12-22 | 扩大规模 | `larger-before.json`、`larger-after.json` 核对输入摘要相同。128 份 CSV、12,288 行、768 维合成向量，重建各 768 批。混合均值 3,010.82→2,031.33 ms，Python 分配峰值 385.28→129.25 MiB，重建单次 2,986.60→4,528.50 ms。保留完整结果，不作为线上性能保证。 |
| 12-22 | Linux 专项终检 | `linux-retest.log`，以 854 个文件的源码快照在断网只读容器复测。Linux x86_64、Python 3.11.15、SQLite 3.53.1，四组专项和两个符号链接用例 352/352 通过，无跳过。 |
| 12-22 | Windows 专项复跑 | `dedicated-release-2.log` 296 项、`private-release-2.log` 30 项、`a2a-release-2.log` 7 项、`workflow-kb-release-2.log` 17 项，共 350 项全部通过。`node-release.log` 的 24 份脚本共 29 项通过。均无失败、无跳过。 |
| 12-22 | 同主线回滚复跑 | `upgrade-release.log` 显示原库零写入，两个加密还原点，两个同名版本，原件、历史、文档、旧引用和索引均保留，原提交回滚验证成功。向量使用确定性适配器。 |
| 12-22 | 安装包及前端复测 | `wheel-release.log` 显示 0.6.0 离线安装与 `1b7fd5e` 的历史升级、两次打开和撤权后回看通过。`static-release-check.log` 的编译、Ruff、资源生成与预算、结构和运行图、Git 空白及仓库检查通过。30 个改动的脚本通过 `node --check`。 |
| 12-22 | 离线验收页 | `review-perf-1.log` 通过本地文件打开。压缩包 158 项均与验收目录匹配，gstack 逐题核对 126 题、2 道误召、132 张布局图、8 张改动前图片、16 张场景图、56 个性能读数、4 轮独立复测与 6 种视口。 |
| 12-22 | 追加控件核查 | 浏览器脚本缺少对档案保存与默认上限、状态过滤、快捷跳转和翻页的直接复核。新增 `kb-settings`，单独验证，原有 137 项保持。另准备在 CLI 的强制向量模式下用临时本机模型服务验证专业问答流程。 |
| 12-22 | 追加财报时点复现 | 用 gstack 打印两页合成中文年报，以早填的 2025-12-31 文档日期和可用日入库。首页第 4 段写明“披露日为 2026 年 4 月 20 日”。`pdf-metric-initial.log` 在 4 月 19 日五问合计提前返回 7 条。`date-red.log`、`date-legacy-red.log`、`date-chapter-red.log` 分别复现空格、短列名、缺时区、旧表格与重复页眉、章节换页风险。这是 KB-001 的补充测试，未改动冻结题组。 |
| 12-22 | 财报时点修复与复跑 | 共用显式时间解析，保留披露原句、位置及原始时区。章节与重复页眉继承约束，计划时间不当作实际披露日。检索和引用读取旧库时，对表头能辨认而分段未绑定的声明保守检查。`date-chapter-fix.log` 中解析、精确时点、PDF 和问答合计 82/82。`pdf-after-chapters.log` 显示预览与入库的 32 段、9 行表格一致，4 月 19 日 0 条，4 月 20 日五问第一条均为正确年度、位置和数值。引用和报告复核在披露前拒绝 10/10，当日放行 10/10。 |
| 12-22 | 第四轮全浏览器与日历边界 | `run-f4yzsjts` 135/137。个人自选页在资源重建期间加载失败，知识时点测试在北京时间零点后把当天 09:30 当成过去。两项在 `run-en1aic9u` 单独复核通过。继续追查发现默认日期在北京时间与 UTC 跨日时可能拒绝今天。`newyear-red.log` 有 14 个失败、2 个错误。控制台、A2A 和专业非预测查询统一本地交易日历，隐式截止另记实际边界。预测回放和用户指定精确时刻保持原规则。`calendar-contract.log` 28/28。 |
| 12-22 | 新增操作核验 | `kb-settings` 首次在改名后恢复草稿看到旧名称。重新核对库 ID 和当前名，`run-fk5v_fd6` 验证改名、默认条数由 2 改为 3 及实际命中、状态过滤、11 条跨页历史及无多余请求。测试组从 137 增至 138。 |
| 12-22 | 端到端 PDF 及引用编码 | 在临时 CLI 中强制使用本机向量，实传两页 PDF。直接读编码冒号的引用失败，`encoded-citation-fix.log` 验证单次解码，继续拒绝二次编码和跨库访问。`pdf-browser-2.log` 通过，复查截图发现单位需展开、原文还要手动找分段。 |
| 12-23 | 工作流实测 | `real-flow-1.log` 显示 Qwen 回答正确但未复制长编号，无命中也生成了一次。示例增加条件分支和入模来源模板。`flow-template-red.log` 留有失败，`flow-template-fix-2.log` 验证有无资料、分支前撤回及入模前撤回。`real-flow-2.log` 通过，2 段全文与 2 条 768 维向量，真混合检索与本机重排。命中时生成 1 次，回答两人和七天，来源回查一致。无命中时生成 0 次。刷新复核两条记录。 |
| 12-23 | 召回与原文定位 | 单位和章节直接显示。按已发布片段编号映射包含停用条目的分页，从召回和生成引用可直接定位。`pdf-browser-3.log` 与 `real-pdf-o23sywsi` 复核 32 段、9 行表格、日期前后 0/1、分段第 2 页第 24 段有焦点，表内第 2 页第 2 行，披露声明第 1 页第 4 段。补上整日与手写精确日末的显示区分。 |
| 12-23 | 浏览器专项 | `run-c5d_waaj` 13/13，真实模型用于其中的工作台向量。工作台 11 个界面状态 × 6 种尺寸 × 2 种主题，132 组均通过。累计可见控件 3,456 个实例，名称 3,456 个，去掉已禁用和不接收指针的 72 个，3,384 个通过点击位置检查。`run-sv6r3_1u` 复核手写日末与隐式整日的显示和过滤差异。 |
| 12-23 | 冻结检索题复查 | `post-timefix.json` 用隔离的 embeddinggemma 再执行 126 题各 3 次，除耗时外与 `final-verify.json` 逐题一致。通过 124/126，测得 0 向量错误、0 时间越界。保留 `warranty` 和 `opening` 两个近似主题误召。 |
| 12-23 | 专业问答实机回放 | `real-canvas-1.log` 的采集脚本沿用旧任务变量失败。修正脚本后 `real-canvas-2.log` 的 7 节点、6 连线流程经上传、校验、保存、两轮对话、整图回放与刷新通过。截图里回答埋在 JSON 中。新增对话来源卡并保留原始输出，`answer-card-red.log` 失败后 `answer-card-fix.log` 4/4，覆盖伪造与不完整来源。`real-canvas-3.log` 及 `real-canvas-m88nxn1z` 在 Qwen 真生成下点击原文、比对 JSON、确认无命中不生成，历史回放一致。 |
| 12-23 | 全量复跑 | 站内指引与双语 README 已按实测界面同步。控制台、体积及数据结构检查通过。新版控制台正以 `run-1y_myaaf` 复跑全部 138 个 gstack 场景。 |
| 12-23 | 另一组时点样本 | `.tmp/qa/disclosure_matrix.py` 使用 34 个独立加密临时库。`extra-filing-pre.json` 在可用日故意早填时出现 11 个提前命中、2 个过晚仍无结果。包含点分、紧凑、全角日期，复合字段、相邻分行及带空格的时区。13 个失误单独统计，不混入原 126 题。 |
| 12-23 | 副本验证 | 保持运行中浏览器进程的源文件固定，在隔离源码副本增加回归。`extra-red.log` 3 项测试中复现 30 个失败子例。首次修复识别到八位日期，但无标题列的八位金额也被排除。`extra-negative.log` 记录该问题。明确分开有标签日期和自由文本后，正反例通过。额外验证旧分段倒序读、独立文档、跨页和非相邻字段。`calendar-combined-3.log` 136/136，优化后 `extra-filing-final.json` 34/34。待合入本工作树并重跑。 |
| 12-23 | 调试窗口 | 第五轮 `knowledge-multi/debug.png` 显示调试窗口仍在执行时采集脚本读到了上一轮成功结果，随后无法保存。副本中增加新回执、调试完成、可见状态、股票代码和旧筛选已移除的判定。全量结束后更新并复查。 |
| 12-23 | 时间边界生成检查 | `.tmp/qa/check_publication_clock.py` 在副本组合月末、跨年、闰日与时区。`proof-calendar-isolated.json` 披露声明 300 项、结构化行 300 项、精确到微秒 1,080 项、精确时刻无时区 360 项，共 2,040 项，失败 0。独立于入库的 34 份合成资料和冻结检索题。 |
| 12-23 | 合入专项工作树 | 第五轮 `run-1y_myaaf` 为 137/138，仅先前记录的多库调试保存失败。完成后合入日期解析、旧分段检查、回归用例与调试等待修复，逐个比对 5 个文件。`filing-integrated.json` 34/34，`proof-calendar-release.json` 2,040/2,040，`pdf-calendar-release.log` 五项指标披露前共 0 条、披露后全部首位，直接回查和报告各方向 10/10。`calendar-release.log` 的 139 项通过，含问答评测脚本的三项防错检查。 |
| 12-23 | 文档复核 | 编译、Ruff、构建、预算、结构、图示、仓库清洁和差异检查正常。另查出专业模式早期验收文档的 8 个历史图片或目录链接在新工作树中缺失，核实均指向旧工作树受忽略的测试产物。改列原始相对路径并标示归属，保留旧结果，复查 352 个本地链接、48 个锚点无错误。 |
| 12-23 | 多库保存复核 | `run-l8y8ytef` 4/4，覆盖 `node-knowledge`、`knowledge-multi`、`knowledge-single`、`knowledge-time`。 |
| 12-23 | 真实问答的初次记录 | `transfer-real-1.log`、`real-transfer-u56qa4m_/answers.json`。12 份合成文档，22 道独立核验题，检索与冻结结果逐题相同。8 道未命中未生成，14 次生成的 14 个引用均能回到原文。12 道正例有相关事实，跨语言题用英文回复。另 2 道负例把软件支持期与入场方向答给了保修和开演问题。检索题集、排序和原标注不变。独立命令首轮 `replay-answers-1.json` 有 1 次超时和 1 次无效引用，正常返回 11 次，证据不足 9 次，命令以状态 2 结束。 |
| 12-23 | 回答内容检查 | 新增其他行业的门禁、登记和现金流用例，`answers-guard-red.log` 2 项测试出现 6 个失败。直接问答在发送前检查时间类型和同一主体的时长主题。返回后复查被实际引用的内容，逐段比对金额和比例。`answers-focus-1.log` 102/102。`answer-text-guard-red.log` 另复现 7 个标记或方向问题，处理全角、空格、不可见字符及中英文下降措辞后 `answers-safe-rerun.log` 7/7。 |
| 12-23 | 真实模型不稳定输出 | `transfer-real-2.log` 的试验性较长提示下，8 道无命中和 2 道误召均跳过生成。正例中有 1 次超时和 1 次引用无效，另有 2 次模型将输入材料外层结构放进回答正文。`answers-echo-red.log` 也重现连接诊断接受回显。恢复原简短提示，拒绝带有材料包装标记的回答。`answers-echo-new.log` 复测诊断及实际回答拒绝路径通过。评测用的临时模型配置改用 0 温度和 45 秒超时。 |
| 12-23 | 控制台及固定参数复测 | `run-fxqrdx3v` 3/3。增加浏览器无钟点的问答检查，确保请求提交了问题、接收者版本与授权，回包返回原片段和证据不足，随后改问、生成并查看原文。再次验证多库调试与时点。`transfer-real-3.log` 的 10 题负例均跳过生成，12 题正例都有可打开的引用。但 `released` 一题中出现字段回显，以截止上限补了资料时刻，并在正确金额后写“证据不足”。该回答不可用。 |
| 12-23 | 输入方案对照 | `.tmp/qa/answer_variants.py` 在 15 道独立合成题上直接调用本机 Qwen，对 3 种材料写法各执行一次，不经过检索。`answer-pilot-1.json` 共 45 次。原版命中目标事实 12/12，标明日期上限并要求直接回答为 11/12，在此基础上精简非必要字段为 12/12。每组均拒答 3/3，均有 2 道中文提问以英文作答。保留检索原件与服务端定位，问单段事实时减少送入文件名、位置和空警告，查出处和多段比较时保留定位。 |
| 12-23 | 日期与回答复核 | `answers-dates-red.log` 复现成组字段回显并确认缺少回答日期验证，补充拒答识别和按引用的披露时间、可用时间检查。`answers-subset-1.log` 8/8，含显式时刻和日末区分、同一公司的不同主题、换算和正负号、错误来源子集、单来源发送范围。 |
| 12-23 | 独立题问答复核 | `transfer-real-4.log` 与 `real-transfer-uinpjsfg/answers.json`。首次问答的 14 次生成变为 12 次。11 个回答的正文和来源均与目标资料相符。跨语言题返回中文，季报题仅返回 7.2 亿元。10 道负例均未调用生成模型。正例“锌”检索到资料但未给出答案，单列模型拒答。`replay-answers-2.json` 在另一新库用 `scripts/benchmark_knowledge_answers.py --ollama --port 11439` 复跑，题目、检索顺序、状态、正文和来源逐项一致。 |
| 12-23 | 补全提问 | `follow-question-1.log` 和 `real-followup-lw_xptqz` 使用真实浏览器与本机 Qwen，分别验证未调用生成、已调用但模型拒答、补充问题后可用三种情况。问“黄铜由哪两种金属组成？”得到“黄铜由铜和锌组成。”，点开确认回到 `alloy.txt` 的原文和同版本。此题未替换原题。 |
| 12-23 | 本机模型整页复查 | `rag-local-release.log` 暴露临时脚本仍依赖单独的默认向量服务，入库失败，清理中断。按实例正常关闭遗留的临时控制台，改用同一独立端口，清理改为逐个处理。`rag-local-release-2.log` 因现有隔离目录里同时发现向量与生成模型而与早期单模型假设冲突。改为核对两个模型名称并验证只选生成模型。`rag-local-release-3.log` 与 `real-rag-6tr0ozjr` 中实际入库、查询向量、发现并测试、重载、授权、87.61 亿元和 11.07% 两个事实、拒答与原件回查均通过，两个进程正常退出。 |
| 12-23 | 六组和旧脚本终版复测 | `after-release-headers.json`、`after-release-retest.json` 各 378 次，除时间外与 `final-verify.json` 的 126 题逐项一致。`benchmark-recall-final.json`、`benchmark-recall-release.json`、`benchmark-recall-retest.json` 均自动 17/17、关键词 12/17。外围比较器首次错误要求计时相等。改为从每轮 17 项重算均值与 P95，并比对文档、分段、各项排名、融合分数、逐问判定和无效引用，三轮一致。单列原始相似度，参照轮与后两轮最大绝对差 0.001266，后两轮彼此一致。没有改动项目测试和原脚本。 |
| 12-23 | 构建与文档 | `static-mid-2.log` 编译、Ruff、控制台生成及预算、结构、图、138 个浏览器场景枚举、差异空白与 1,110 个候选文件通过，15 篇文档的 359 个本地链接、49 个锚点、8 份 JSON 通过。将旧记录中 8 个仅位于原机器忽略目录的临时链接改为保留原路径的文字，避免引导读者点击失效地址。 |
| 12-23 | 浏览器与本机向量再测 | `layout-release-3.log`、`run-e7q_3ka6` 共 13/13，132 组布局、3,456 个可见具名控件实例和 3,384 次中心位置检查无错误。 |
| 12-23 | 同一段中的指标及年份 | `number-swap-proof.log` 三个存在于同段的数字均可冒充当年营收，`number-swap-red.log` 在断言和回环 API 复现 11 个失败，修复后 `number-swap-green.log` 2/2，`number-swap-all-1.log` 67/67。复用股票检索的财务指标名和别名，核对数值附近明确标注的年份与指标。四组格式、三年、五个财务指标与所有数值交叉，`numeric-final.log` 的 60 个正确和 840 个错配均符合预期。 |
| 12-23 | 短答与整组再测 | `number-swap-real-1.json` 首次 9 个本机实测中，2 个回答只有金额。`number-short-red.log` 再复现 2 个错误放行。引入单值回答的问题标注后 `number-short-green.log` 10/10。`number-swap-real-2.json` 与首轮相同，6 答均含目标金额，3 次零命中，一答多列了上年值。`replay-answers-3.json` 的独立 22 题与 `replay-answers-2.json` 相同，与控制台的命中、回答、引文也逐题一致。 |
| 12-23 | 指标识别复查与第二次布局验收 | `after-release-pairing.json` 的六组 378 次检索与 `final-verify.json` 比对，计时外逐题一致，向量报错、未来越界均 0。原脚本自动 17/17、关键词 12/17，与前两轮的 10 个向量相似度一致。`run-fcimj01c` 的真实向量与 gstack 知识库场景再次通过 13/13，132 组布局 0 异常。`static-late-3.log` 编译、构建预算、代码和链接检查通过。 |
| 12-23 | 离线阅读与追加审计 | 预览包 173 个文件完整，168 张 PNG。`review-preflight-file.log` 用 gstack 复核本地文件，六种视口、同题命中和引文、9 道跨年题与全部截图可读。发现题目标签桌面端换行，已补标签高度断言，交付包重建后复测。追加问题 KB-019 至 024 及专业工作流四条路径。 |
| 12-23 | 站内路径与测试保留 | `guides-final.log` 核对 9 个工作台入口和 6 个站内章节，15 个具名回归链接均能找到对应方法。`kept-tests.log` 对比原提交和改动文件，原有 94 个 Python 测试方法及跳过装饰器均保留，相关文件现有 282 个测试方法。新增 PDF、XLSX 的条件测试使用可选依赖。 |
| 12-23 | 离线样本与补丁预演 | `manual-lexical.log` 使用交付报告中的 `年度报告.md` 在新临时库先查 3 月 17、18 日，入队后和换版后分别复查 19、20 日，旧引用仍回到 28.65 亿元。`patch-check.log` 在临时基线文件上应用含新增文件的补丁，126 个文件换行统一后逐个一致，反向检查通过。 |
| 12-23 | 全部浏览器场景 | 第六轮 `python scripts/run_workflow_browser.py` 返回 0，`browser-full-6.log`、`run-ut6n_267` 中 138 个场景的清单、日志和逐项结果全部相符，138 通过、0 失败、0 跳过。包括多库节点、专业回放、预测导入、使用指引、真实本机工具进程与受控角色、财报模板、桌面操作。与另测的 13 个真实向量场景有重叠。 |
| 12-23 | 离线包与示例实测 | `manual-local-1.log`、`manual-example-auto.json` 在新临时工作区使用 Qwen、embeddinggemma 复查同一 Markdown 文件。首版一次回答 28.65 亿元与 12.2%，修订版 38.88 亿元。版本及日期与关键词试验相同，旧引用可查。`kit-final.log` 检查新增示例后的 174 个文件，`review-final-file.log`、`review-final-http.log` 通过直接打开和回环 HTTP 两种验收页测试。 |
| 12-23 | KB-025 报告提示不符 | 在复查 `run-ut6n_267/finance-context-mcp/knowledge-role-review.png` 时发现降级提示把“证据不足”写成角色失败和主模型补写。后端四条记录均为完成状态。`role-warning-red.log`、`run-53i08gfi` 新增浏览器断言复现，`role-limitations-red.log` 记录缺少按原因区分的实现。 |
| 12-23 | KB-025 复验 | `role-limitations-green.log` 的 5 项通过，`role-warning-green.log` 和 `run-h7zpbhod` 的专家联动、双报告与报告中心 3 项通过。证据不足保留意见，不误报角色未完成。另测预测角色超时、限制、权限和冲突，切换正常报告无残留提示。 |
| 12-23 | KB-026 分工与引用 | 逐角色检查引用时发现只显示编号。`role-source-red.log` 复现缺失映射，`role-source-green.log` 的 6 项通过。`run-xizls4nz` 实际打开两库原文后失败，因测试将下架误当停用。按 `service._citation`、停用和下架接口以及原文档约定拆成独立步骤。服务端保留原有撤回规则。 |
| 12-23 | 访问状态与文档复核 | `role-source-2.log`、`run-dao2dp5l` 3/3 通过。风险库、默认库分别打开应收风险、年度现金流，收起清空已读内容。停用显示历史提示，库归档拒绝，恢复重开成功，资料下架拒绝。共 6 次请求均检查范围、库 ID 与 HTTP 状态。指引和窄屏指引均通过。 |
| 12-23 | 工作台与指引最后复验 | `layout-release-5.log`、`run-vgtelrf8` 的 13 个知识库场景全部通过。向量服务为本机 `embeddinggemma:latest`，实测 768 维。11 个界面 × 6 种视口 × 2 种主题，132 行，3,456 个控件均有可访问名称，3,384 个可用中心点可达，72 个禁用，记录的问题为 0。 |
| 12-23 | 普通分析本机配置复查 | `ordinary-model-config.json` 对同一合成预测调用原适配器 12 次，全部未通过 `validate_result`，未更改任何授权或模型准入。`main-comparison-1.json`、`main-comparison-2.json` 是独立进程中直接送入合成输入的两组实验。6 组输入分别试 4 种和 3 种写法。限制结构仍可能方向冲突，限制方向仍会错误使用特意提供的无关证据，故未采纳。 |
| 12-23 | KB-027 多库名次 | 在 `run-vgtelrf8/kb-workbench/recall-1366x768-light.png` 的两库结果中，两个“重排第 1”与最终顺序混在一起。`rank-label-red.log`、`run-p7y0aaiy` 复现。按字段区分库内名次、重排前的融合分和合并顺序，算法不动。`rank-label-green.log`、`run-ghba03ll` 的工作台、通用召回和两个指引场景均通过，检查每行对应的 5 个数值。 |
| 12-23 | KB-027 多分辨率复查 | `layout-release-6.log` 与 `run-gtm28m0f` 13/13，132 个界面的中心点检查通过。文档链接扫描发现模型小节更名后审计页仍指向旧锚点，已修复。 |
| 12-23 | KB-028 单列检索 | 仅改变窗口大小并滚动控件不能验证提交后的首屏。`narrow-recall-red.log`、`run-1f14qgba` 在 390×844 确认表单下方有结果但用户看不到。`narrow-recall-1.log` 的 5 项中 4 项通过，`run-t2kzi6mh` 的结果标题被顶栏遮挡。按导航栏高度留出焦点位置。`narrow-recall-2.log` 与 `run-z10or2gy` 的工作台通过，逐项核对移动端、平板和双列切换，完成检索后不替用户滚动，另测临时 503、重试与慢响应保持焦点。 |
| 12-23 | 真实向量与单列布局复跑 | `layout-release-7.log`、`run-l215zxnw` 的 13 个场景全部通过。132 组布局未记录问题，3,552 个可见控件实例均有名称，3,456 个可交互实例的中心位置可达。另有 96 个禁用或不接收点击。新加入的两个往返入口只在单列显示。图见 `single-column-mobile.png`、`single-column-empty.png`、`single-column-error.png`。 |
| 12-23 | 交付回归前复核 | `static-release-7.log` 的编译、Ruff、控制台生成及体积、数据库结构清单、运行图、差异和 1,110 个候选文件检查通过。扫描 15 份 Markdown 的链接和 8 个 JSON 未见问题。建立 853 个运行、示例和测试文件的内容清单，供复跑完成后复核。 |
| 12-23 | 独立复算评测数据 | `recompute_published.py` 先按所有重跑与参照轮完全相同来查，发现旧版 A1 顺序不同。对照逐题结果后改为核对公开记录的差异清单、命中和入选集合。旧版 A1 的 6 题顺序变化，A2 的 8 题中 7 题只变顺序，`collision` 的第三条在 `rail_power` 与 `rail_people` 之间变化。工作树两轮 0 变化。另从标注、排名和计时重新计算质量指标、均值及 P95，核对 22 题问答。见 `recompute-published.log` 和 `published-audit.json`。 |
| 12-23 | 新增内容检查 | `check_added_material.py` 对原文件的新增行和新增文件全文另查个人目录、非样例邮箱、私钥格式、含凭据的地址、令牌等可识别特征。覆盖 127 个文件，未见匹配。仅作为仓库检查的补充，不能据此排除未识别的敏感内容。 |
| 12-23 | 第七轮全站浏览器 | `browser-full-7.log`、`run-amu_e1y1` 的 138 个场景全通过，退出码 0。逐项比对命令清单、控制台日志和场景结果。`finance-context-mcp` 的 11 条检查包含角色原文、停用历史提示、归档与下架。另核 `run-l215zxnw` 的 13 个专项、132 组布局及单列截图。与开跑前相比，853 个源码、测试、示例及配置文件的哈希没有变化。 |
| 12-23 | Windows 专项最后复跑 | `dedicated-release-3.log`、`private-release-3.log`、`a2a-release-3.log`、`workflow-kb-release-3.log` 分别 328、30、7、17 项，按模块、类与方法核对共 382 个不同用例，失败与跳过均为 0。 |
| 12-23 | Linux 专项最后复跑 | `linux-timefix.zip` 的 857 个输入与当前文件逐个比对一致。断网、非管理员、只读容器中 Python 3.11.15、SQLite 3.53.1。`linux-timefix.log` 的 384 项全部通过。Windows 四组专项 382 个方法均在其中。另两项检验诊断不跟随工作区外的数据库，以及预测档案和锁的符号链接不会导致越界写入。 |
| 12-23 | 旧版工作区演练 | `upgrade-timefix.log` 核对 `ff71b8e`、预演零写入、两个加密还原点、两个版本、历史、原件、引文、索引和回退后的完整性。向量由确定性测试服务提供。 |
| 12-23 | 安装包及前端单测 | `wheel-timefix.log` 中 0.6.0 离线安装通过，`1b7fd5e` 历史环境升级后两次打开均通过，原回执和旧文件摘要保留，撤权后用新进程再次回看。`node-final.log` 的 24 个 JavaScript 测试文件共 32 项通过，无跳过、取消或待办。全量前离线核对 `uv sync --locked --all-extras --offline --python 3.11 --check`，检查 68 个包，无变更。 |
| 12-23 | 语义分段试验设计 | 在额外调用向量服务前冻结 `topic-breaks.txt`、`topic_boundaries.py` 和 `topic-plan.json`（方案 SHA-256 前 12 位为 `44d0033c802b`）。16 份九句合成文本，40 个主题及对应问题，128 个候选边界，人工标出 24 处主题变化。对照原段落、去换行和相邻单句或左右各至多两句的余弦分段。主条件为单句余弦低于 0.65。另看 0.50、0.80 和每文取最低两处。只用向量排序测证据完整性，不替代混合检索或问答。 |
| 12-23 | Windows 全量最后复跑 | `full-local-5.log` 在 2,317.717 秒内执行 2,280 项，2,278 通过、0 失败、2 跳过，进程正常退出。前一轮失败的 `test_expired_session_requires_page_reload_before_reopening_knowledge` 与 `test_catalogue_matches_current_sources` 均通过。单独确认两段换行说明后，逐名核对 2,280 个方法，Windows 4 组专项全包含。两项跳过与 Linux 增跑的方法完全相同。 |
| 12-23 | 运行记录与自动化条目核对 | `check_delivered_runs.py` 复核 853 个文件的哈希、两组浏览器清单、Windows、Linux、Node、历史升级、两次问答重放和跨年金额复跑。结果见 `release-checks.json`。`trace_topics.py` 按 31 类主题检查下表 54 个 Python 源码入口，共 52 个不同的用例，全部可在对应专项、全量和 Linux 日志找到。另查 `kb-settings` 的设置修改。旧日志因缺 4 个后加用例被检出，最后一轮缺失 0。 |
| 12-23 | 分段试验结果 | `topic-result-1.json` 与 `topic-result-2.json` 的十组切点和 40 道题前三条排名完全一致。主条件误切 104 处。看到过切后追加 `topic-sensitivity-{1,2}.json`。保留主题换行时首条可取全 35/40，至少两句且用其余 15 份文档选择单句阈值后为 24/40。未把该试验开放为产品选项。见[分段对照](knowledge-enhancement-delivery.md#54-保留原段落与语义分段试验)。 |
| 12-23 | 离线交互验收 | `review-7-file.log` 在中文与空格路径下实际解压，`review-7-http.log` 通过本机端口下载并逐字节核对 5 份文件。两次均以 gstack `/browse` 在六种视口检查，包含 28 项结论、520 个分段组合、126 道检索题、22 道问答、跨年金额、六步时间示例和全部图像。`kit-7.log` 验证 178 项文件清单，未收录真实资料、数据库、模型或运行日志。 |
| 12-23 | 截图和原目录 | `review-pixels.json` 核对 172 张截图的校验值，Windows 本地识别 70,881 个非空白字符，未见疑似凭据或用户路径。单独检查一张文字少的空白目录图。此项可能漏识别。`git ls-remote` 回读主线仍为 `ff71b8e`。原目录分支、提交及状态计数与启动时一致。两边暂存均为 0。 |

## 决策与后续核查

- 按[计划](knowledge-enhancement-plan.md)实施。文档版本与原件分别保留。取消与失败不得覆盖当前可检索版本。对结构化表格的数值、列名和行日期修改通过原文件更新，避免文本编辑造成数据错配。
- 暂停后重新启用需检查当前向量覆盖。核对暂停、修订和删除对检索、附件、引用与报告的不同影响。模型连接按工作区授权，检查中途撤销、模型变更、孤立构建、损坏文件和异常输出。
- 分开记录真实 Ollama Embedding、问答生成模型、回环适配器和模拟输出。未接入付费接口、用户原始资料或真实邮件。最终状态由[交付报告](knowledge-enhancement-delivery.md)与下方复核记录共同说明。

## 最终验收逐项核对

编号对应专项需求第十六节。以下结论针对本工作树和本轮样本。“有条件通过”列出实际验证的部分和未覆盖部分。“存在残差”表示在既定测试里仍有失败样本。详见[交付报告](knowledge-enhancement-delivery.md)的命令、原始证据位置和限制清单。

| 序号 | 检查项目 | 结果 | 可复核依据与边界 |
|---|---|---|---|
| 1 | 官方资料 | 已核对 | [官方依据](knowledge-enhancement-audit.md#官方依据与适用范围)记录实际访问日期、Dify 1.21.0、RAGFlow v1.1.0 与云端、开发版文档的区别。 |
| 2 | 功能对照 | 已核对 | 同表 15 组功能分别列出产品做法、本项目基线、差距和优先级。 |
| 3 | 问题清单 | 已核对 | [原有 18 项](knowledge-enhancement-audit.md#问题清单)与[集成时另记的 10 项](knowledge-enhancement-audit.md#集成验证追加问题)分开。后者与原问题有重合。 |
| 4 | 实施与回滚方案 | 已核对 | [计划](knowledge-enhancement-plan.md)分步骤列出控制台、处理进程、存储和多模式接入。交付报告第 7 节给出回滚路径。 |
| 5 | P0 与 P1 | 本轮已实现并复测 | KB-001 至 016、019 至 028 对应的防护和操作已落地。实际质量、模型和运行环境的限制单列在 13 至 23。 |
| 6 | P2 增强 | 本轮已实现并复测 | 增加独立验证题、库内规则重排、候选诊断、组合过滤、财报与公告分段及批量管理。未引入远端重排。 |
| 7 | 复用与兼容 | 已核对 | 沿用原件、文档 ID、工作区、SQLite、处理进程、搜索和节点接口。无已跟踪文件删除。旧版本升级和原版备份回退分别演练。 |
| 8 | 适配与布局 | 通过 | 工作台 132 组尺寸与主题组合。另在 390 和 1024 宽度提交查询，查看结果首屏和焦点，无须测试脚本向下找结果。 |
| 9 | 按钮和业务动作 | 本轮覆盖通过 | 见下方[浏览器操作与验收依据](#浏览器操作与验收依据)。核对按钮触发、请求、数据变化与重开后的行为。可见性检查未作为点击证明。没有生产外部账号的操作按受控来源验证。 |
| 10 | 配置生效 | 通过 | `kb-settings` 复查库名、默认 2 条和显式 3 条。`kb-workbench`、`knowledge-multi` 对照请求、回执、重排、库内名次和实际结果。 |
| 11 | 入库流程 | 有条件通过 | [解析说明](knowledge-parsing.md)记录格式边界。实际上传 PDF，核对预览、发布、数字及位置。扫描件无可用文本时明确报错，未集成 OCR。 |
| 12 | 失败保留原版 | 通过 | `kb-recovery`、[队列与索引回归](../tests/test_knowledge_resilience.py)覆盖进程中断、损坏原件、向量服务故障及版本竞争。 |
| 13 | 真实质量对比 | 已核对 | [评测记录](knowledge-retrieval-quality.md)对照同一批 126 题、排名、时延及规模。合成题不能替代真实用户资料的分布。 |
| 14 | 弱相关与无答案 | 存在残差 | 48 道负例中 2 道仍误召，保留原题。22 题本机问答子集中，10 道负例没有生成，12 道正例中有 1 次模型拒答。 |
| 15 | 引用真实性 | 通过，切题性另计 | 本轮返回的 103 条引用均定位原件，85 条符合题目标注。另有金额、单位、年份、正文编号和错误引用的拒绝测试。 |
| 16 | 历史版本 | 通过 | 合成年报由 28.65 亿元更新到 38.88 亿元，原引文仍定位首版。停用可查历史，归档暂停，恢复后可查，下架撤回。 |
| 17 | 时间一致性 | 已测边界通过 | 年报、表格、父段、同日时刻、时区、预测复盘、角色、关系、A2A 和工作流覆盖见交付报告第 6 节。样本未见越界。未标明的披露事实仍依赖上传者核实。 |
| 18 | 普通分析 | 有条件通过 | 控制台真实建库、预览、授权、提交、引用和历史。模型回复由受控服务提供。本机 Qwen 缺少合格的预测结构，未准入。 |
| 19 | 专业模式 | 有条件通过 | 真实本机模型跑通导入、连接、重排、生成、无命中和历史。专家、Agent、预测等其他路径用受控模型核对上下文、分支和回放。 |
| 20 | 专家、角色、工具 | 有条件通过 | `finance-context-mcp` 验证双库、只读 MCP 和角色的实际资料、引用请求及撤回。`kb-expert-comparison` 验证专家报告对照。模型和工具数据为合成环境。 |
| 21 | 外发与身份 | 已测边界通过 | [授权回归](../tests/test_knowledge_mode_guards.py)与 [A2A](../tests/test_a2a_knowledge.py)核对库与身份、接收方、逐轮授权、撤回、到期和拒绝路径。未用生产外发验证。 |
| 22 | 自动化 | 已复跑 | 交付报告第 6.1 节分别列出 Windows 全量与专项、Node、Linux、升级和安装包。两项符号链接用例在 Windows 跳过，在 Linux 单独核对。 |
| 23 | 真实浏览器 | 已复跑 | 通过 gstack `/browse` 操作临时实例。全套和带真实本机向量的知识库场景分开计数，截图及结果目录见第 6.6 节。 |
| 24 | 构建 | 通过 | 控制台重新生成并检查内容和体积，结构清单和运行图同步校验。 |
| 25 | 站内指引 | 通过 | 下方[30 项主题检查](#使用指引覆盖复核)与窄屏目录、节点帮助定位及返回行为互相核对。 |
| 26 | 项目文档 | 已同步 | README 双语版、API、知识库、解析、评测、流程、示例与变更记录见交付报告第 10 节。另查链接、页内锚点与示例 JSON。 |
| 27 | 敏感信息 | 检查未发现泄漏 | 仅使用合成材料，仓库扫描含未跟踪文件，交付包按明确文件清单选取。不要复制整个临时目录，运行数据、服务日志和测试凭据不在交付包中。 |
| 28 | 原工作区 | 已核对 | 基于 `ff71b8e` 的独立工作树。本次代码未切入原服务或真实知识库，未暂存、提交、推送或合并。原目录核对范围见交付报告第 10 节。 |

## 自动化测试对应表

下表按专项需求第 13.1 节排列。点击检查内容可直接定位到用例。每项选取一至两个代表性检查，同一测试可覆盖多个主题。Python 用例对照 Windows 全量、对应专项及 Linux 专项的实际运行记录。第 1 项的设置修改另用 `kb-settings` 检验浏览器提交和重新读取。真实模型范围见[交付报告第 6 节](knowledge-enhancement-delivery.md#63-模型独立进程和测试边界)。

| 序号 | 测试主题 | 检查内容与源码 |
|---|---|---|
| 1 | 知识库创建、修改、查询和删除 | [创建、归档和恢复后读原件，清空前禁止删库](../tests/test_knowledge_lifecycle.py#L34)。[修改设置后比较提交、响应和重读值](../tests/browser_knowledge_settings.js#L118)。 |
| 2 | 多知识库隔离 | [先检查联合查询中每个库的权限](../tests/test_knowledge_lifecycle.py#L440)。[未通过时不发起任何库的查询](../tests/test_knowledge_mode_integration.py#L66)。 |
| 3 | 文件上传 | [核对上传回执、处理、检索、引用和删除](../tests/test_private_knowledge.py#L578)。 |
| 4 | 批量文件导入 | [三个文件限两项，核对跳过原因](../tests/test_knowledge_import.py#L166)。[目录和清单生成的标签落库](../tests/test_knowledge_import.py#L53)。 |
| 5 | 重复文档 | [再次导入相同资料不入队](../tests/test_knowledge_import.py#L97)。[跨库内容去重且保留同名异文](../tests/test_knowledge_mode_integration.py#L44)。 |
| 6 | 文档版本更新 | [修改原件后更新同一文档](../tests/test_knowledge_import.py#L157)。[新修订不能改写旧引用或提前生效](../tests/test_knowledge_lifecycle.py#L146)。 |
| 7 | 文档禁用 | [各截止时间均不可回退到已禁用版本](../tests/test_knowledge_lifecycle.py#L71)。[停用最后一段也不可露出旧版](../tests/test_knowledge_resilience.py#L242)。 |
| 8 | 原文定位 | [核对引用对应的标题及原始行号](../tests/test_knowledge_search.py#L113)。 |
| 9 | 分段策略 | [财报分段保留主体、单位和行](../tests/test_knowledge_parsing.py#L70)。[核对父段定位和公司边界](../tests/test_knowledge_parsing.py#L451)。 |
| 10 | 分段修改 | [拆分、合并、禁用与重启用不泄露隐藏内容](../tests/test_knowledge_lifecycle.py#L166)。[拒绝跨节拼接或改写结构化行](../tests/test_knowledge_lifecycle.py#L188)。 |
| 11 | 向量化 | [核对入库和查询使用的模型、向量覆盖和维度](../tests/test_knowledge_vector_publish.py#L22)。 |
| 12 | 索引重建 | [分批重建可取消，未发布内容不可见](../tests/test_knowledge_lifecycle.py#L228)。[重建修正全文索引而不改原证据](../tests/test_knowledge_resilience.py#L179)。 |
| 13 | 索引发布失败 | [第二批向量错误，原活动索引仍通过校验](../tests/test_knowledge_lifecycle.py#L318)。[半批内容不可查](../tests/test_knowledge_vector_publish.py#L157)。 |
| 14 | 模型切换 | [本机与兼容服务之间切换，失败保持原状态](../tests/test_private_knowledge.py#L351)。[切换后不再调用旧服务](../tests/test_knowledge_resilience.py#L194)。 |
| 15 | Worker 中断恢复 | [旧认领不得覆盖已恢复的处理](../tests/test_knowledge_cutover.py#L128)。[从解析检查点重试](../tests/test_private_knowledge.py#L263)。 |
| 16 | 并发更新 | [并发处理同一上传只发布一次](../tests/test_knowledge_resilience.py#L53)。[新发布阻挡旧草稿覆盖](../tests/test_knowledge_lifecycle.py#L199)。 |
| 17 | 关键词检索 | [显式关键词和降级状态均只显示关键词名次](../tests/test_knowledge_vector_publish.py#L49)。 |
| 18 | 向量检索 | [纯向量禁止回退到关键词或图关系](../tests/test_knowledge_quality.py#L191)。 |
| 19 | 混合检索 | [核对混合检索和向量独立命中](../tests/test_knowledge_vector_publish.py#L22)。[按条件缩小进入混排的范围](../tests/test_knowledge_quality.py#L110)。 |
| 20 | 重排序 | [核对候选上限、融合前后名次、重排理由和分数](../tests/test_knowledge_quality.py#L242)。 |
| 21 | 元数据过滤 | [公司、来源、行业、期间和日期组合过滤后只保留合格行](../tests/test_knowledge_quality.py#L110)。 |
| 22 | 时间截止 | [北京时间跨日不多放一微秒](../tests/test_knowledge_lifecycle.py#L461)。[预测快照继续约束后续检索](../tests/test_knowledge_mode_workflows.py#L43)。 |
| 23 | 无关问题 | [通用检索排除关联弱的同类材料](../tests/test_knowledge_vector_publish.py#L61)。[同公司缺少目标指标时无结果](../tests/test_knowledge_quality.py#L173)。 |
| 24 | 无法回答的问题 | [相同主体缺少目标属性或时间时不生成](../tests/test_knowledge_answer_models.py#L100)。[拒绝把其他期间的真实金额当答案](../tests/test_knowledge_answer_models.py#L146)。 |
| 25 | 引用正确性 | [定位仅接受对应库和分段编号](../tests/test_knowledge_lifecycle.py#L399)。[伪造引文或发送后撤回时阻止输出](../tests/test_knowledge_mode_workflows.py#L429)。 |
| 26 | 普通模式集成 | [普通任务完成后重开旧报告](../tests/test_knowledge_mode_workflows.py#L102)。[重试不再发送已撤回段落](../tests/test_knowledge_mode_workflows.py#L274)。 |
| 27 | 专业模式集成 | [多库筛选、分支、Agent 输出、修订和回放](../tests/test_knowledge_mode_workflows.py#L351)。[财务与风险分析保存报告](../tests/test_knowledge_mode_workflows.py#L198)。 |
| 28 | 专家模式集成 | [不同专家仅使用当轮获准的库](../tests/test_knowledge_mode_integration.py#L260)。[专家工具决策与资料分开](../tests/test_knowledge_mode_workflows.py#L562)。 |
| 29 | 角色协作集成 | [逐角色核对资料、工具及交集](../tests/test_knowledge_mode_integration.py#L151)。[拒绝猜测其他角色的引用](../tests/test_knowledge_mode_integration.py#L202)。 |
| 30 | 工具联动 | [本机标准输入输出 MCP 记录与原文分离](../tests/test_knowledge_mode_integration.py#L223)。[工具撤回后重试不得再次发送](../tests/test_knowledge_mode_workflows.py#L517)。 |
| 31 | 隐私授权及拒绝路径 | [检索和模型外发分开授权并绑定身份](../tests/test_knowledge_mode_workflows.py#L324)。[新一轮不继承旧授权](../tests/test_knowledge_mode_integration.py#L234)。 |

## 使用指引覆盖复核

可从「使用指引」目录进入以下章节。表中编号对应专项需求的 30 项主题。控制台入口见 [index.html](../src/stock_predict_mailer/control/web/index.html)，目录与节点跳转由 [test_usage_guide.py](../tests/test_usage_guide.py) 核对。节点帮助、桌面和窄幅目录的浏览器用例见[测试清单](../scripts/run_workflow_browser.py)。

| 路径 | 对应内容 | 操作核对 |
|---|---|---|
| `#overview/knowledge` | 1–4，知识库用途、研究示例、首次使用和创建 | 合成年报的 28.65 亿元、正确日期和提前一天对照 |
| `#overview/imports` | 7–11，文件、Notion、网页、规则、清洗预览、公司与时间 | 六个步骤、五种分段、逐件核对及复用规则 |
| `#overview/knowledge-index` | 5、6、12、15、28，向量服务、入库进程、心跳、恢复及重建 | 两个进程同目录同配置、队列故障、更新和新索引校验 |
| `#overview/knowledge-documents` | 13、14、22、29，文档、分段、修改、旧版本和备份 | 拆并与修订、下架和删除的差别、预演及隔离恢复 |
| `#overview/knowledge-search` | 16–21、27，召回、三种模式、阈值、重排、过滤、回答和引用 | 先查主库再联查。区分向量调用与回答授权，保留未命中、误召和历史条件的处理办法 |
| `#overview/knowledge-analysis` | 23–26，普通、专业、专家与工具、时点 | 预测生成时刻、按角色分配和只读工具，单独测试节点再运行整图 |
| `#overview/node-models/knowledge` | 24，知识检索节点说明 | 从节点打开对应说明后返回原编辑上下文 |
| `#overview/help` 及以上章节的故障处理 | 30，常见问题与解决办法 | 会话失效、无命中、排队、模型不可用和重建未发布 |

旧库修复、备份和业务流程另见[知识库手册](private-knowledge.md)、[备份说明](workspace-backup.md)和[跨模式操作](knowledge-modes.md)。

## 浏览器操作与验收依据

下表列出检查入口和断言。可在临时工作树下用 `python scripts/run_workflow_browser.py --case 场景名` 单独复核。每个场景使用自己的临时控制台。报告第 6 节列出完整结果、模型类型、测试边界与截图位置。涉及撤回、删除或修改的检查只操作合成副本。

| 入口及控件 | 操作后核对的行为 | 场景与可复查的脚本 |
|---|---|---|
| 目录卡片、更多菜单与默认库 | 按描述筛选，Esc 关闭菜单并返回焦点。归档后停用，恢复后再删空库，每次重新读取目录。 | [kb-workbench](../tests/browser_knowledge_workbench.js) |
| 快捷导入、档案、返回上限和翻页 | 取消向导不新建库。修改名称、描述、图标、检索方式、滑块和数值，核对保存请求、重载和服务端实际返回数量。用同题不同起始日期跨页回填，载入不重新查询。 | [kb-settings](../tests/browser_knowledge_settings.js) |
| 多文件向导、返回与恢复 | 同批选择正常文件、重复项和无效项，回退修改，比较快速预览与延迟回包。关闭 Worker 时核对待处理状态。刷新后保留已提交结果。 | [kb-wizard、kb-wizard-paused](../tests/browser_knowledge_import_flow.js) |
| 来源、网页、Notion、晚到回执 | 检查未配置提示、授权、绑定、预览、现有库导入和后续报告。离开原上下文后不得把旧回执显示在新库。第三方服务使用受控来源。 | [kb-sources、kb-late-receipt](../tests/browser_knowledge_import.js)、[kb-import-status](../tests/browser_knowledge_import_status.js) |
| 分段、公司标签与补标 | 对照正文和父段、自定义边界与发布结果。逐件保存公司，歧义时查看依据。补标预览只读，确认后生成新版本，旧引用仍可打开。 | [kb-segments](../tests/browser_knowledge_segmentation.js)、[kb-companies](../tests/browser_knowledge_company_labels.js) |
| 文档表、详情、原文和版本 | 按标签筛选，切换排序，批量启停并实际查询。定位数字，拆并、编辑、启停分段，重解析后核对新旧版本 ID、正文和历史链接。 | [kb-workbench](../tests/browser_knowledge_workbench.js) |
| 导入与索引、服务配置 | 查看心跳、刷新队列、切换服务、测试连接、撤销凭据、取消运行中任务。模拟 503、损坏文件与缺失向量，刷新再重试，核对旧版和完整索引。 | [kb-recovery](../tests/browser_knowledge_recovery.js)、[kb-recall-status](../tests/browser_knowledge_recall_status.js) |
| 召回条件、历史、证据与回答 | 检查文档类型、公司、主题、日期、候选数和重排是否进入请求。按时间点查两库财报，核对金额、单位和同口径差异。取消授权不发生成请求，已下架来源收起后不能重开。 | [kb-general-rag](../tests/browser_knowledge_general_rag.js)、[knowledge-time](../tests/browser_knowledge_time.js)、[kb-workbench](../tests/browser_knowledge_workbench.js) |
| 模型服务与用途 | 发现、选择、添加、测试和刷新，分别读取预测、知识问答和工作流能力。测试合成文本与业务原文分开。 | [model-services](../tests/browser_model_services.js) 及交付报告第 6.3 节本机实测 |
| 普通任务和历史报告 | 预览后再授权，分配角色库，核对模型实际输入。更新原件后新查询取新版本，历史任务重开仍能定位原版。 | [kb-workbench](../tests/browser_knowledge_workbench.js)、[kb-sources 的报告核查](../tests/browser_knowledge_cutover.js) |
| 专业画布与历史 | 从变量连接到单步运行，再检查条件分支、下游上下文、整图执行、保存重载、历史回放及撤回后的输出。 | [node-knowledge](../tests/browser_workflow_node_knowledge.js)、[knowledge-single、knowledge-multi](../tests/browser_workflow_knowledge.js)、[default-templates](../tests/browser_workflow_default_templates.js) |
| 专家、协作与只读工具 | 对照各角色收到的资料与实际 MCP 调用，打开两份报告交换顺序，撤回后再查来源。 | [finance-context-mcp](../tests/browser_finance_context_mcp.js)、[kb-expert-comparison](../tests/browser_knowledge_expert_comparison.js) |
| 内部帮助入口 | 检查节点说明直达、窄屏目录、历史来源跳转和返回时的编辑状态。 | [usage-guide](../tests/browser_usage_guide.js)、[usage-guide-narrow](../tests/browser_usage_guide_narrow.js)、[专业节点](../tests/browser_workflow_knowledge.js) |

布局检查将每个可见控件滚入视口后核对中心点，记录整页宽度、遮挡、横向超界及按钮文字溢出。相同控件在不同尺寸和主题下重复计数。布局数据不能替代实际操作断言，也不能代替读屏软件、系统缩放和其他浏览器的人工体验。
