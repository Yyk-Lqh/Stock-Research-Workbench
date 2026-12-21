# 专业工作流节点专项验收

## 模型参数与共享 · 2026-12-21

运行以下离线检查。浏览器场景使用 gstack `/browse`，测试工作区替换全部模型请求，不使用用户的密钥、工作区和计费服务。

```sh
python -m unittest discover -s tests -p "test_workflow_model_controls.py" -v
python scripts/run_workflow_browser.py --case model-controls --case model-controls-compact --case model-controls-320
python scripts/run_workflow_browser.py --case llm --case agent --case classifier --case http --case prediction-agent --case node-editing --case node-views
```

- 1440、390 和 320 像素分别打开通用 Agent、预测主分析、问题分类器、参数提取器和 LLM。调节滑块、数值、模式、开关和格式，保存后重开。切换模型时定位无效覆盖，再切回核对草稿。
- 在旧版合成模型档案上用方向键将最大标记从 512 调至 513，再手动改为 200。核对调试请求、标题与服务端工具用量。模拟安全拒答，检查不重试、不发布被拒绝的文本。网关同名模型不能自动获得直连扩展。
- 进入管理页再返回画布，检查两边的草稿。对比共享与非共享节点，检查同步、单次撤销和草稿保护。检查排序边界、授权工具选择和不可用能力的提示。
- 按[模型和供应商能力](professional-workflow.md#模型和供应商能力)核对具体参数组合。上述模拟不证明供应商实际接受请求，也不验证计费或搜索结果质量。

## 节点说明与回放 · 2026-12-21

从可编辑节点、自动入口和旧卡打开指引时，核对返回后的原节点、草稿与焦点。系统运行图另从预测、风险和建议三张复核卡逐一进入手册，再核对原回执、证据与只读状态。浏览器用例、合成样表与运行记录见[节点手册专项验收](usage-guide-acceptance.md#2026-12-21-节点手册与画布跳转)。

## 总验收 · 2026-12-20

本轮从 `be05a8f` 接续到 `4c53e73`。以本地 32 种可执行节点为统计单位，32 项已改并验证，原有能力只回归、部分实现、未开始、受外部条件限制、不适用均为 0。另验 3 类自动入口、6 项预测检查和 5 类旧卡，不重复计数。范围和逐项提交见[矩阵](professional-node-matrix.md)。采用合成数据、回环服务、测试模型和模拟交付，不涉及正式库或外部系统。

本机 `.tmp/专业节点验收索引.html` 提供两个示例、32 项配置截图、42 组面板前后对照、深浅主题、失败复现、性能和原始回执。点击场景名看原始回执，点截图数量按拍摄顺序翻页。也可查看同名 Markdown。集中的验收结果见 `.tmp/np-closure-results.json`。下表的日志在 `.tmp/`，浏览器目录在 `.tmp/workflow-browser/`。原始材料保留在独立克隆，不随仓库分发。

索引核对了 869 个不同的本地链接目标。用 gstack /browse 在 1440、390、375 像素宽度检查检索、按行查看前后图、场景内翻页、键盘首尾切换和关闭后焦点返回。验收截图与操作记录见 `.tmp/np-check-index-jkmgigci/index/`。

### 测试、构建与安装

| 检查 | 本轮结果 | 本机依据 |
| --- | --- | --- |
| Python 3.11.15 | 2064 项中 2062 项通过，2 项跳过，耗时 1800.736 秒 | np-verify3-311.log |
| Python 3.13.9 | 2064 项中 2062 项通过，2 项跳过，耗时 1859.047 秒 | np-verify3-313.log |
| 合成业务 | Python 3.11 与 3.13 各通过 67 组，逐个核对场景、测试方法及回执 | scenarios-6bmoenzt、scenarios-43c39jwu、np-joint-final-pub-*.log |
| 前端 | Node 24.16.0，286 个 JS、CJS、MJS 文件通过语法检查，22 个 CJS 通过 | np-publish-check-js-3.log |
| 构建和仓库 | 两版 compileall、CI 范围 Ruff、资源一致性与预算、结构目录、运行图、命名、仓库卫生及相对 1b7fd5e 的 Git 差异均通过 | round2-np-publish-ci3.log |
| 资源 | 按 LF 字节数，memory.js 3,178,213 / 3,265,000，style.css 331,384 / 332,000，workflow-nodes.css 7,918 / 8,000，workflow-fields.css 6,290 / 6,500 | scripts/build_console.py --check --check-budget |
| 安装包 | Python 3.11、3.13 离线全新安装与升级均通过。每版从 1b7fd5e 升级后两次重开历史库。只读结构检查未写入原库，没有新增执行。采用新资料和撤权后再回看，旧文件摘要均未改变 | round2-np-publish-wheel-{fresh,upgrade}-{311,313}.log |

两版 Python 都在 Windows 当前账户下跳过两项符号链接用例，分别涉及诊断工具的库路径和预测归档与锁文件的路径。没有放宽路径限制。安装包检验使用 Stock-Research-Workbench 0.6.0 的临时隔离环境，保留两套命令行入口和模拟邮件检查。

扩大 Ruff 范围到整个 `src` 后，`数据面` 和 `数据面（大股池）` 共 21 个旧脚本报告 103 条问题。对照 `be05a8f` 的相对文件、代码、位置与消息完全相同，新增 0。两个目录不在仓库 CI 的 Ruff 范围内，本轮未改。见 `.tmp/np-compare-legacy-lint-release.log`。

### 浏览器全量复核

按 `python scripts/run_workflow_browser.py --list` 中的清单，用 gstack /browse 在同一提交上分 12 组复测，110 项全部通过。检查各组状态、退出码、场景列表、结果与原始 JSON。总共 1630 张截图，覆盖的场景没有遗漏或重复计数。

| 分组 | 通过数 | 验收目录 | 日志 |
| --- | ---: | --- | --- |
| 画布、端口、输入首链和轮询 | 7 | `run-orbv16vy` | `round2-np-closure-canvas3.log` |
| 深浅主题、十种尺寸 | 1 | `run-6h3ftki2` | `round2-np-closure-themes3.log` |
| 检索、分支、人工与循环 | 4 | `run-m7oj876l` | `round2-np-closure-flows3.log` |
| 输入输出、数据和预测 | 12 | `run-dc5ha7hg` | `round2-np-closure-panels3.log` |
| 迁移、模型、Agent 和转换 | 12 | `run-3dhp3f3d` | `round2-np-closure-extended3.log` |
| 子图、恢复、版本与校验 | 13 | `run-pqro7f44` | `round2-np-closure-entries3.log` |
| 触发器、模板和预测复核 | 14 | `run-6wkw_j7g` | `round2-np-closure-templates3.log` |
| 工具、插件与目录 | 13 | `run-mnqd7kg9` | `round2-np-closure-tools3.log` |
| 工具接入、研究和复盘负载 | 11 | `run-_2dagrhs` | `round2-np-closure-research3.log` |
| 联合复核、市场和报告 | 10 | `run-mc9nxvqc` | `round2-np-closure-market3.log` |
| 个人研究与桌面功能 | 9 | `run-1g8bx6bg` | `round2-np-closure-desktop3.log` |
| 观察、研究首页、查询和来源模板 | 4 | `run-9ovytq65` | `round2-np-closure-recheck3.log` |

早先的一次整套浏览器执行 `run-fxstic8f` 有 105 项通过。Agent 事件先后顺序已修复，另四项为进程、通信或截图失败。按组复测时还出现过 `run-cebprbw4` 的多库检索截图失败和 `run-s5wojhio` 的迭代脚本与 gstack 暂时失联。 在 `657b7bc` 的一轮分组执行中另有对话重试失败，修复经过见下文。上表从头重跑，未沿用这些批次的计数。

用 gstack /browse 模拟十种屏幕尺寸，每种分别检查深浅主题下的整图、节点库、输入、模型、分支、迭代、调试、回放。160 份截图均检查实际 PNG 尺寸并核对互不重复。未做物理触屏设备实测。 十种尺寸的对照图见 `np-view-tz_tfkx5/matrix-confirm/`。窄屏抽屉展开时以表单为主，关闭后回到画布。小屏整图适配会缩小卡片，可手动放大后查看。

对照 `np-panels-nb1_waz8` 和 `np-panels-1z830vxy` 下的 `panels/audit.json`。两个流程的 37 组节点和 5 类旧卡共 42 组。修改前有 3 张卡片的端口中心重合，中心点命中 105/134。修改后为 140/140，42 组均未发现横向溢出或端口中心重合。完整显示两行说明，更长的说明可滚动。

### 对话恢复和取消后立即重试

在专业模式的预测流程对话中，模拟提交回执中断，用原提交标识恢复。切至另一条流程，放行迟到事件，再切回，点击“取消运行 → 重试此版本”。原实现先写入取消状态，旧工作线程稍后才从活动列表移除。两者之间的重试可能得到 `BUSY`。见 `run-kv1s24hj/chat/failed.png` 与 `np-retry-red.log`，原测试期望 HTTP 202，实际为 400。

提交 `4c53e73` 为同一所有者的预测会话等候旧线程退出，至多一秒。等候时让出任务锁，随后重新确认流程及版本，继续执行原有权限、并发和幂等检查。`POST /api/workflows/definitions/{id}/runs` 的请求和返回结构不变。未取消的任务和清理超时仍拒绝并发提交，等候期间已删除的流程返回 404。两版 Python 分别用两个受控并发测试验证，见 `np-retry-guard-311.log` 和 `np-retry-guard-313.log`。

浏览器复测见 `run-pqro7f44/chat`。重试时总数恰为三条，分别为早先完成、原任务已取消、新任务运行中。刷新后自动恢复新任务并等到生成报告，再从历史打开原任务 `277a394c98144bc3ac33156544251149`，对照 `before-reload.png`、`desktop.png` 和 `result.json`。另在 760 像素宽度核对切换、发送、历史和报告，窄屏新提交为 `5e649e782dfb4709965cb9cad624ade8`。

### 从运行回执复查业务结果

- **画布与输入**。普通图和命名端口分别核对 413 与 161 个采样点，连续切换十次没有丢失原卡片。命名端口检查 29 项，同名节点、身份和版本切换检查 33 项。六次迟到校验与一次延迟导入没有额外生成任务。
- **模型及输出**。从空画布建图，入口含证券代码与研究问题，经两条有序消息、JSON Schema 和三个命名字段传给输出。回环模型实收 3 次，3 次都匹配原请求。两次运行成功，1 次类型错误被拦截，错误时不执行输出。删上游字段后定位到第二条模型消息，修复后保留 0 与 false。另验版本冻结和模型停用。
- **检索与直接回复**。同一组七次实际请求中，经典和多库分别命中一条、两条引用。两次无命中返回零条引用，分别排除两条历史片段。检查请求正文、回复次数和下游具名输出，共 40 项。
- **分类、条件与人工**。93 项检查覆盖分支顺序和 14 份路径记录，另用 32 项检查核对人工通过、退回和超时。迭代与循环执行九次，58 项检查涵盖子图作用域、退出、取消和重开。
- **Agent**。Agent 任务 `d6c27c9f887b4ae4a70242a9d4eff555` 的异常策略、实际出口和下游结果依次记录于序号 48、50、55。核对了中间状态和 16 条最终事件。
- **迁移**。任务 `27ddab1f0f9044999bffc17608dec350` 从修复后的版本读取五份不同的合成结果，事件 22 条，原稿未执行。
- **复核与触发**。定时、Webhook、推送和发布事件均在隔离夹具中验收。另核对画布确认前无投递、确认后一次模拟发送，对话跳过仍保留报告，刷新没有恢复已清除的授权。复核见 `prediction-review`，画布任务 `3a09741dc8b34c93b81f13d2817c3cc7` 的交付标记为 `simulated`，对话任务 `587eba6c10be4f4683c54c0b7c575024` 的交付为空。
- **工具与数据处理**。主工具失败后共尝试两次，后备一次。空结果只调用一次主工具。对照 `tool-recovery` 的任务 `9130af5bfbaf421b82f8fbb224fe396c`。另从模拟服务错误、响应缺标识、布尔误作数值和字段缺失四种错误恢复，核实修正后输出保留零值。列表、聚合、模板、代码和赋值联合检查 78 项。
- **系统预测**。任务 `e56ca0dcdebb49f8bb7a484b00d0ceec` 的系统预测链通过 235 项检查，共 49 条事件。报告原件摘要前缀 `cc1d39e5ed05`，两张图表，一次本机模拟交付。刷新和回看没有新增执行。10 个节点、9 条边，端口和连线测量 906 个点。
- **训练、同业、市场与数据库**。用相同快照对照训练节点评分、输出调试和整图结果。十次同业与市场样例覆盖晚披露、样本不足、时点不一、重复清单和补齐报价。数据库五次读取依次返回 1、0、3、2、0 行，对照下游输入与截断状态。均用合成样本。

### 性能对照

从 `be05a8f` 的隔离副本与本轮提交分别启动本地服务。用 gstack /browse 模拟 1440×900，核对浏览器所载脚本与样式的摘要。按旧、新、新、旧、旧、新的顺序执行同一脚本，每个动作每轮先预热 6 次再测 40 次。每版每项合并 120 次，取中间两项的均值与最近秩 P95。单位为毫秒。计时从派发操作到同步读取布局，不含下一帧等待、合成绘制或联网。拖动使用画布上的模拟指针事件，浏览器真实操作另见 canvas-actions。

小图四个节点，两个同名模型及超过 3,500 字符的消息。满图为 24 个节点和 64 条边。逐帧检查前一组卡片是否全部离开文档。全卡重建次数与节点局部变更分开。脚本见 `np-final-actions.js`，日志为 `np-bench-final.log`，原始计时及请求见本机索引。

| 操作 | 基线中位数 | 本版中位数 | 基线 P95 | 本版 P95 | 全部卡片重建次数，基线 → 本版 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 入口和长消息切换 | 14.70 | 11.35 | 26.60 | 18.60 | 120 → 0 |
| 同名模型切换 | 12.85 | 9.50 | 24.00 | 13.80 | 120 → 0 |
| 四卡缩放 | 2.35 | 1.90 | 4.40 | 3.60 | 0 → 0 |
| 长消息编辑 | 3.15 | 2.80 | 5.50 | 4.10 | 0 → 0 |
| 平移 | 1.55 | 1.40 | 3.60 | 2.90 | 0 → 0 |
| 四卡拖动 | 1.65 | 0.60 | 3.30 | 1.20 | 0 → 0 |
| 满图切换 | 18.60 | 6.65 | 30.30 | 11.20 | 120 → 0 |
| 满图缩放 | 5.45 | 4.40 | 10.80 | 9.20 | 0 → 0 |
| 满图拖动 | 3.00 | 2.30 | 5.20 | 4.10 | 0 → 0 |

本轮两版各 1,080 次计时操作都观察到相应状态变化。按每轮首尾核对，页面元素数量没有净增加，测量区间没有额外 fetch 请求。三种切换各自从 120 次整组重建降到零次，满图切换的中位数下降约 64%，P95 下降约 63%。其余动作也未发现整组重建。六轮长消息编辑后均保留原输入控件、焦点和第 88 位光标。不同轮次会波动，例如本版满图切换的三次单轮中位数为 5.80、6.25、8.55 毫秒。这些结果描述本机合成操作，无法据此推断其他设备或外部服务的响应速度。

长流程在暂停期间的事件游标为 `0 → 100 → 200 → 300 → 316 → 316`，共 11 页、5 份末页快照，额外读取任务的请求为 0。终态后不继续轮询。

附带复测预测复盘列表。100 和 1,000 条合成记录分别执行 40 和 100 轮，各预热四轮，写请求均为零。100 条列表中位数 57.85 毫秒，P95 为 70.10 毫秒。1,000 条列表中位数 72.00 毫秒，P95 为 85.40 毫秒，首次冷读用时 2,080.6 毫秒，发出三个读取请求。详见 `review-load-100` 和 `review-load-1000`。这组数据在 Python 回归期间采集，与上表的独立画布测量分开统计。

## 两个可导入的本机样例 · 2026-12-20

### 试用首链与说明框

预览还提供本机样例 `.tmp/专业模式-证券研究首链.json`。在“新建流程 → 流程管理 → 导入”中选择样例，保存并在目录重开。填写合成代码、研究问题和普通消息。入口给出 `ticker` 的来源，模型的 `structured` 字段经 Schema 校验后传给输出的 `request`。绑定本机 Mock，仅用于核对提示词和字段。更换隔离环境后需重新选择可用的测试模型。

首版样例同时指定字段清单和 Schema。Mock 按规则回显了含附加字段指令的提示词，无法精确等于原问题。改用单一 Schema 和结构化对象。版本 `5eff0cd7290d` 先后输入 SYN.A“报告期是哪一季？”与 SYN.B“如何核对披露时间？”。两次均核对 `ticker`、`request.text` 与输入逐字相符，各 13 条事件和 1 次 Mock 调用，没有工具或邮件事件。任务 `78afb88a051e41f28a62e1fbcc0fd4e5` 与 `f94e6c36f16548f99dc4afcfeff8f309` 见 `.tmp/np-lab-check-brbegacs/preview/result.json`。

运行时核对卡片发现，输出说明第二行被切掉。Agent、分类、分支、检索、人工、输出、模板和代码共用的固定高度覆盖了两行设置。提交 `657b7bc` 删除这条样式。重跑编辑和历次回放，五次测量从可见高度 34 像素、内容高度 48 像素变为 48 和 48。对照 `run-0tsnhoyg` 与 `run-ds7ooi26` 的 node-chain/output-runtime.png，再看本机样例目录的 first.png。长于两行仍可在说明框内滚动。

### 汇合后核对真实输入

在编辑状态按配置列候选项，回放沿用该顺序会让三路互斥汇合始终先显示行情。修复前的 `.tmp/np-lab-check-0gmaicz2/preview/filing.png` 中，财报路径虽已执行，卡片仍先列行情。提交 `1f8ec47` 改为读取本次聚合事件，区分命中、没有命中和缺记录。前后端沿用同一份字段路径。专项复测见 `run-6l__qecg` 的 node-routes、node-transform、data，另用单元测试核对旧记录、空集和分组。

使用隔离服务打开“专业模式 → 新建流程 → 流程管理 → 导入”，选择本机 `.tmp/专业模式-研究问题分流.json`。保存后从目录重开。七个节点、八条连线，三个输入共用流程版本 `94d244c12cfd`。每次均有 21 条事件、4 条实线、4 条虚线，通过输出节点核对 `checklist`，没有模型、工具或邮件事件。

| 输入 | 实际路径与字段 | 任务 ID | 截图 |
| --- | --- | --- | --- |
| 行情与财报 | 首条命中，行情核对 `prices.value` | `7f704e04716f4db095ac1c83c41eaded` | market.png |
| 财报 | 第二条命中，财报复核 `financial.value` | `bdd83972948243929e941d2b810a093b` | filing.png |
| 财报已撤回 | 默认路径，其他研究 `general.value` | `2dcacda9be784baa84fb1455ffcb0632` | default.png |

截图与 `result.json` 同在 `.tmp/np-lab-check-1oa8n8_o/preview/`。1600×1000 下，系统流程从目录和直接链接进入时，首尾卡与两侧浮层分别相距 39 和 41 像素，分流示例导入后分别为 13 和 15 像素。

## 回放和并发补测 · 2026-12-20

下文的 `run-*` 目录均相对于独立克隆的 `.tmp/workflow-browser/`。每个场景都有独立 `result.json`。以下为各次专项复测，另计完整回归。

| 复现和原因 | 修复和实际检查 | 截图、运行和提交 |
| --- | --- | --- |
| 校验计划或导入文件尚未结束，返回目录再重开同一画布。仅检查图的引用仍会命中。只读回放还显示编辑中流程的操作 | 切走或查看运行记录时作废旧请求。六次延迟校验和一次延迟文件读取均未覆盖画布或多提交任务。回放不向草稿请求运行计划、校验或打开定时管理。切回编辑可校验原流程，画布和流程对话各执行一次同一版本 | 修复前看 `run-6qov149p`、`run-9p9d6ljj` 和 `run-axxqtr2f` 的 validation/failed.png。修复后看 `run-mob5xbdk` 的 validation/run.png、schedule/timeline.png，另测 draft-safety、migration。提交 `0c0c89f` |
| Agent 先记录错误处理策略，稍后才确定出口。首轮在收到原因时立即查出口，界面还把缺失结果显示为 `{}` | 用实际响应分两页交给界面，先停在 agent_failure。此时显示等待输出。按实际游标取余下事件，正常出口跳过，异常出口的命名结果和任务原件均含 WORKFLOW_AGENT_LIMIT，错误事件仅一次 | 首次见 `run-fxstic8f/agent/failed.png`，稳定复现见 `run-5e8z092c/agent/failure-pending.png`。修复后见 `run-omyc1tvr/agent` 的 failure-pending、failure、failure-output。任务 `3e694149ed4c493494ce8028a5bbd998` 共 16 条事件，原因、出口、下游结果序号 48、50、55。提交 `e40ec4f` |
| 分类或条件命中一路，互斥汇合只收一路，其他模板指向汇合的边仍是实线。此前只看目标和来源摘要里的 selected | 利用活动来源、实际出口及节点状态区分执行路径。验证默认、重排、历史版本共 14 条路径，每次八条边只留四条实线。人工通过、退回、超时共三条路径。另测同名错误字段、共用出口、普通数据字段 selected 和旧记录 | 对照 `run-mqitsmuj/node-routes/failed.png` 和 `run-6fxoquvb/node-routes/classifier-old-market.png`。后者 node-routes 79 项，node-review 32 项，agent、prediction-agent 同批通过。提交 `0b3d348` |

### 同一克隆并行验收

两个 prediction-agent 夹具同时使用固定回环端口，`run-fxstic8f` 的该场景通过，`run-omyc1tvr` 的同一场景在读取演示工具时收到会话拒绝。因此后者仅引用单独通过的 agent、http 记录。错开后 `run-6fxoquvb` 四项全部通过。测试器按端口递增顺序获取本克隆的进程锁，包含指定的模拟服务，结束或中断由系统关闭文件释放锁。控制台身份规则未变。提交 `d74711f`。

双 Python 各跑 38 项夹具及渲染测试。另由 Python 3.11 保持模拟服务 9428 的验收锁，3.13 领取 9328 的锁后等待 1.5 秒，未提前启动服务。释放后 `run-ec7yf373/prediction-agent` 通过，两个端口的锁都可再次领取。见 `.tmp/np-port-isolation.log`。该锁只协调同一独立克隆的浏览器脚本。

## 第 6 批补测 · 五类旧卡修复后重开

只验证旧卡能保存为草稿会漏掉两类问题。旧表单把配置里的 `type`、`label` 误作表单输入，还允许在通用流程选择预测专用卡。改用当前图、入口与服务端节点目录筛选。草稿修好后，服务端用校验过的执行图生成可运行版本，旧资料随之丢失。复现见 `run-1qcypyzy/migration/failed.png`。在版本上单列只读旧记录，重开时只在编辑图中按原 ID 加回。原执行图、已有快照与已绑定触发器保持原样。提交 `a28756e`。

1. 打开旧流程，选择保留草稿或“检查并替换”。分别取消、确认替换 model、trained、review、custom、unknown_step。预测图另测不能再选第二个入口，也不能改成变量专用模板。
2. 在变量图中将五张旧卡分别改成一个新模板，手动绑定 `entry.message`。保存后从目录重开，展开“旧版配置”核对原条件、训练版本与 0 值，确认旧凭据已过滤。
3. 输入合成值 `SYN.A`，检查五个结果分别带原类型后缀。七卡十线共执行一轮，旧稿运行数为 0。重查原版本内容不变，任务和事件没有旧模型配置、模型调用、邮件或工具调用。
4. 首次重开时面板从旧卡切到模板后变宽，输出卡被遮住一部分。整图适配跟随后续替换，手动缩放不变。提交 `bf5847c`。对比 `run-rylg6ty2/migration/reopened.png`、`run-zm61h5bn/migration/reopened.png`，后者输出卡右侧还余 15 像素。任务 `cf92352e84d84e289d8804ce109fa907` 的 22 条事件和五个结果见同目录的 `result.json`、`five-results.png`。双 Python 分别复测旧卡、目录和回放完整性 34 项。

### 默认画布、长图与离开后的迟到校验

- 目录在画布隐藏时载入完成，首次显示缺少可见区域的测量。空画布导入长图时也可能只露出第一张卡。`aad495f` 在首次显示和整图替换时按可见区域适配，保存过的手动缩放不变。对照 `.tmp/np-lab-check-573w1m9p/preview/canvas.png`、`.tmp/np-lab-check-utv7006k/preview/imported.png`。修复后 `.tmp/np-lab-check-xv1zix9u/preview/` 的 canvas、cold 与 imported 分别对应目录转入、直接打开和导入。1600×1000 下十张系统卡左右余量为 39 和 41 像素，七张示例卡为 13 和 15。`run-gwctuyys` 另测切回目录、手动缩放、迁移长图和撤销，见 canvas-actions、draft-safety、migration。
- 切回目录不改变正在编辑的图，原校验请求仍以为画布可见。`run-jr505am0/validation/failed.png` 记录了离开画布后弹出的运行表单。`4d71d50` 使离开前的校验失效。`run-lj_vp0n8/validation` 的 left-before-validation 和 result.json 验证校验与运行途中返回目录、重开原图、迟到报错，不弹旧表单，无多余提交。随后从画布、流程对话分别提交，只有这两次同版本运行。
- 离线示例 `.tmp/专业模式-研究问题分流.json` 从“流程管理 → 导入”加载。首次保存后回到目录，重新点开刚保存的卡片。向同一版分别输入“行情与财报”“财报”“财报已撤回”。结果依次为行情核对、财报复核、其他研究，每次 21 条事件，无模型、工具或邮件事件。见 `.tmp/np-lab-check-xv1zix9u/preview/result.json`。示例与试用配置只在独立克隆本机保存。

### 同样本面板复查

原始测量和修复后测量分别在独立克隆的 `.tmp/np-panels-nb1_waz8/panels`、`.tmp/np-panels-56haf9ki/panels`。同一套 gstack /browse 脚本和 1440×900 视口，共 25 个变量面板、12 个预测面板与 5 类旧卡。合成小图故意保留必填缺项、未绑定模型和独立节点，以查看编辑时的错误。业务结论另见实际运行证据。

对照 `audit.json` 的 ports，按各面板记录的端口方向与端口名计数。取端口矩形中心，检查该点最上层元素所属的端口名。初测 105/134 命中，三张卡存在同中心端口。复查 140/140，42 个面板均未检出重叠中心或横向溢出，浏览器无未处理异常。两版额外端口数量不同。搜索 `market_breadth` 从零结果变为仅命中对应节点。合成历史、侧栏和所有面板的 57 张图同时见 `.tmp/np-view-zw4hn9o4/post6`。

## 第 6 批 · 画布、调试与历史保护 · 2026-12-20

下表路径相对独立克隆的 `.tmp/workflow-browser/`。PNG 省略扩展名，场景目录中的 `result.json` 保留此次核对项，旧失败目录保留用于对照。浏览器均为 gstack /browse 的模拟视口。任务、私有文件、模型和邮件均使用隔离夹具。

| 问题与根因 | 操作与修复结果 | 证据 |
| --- | --- | --- |
| 重叠旧卡和系统模板沿用原始坐标，端口测量早于画布显示 | 首次打开在可见区域安排可编辑副本，保留原版本和手调视口。实测撤销重做后 3 卡 2 线的 413 个采样点一致，10 次切换复用原卡。另测命名出口 161 点。预测模板 10 卡 9 边、12 个面板 | 原图 `run-_n7hsow9/upgrade/editor`，撤销偏差 `run-pfei754z/canvas-actions`。修复见 `run-y3bigcdp/upgrade/editor`、`runtime`，`run-gxrg2o23/canvas-actions` 和 `run-y3bigcdp/prediction-panels` |
| 端口推荐顺序、键盘焦点和用途关键词不一致 | 32 种执行类型和 3 种自动入口共查 100 个词，另查 24 节点上限。命名端口直连、插入模板、选择或取消多出口、框选复制、撤销重做、重开和两次传值，29 项通过。内部引用指向副本，外部来源不被改名 | `run-gxrg2o23/catalog` 与 `node-ports` 的 recommendations、named-ports、through-template、branch-options、copies、reopened |
| 显示了只有部分路径提供的必填值，提交时却报 VARIABLE_PATH | 必填只选能覆盖目标的来源。设为可选或补默认值后可用。分类与条件的同一条输入在调序前后各跑三条出口，12 次运行、65 项断言。分类和条件连线分别采样 391、397 点。打开详情后整图 69% 调为 65%，手调 73% 保留 | 原问题 `run-51nqo_5w/node-routes`。复测 `run-6v8jfq0f/node-routes` 的 branch-required-refs、branch-partial-ref、classifier-keyword-error、classifier-history |
| 旧分类器未写策略，导入时会从本地匹配改成模型调用 | 复现见 `.tmp/np-keyword-red.log`。恢复默认关键词并保持原说明。确认改为模型时才生成可审阅的建议。取消、显式切换、原版未改、可用视觉与不可用模型分别验证。升级草稿先产生修改标记又挡住首帧适配，已另行复测全部三卡 | `run-zhuumbqc/classifier/legacy-keyword` 对照 `run-b0fpn9v7/classifier/legacy-keyword`、controls。Python 3.11 与 3.13 各 45 项见 `.tmp/np-six-classifier-*.log` |
| 同名卡、模式与版本切换期间仍有编辑窗口和旧请求 | 33 项通过，涵盖两套同名配置、7 次延迟生成、光标、选择方向、Escape、撤权与重新可用、普通模式和另一身份、新旧版本结果倒序返回。核对任务 `fcb95b2501fc4fd4939b38cacf4bead9` 和 `a124fc3cbe5b4cb586365099a99cc719`。另有 22 项草稿保护，模拟存储拒绝后仍能恢复 | `run-gxrg2o23/node-editing` 的 twin-picker、source-location、disabled-draft、owner-restored、previous-version、current-version，`draft-safety` 的 import-result、quota-denied、draft-restored |
| 调试前看不到上游范围，手填 JSON 易丢失类型 | 预测报告单步列出 8 个上游，归档标为跳过，不含下游投递。变量节点填写测试输入，核对 0、false、未提供项、文件和文件列表，取消不建任务。多回复和多输出场景 45 项，3 次运行 | `run-y3bigcdp/prediction-panels/debug-scope`、`node-returns/debug-input`、`debug-preview`、`zero-and-false` 及 `data/debug-files` |
| 旧卡没有执行器，旧流程的步骤标记不能作为授权依据 | model、trained、review、custom、未知卡均以草稿保存。首次浏览器验证在预测图替换未知卡。五类逐一替换、重开与输出见本页第 6 批补测。每类的拒绝执行、另存、重开与历史隔离分别由 `test_workflow_node_legacy.py` 验证。升级另测旧代码、模板、容器、人工状态和已绑定版本 | `run-y3bigcdp/migration` 的 before-reload、passed 及 `upgrade` 的 directory、editor、runtime、replay。联合演练 60、61 |
| 报告步骤完成时，较早的任务请求还没有产物 | `run-y3bigcdp/node-database/empty-file-result` 与 failed 相隔一次刷新。改为同一读事务返回增量尾页和任务。实测 101 项检查、5 次整图和 1 次单步，推迟终态时不能读取前一次报告，0 条进入本次原件。另验等待人工时游标 0、100、200、300、316、316，整个场景 11 页中 5 个尾页带任务，额外详情读取 0 次，完成后不再轮询 | `run-betolba5/node-database` 的 bounded-count、empty-file-result、empty-report、debug、replay，`run-betolba5/canvas-polling`。双版本各 17 项见 `.tmp/np-snapshot-filter-*.log`，含在任务读取与事件读取间真实提交一次 SQLite 写入 |

### 双主题页面验收

`run-gxrg2o23/node-views` 的任务 `baacf05ab6bd4f68b4df4b711b4e76b5` 已完成。在 1920×1080、1600×1000、1440×900、1366×768、1280×720、1024×768、768×1024、430×932、390×844、375×812，深浅各测画布、节点库、输入、LLM、分支、迭代、调试和运行详情，共 160 种组合。逐项检查相应控件、首末行、焦点和几何边界。查看本机截图时发现 375 像素的长名溢出和中等宽度下节点库挡住起点，已将命中检查纳入回归。对照 `run-trvev3kq/node-views`、`run-qmpx48hd/node-views/library-light-1280x720` 与 `run-gxrg2o23/node-views/library-light-1280x720`、`branch-dark-768x1024`、`llm-dark-375x812`。窄屏允许抽屉覆盖画布，检查关闭、返回和再次选择。不代表真机或读屏器认证。

复跑时使用本地隔离 Python 和 gstack /browse。主工作台端口不作为浏览器夹具，市场大厅验收已迁至 20440。

```powershell
& $p scripts/run_workflow_browser.py --browse $B --case canvas-actions --case catalog --case node-ports --case node-views
& $p scripts/run_workflow_browser.py --browse $B --case node-editing --case node-routes --case migration --case upgrade --case classifier
& $p scripts/run_workflow_browser.py --browse $B --case canvas-polling --case node-database --case prediction-panels
```

## 第 5 批 · 2026-12-20

路径以独立克隆的 `.tmp/workflow-browser/` 为根。每个场景的 `result.json` 含断言和运行摘要，截图为同目录的 PNG。均用 gstack /browse 访问隔离服务，使用临时训练版本、合成资料、本机 MCP、回环模型与文件邮件。视口尺寸由浏览器模拟。

| 节点及原问题 | 本轮实际结果 | 运行与截图 |
| --- | --- | --- |
| N22 训练评分曾可从调试进入登记，长结果会在下游丢失结构 | 本机 Ridge 截止日 2020-10-08，特征日 2020-10-07，直接调试、调输出及整图分数一致。前两次不可当正式预测复用，整图版本可核对。刷新后停用阻止新任务，旧评分不变。70 项断言 | `run-bf271d78/node-trained` 的 configured、wrong-horizon、debug-out、inference、disabled-location、replay-source |
| N01、23、24、27 原错误只到大段 JSON，编辑时会继承授权 | 载入合成样例，跨组编辑、取消迟到请求、保留前导零、回到预测第 2 点冲突的下界。校验不创建任务，0 成交量与 9.441 观测值进入最终报告。完整模板逐项核对 10 份节点回执，复核退回后无交付。表单和错误各核对 12 个视口 | `run-yz7byuhq/prediction-analysis` 的 material-editor、material-error-375x812、point-error、basis-error、inputs、approval。旧滚动问题见 `run-1s919oey/prediction-analysis/point-error.png` |
| N04、07、21、25、26 旧版回放把并行委派画成串行，汇总会折叠同内容来源 | 系统预测 235 项断言。已运行输入、资料校验、事前归档、上下文、主分析、三名复核、汇总、图表、报告和交付。知识未选时显式跳过。两条输入事实加一条工具事实。1 次 get_context 返回 17 点，本轮 12 个观测、3 个预测、6 个历史预测未被覆盖。13 张卡片、14 条连接，回放前后 49 个事件未变 | `run-yz7byuhq/node-prediction` 的 receipt-forecast、receipt-retrieval、receipt-child-risk、receipt-merge、replay。原错误见 `run-wbfwmbwq/node-prediction/failed.png` 和 `run-bvdmbg56/node-prediction/failed.png`。MCP 超时、零选择和作用域见 `run-bf271d78/finance-context-mcp/model-and-mcp.json` |
| N27–29 旧下载会用新渲染逻辑，部分投递与成功难区分 | 合成任务 `be9d82c83324496d857b18915abfab13` 产生 1 份归档、1 份报告、2 张可放大的原图和 1 次模拟交付。报告原件散列前缀 `6fc921789856`。审批前资料被换掉或队列不符时停止。变量回答另测拒绝非授权地址、取消与模拟交付 | 同一目录的 receipt-chart、chart-detail、receipt-report、receipt-delivery。另一条流程见 `run-bf271d78/stock-research` 的 mail-confirm、mail-recipient、canceled-report 和 passed |
| N30 路径曾随任务图返回，表名与字段错误难定位 | 97 项断言。项目任务库限定本人同模式。临时 SQLite 只读查询按标的返回至多 2 条，另测空表结果和单步。5 次正式查询，历史回放不增加调用。任务回执不含文件位置和原始行 | `run-bf271d78/node-database` 的 sqlite-settings、invalid-table、invalid-limit、bounded-count、empty-file-result、replay |
| N31、32 输入时点和覆盖不足曾缺少独立提示 | 70 项断言，10 次运行含预期失败。可核验同业 2 家，中位数 −3.2%，差 13.2 个百分点。晚披露只剩 1 家时无中位数。市场清单 8 只，部分样例有效 3 只，涨平跌各 1。补齐后 3 涨、3 平、2 跌。旧表标明未核时点 | `run-bf271d78/node-samples` 的 timed-industry、too-few-peers、timed-breadth、no-valid-quotes、breadth-repaired、compare-replay |

回归发现 N16 的可读空正文提前失败，原记录在 `.tmp/np-empty-filing-red-.venv.log`。812e42a 恢复按空值分支询问用户。空块与纯空白均输出 0 字节，保留文件名，不调模型。导入零字节文件仍拒绝。文档权限与非空提取复测见 `run-up2uqvp_/node-sources` 的 uploaded、document-files 和 retired-blocked。

双版本专项记录见 `.tmp/np-node-prediction-frozen-*.log`，Python 3.11 和 3.13 各 265 项。修复空正文后的增补回归各 62 项通过，见 `.tmp/np-prediction-corrected-*.log`。集合有重叠，不累加。7 个工作流 CJS、Ruff、控制台构建及预算通过。联合演练 58–59 见 `.tmp/scenarios-x8iiramz` 和 `.tmp/scenarios-xqdfeb4f`，63–67 见 `.tmp/scenarios-hnfta11r` 和 `.tmp/scenarios-wkzka8md`。业务演练与浏览器场景使用不同的合成任务。

复跑示例（在独立克隆中设置 `$p` 为隔离 Python，`$B` 为本机 gstack /browse）。

```powershell
& $p scripts/run_workflow_browser.py --browse $B --case node-prediction --case prediction-analysis --case node-trained
& $p scripts/run_workflow_browser.py --browse $B --case node-database --case node-samples --case stock-research
& $p scripts/check_business_scenarios.py --case 58-node-prediction --case 59-node-checks --case 66-node-roles
```

## 第 4 批 · 2026-12-20

在独立克隆打开 `.tmp/workflow-browser/run-x38r3t83`。下列目录内的 `result.json` 存放本次断言与运行回执，PNG 为 gstack /browse 实际操作截图。时间涉及本机进程与回环夹具，不用作线上性能数据。

| 流程与根因 | 结果 | 截图与复测 |
| --- | --- | --- |
| N13、14、17、20。原先没有使用正式引擎的样例预览，旧错误定位会被底部重复提示干扰，首尾可空记录能流向必填字段 | node-transform 77 项。7 节点图从列表到受限代码、模板、会话与分组，4 次成功。混入布尔值的一次在列表第 2 项停止，无会话提交。两组预览与实际结果逐字相同，另一次超限拒绝。单步仅 2 次临时赋值，整轮提交 2 个会话变量，本轮变量不入库 | node-transform 的 program-issue、template-issue、preview-values、optional-record、assignment-settings、assign-proof、temporary-assignment、group-proof 和 failure-location。原重复提示见 run-wkvmoh8k |
| N15。仅分组有命中记录，普通聚合缺失来源与跳过分支难区分，已配置来源仍提示端口必填 | node-routes 38 项。两个路由节点各 3 个出口，重排前后 12 次分别核对生效来源和未走分支。另测连线收集、缺失保留 null、命名对象与分组冲突 | node-routes 的 branch-aggregate、classifier-aggregate。原星号见 run-l1bb21e3/node-routes/branch-aggregate |
| N16、18、19、21。已撤回的文件仍在旧选择内，字节截断不可见，工具开始与结束曾重复显示 | node-sources 72 项。7 次中 3 次完成，4 次按预期拦截。合成报表换算得到 -125 与 0，布尔 false 保持类型，默认单位 pct。回环 HTTP 的 JSON 对象经模板和提取进入只读工具，最终标的 QA-SAMPLE，价格 27，证据 mcp-close。撤权后拒绝旧绑定 | node-sources 的 retired-blocked、document-files、extract-invalid、extract-default、http-failure、expired-target、expired-tool、tool-result 及 read-replay。原选择问题见 run-zq8_42yy/failed.png |
| N21。主工具连续失败与后备、单步、重放需分辨实际调用次数 | 原工具 2 次失败，审批后再校验权限。无权时 403，恢复后后备只调用一次。回看历史不产生新调用 | run-49_1_zkk/tool-recovery 下的 recovery-retry、recovery-backup、call-timeline-375x812、call-chain-1366x768，以及 tool-mapping 的结果 |

Python 3.11 与 3.13 各完成 135 项节点、分支、列表、子图和会话测试，另有各 115 项文件与工具相关测试。两轮有重叠。记录见 `.tmp/np-assign-receipts-*.log`、`.tmp/np-fields-complete-*.log`。前端 5 个工作流 CJS、资源重建与预算检查通过。联合演练 55–57 的 JSON 在 `.tmp/scenarios-5dq3boip` 和 `.tmp/scenarios-v1dv5avf`，62 在 `.tmp/scenarios-dsdokccy` 和 `.tmp/scenarios-5whbv5_6`。模型、HTTP、MCP 与邮件均不使用外部真实服务。

## 第 2、3 批 · 2026-12-20

路径相对独立克隆的 `.tmp/workflow-browser`。全部使用隔离工作区与合成账号。场景中的拒绝、超时、取消均由断言核对。每个目录下的 result.json 为回执，截图按文件名检索。

| 场景与原问题 | 复测和结果 | 证据 |
| --- | --- | --- |
| N03、04。检索范围混用、旧回执残留原文、撤权后带回旧记忆 | node-knowledge 40 项。两种检索各接模型、直接回复与命名输出。7 次模型请求分别有 1、2、2、0、1、1、0 个引用，历史轮数 0、0、1、0、1、1、0。空命中可运行，无权阻断。撤回后核对请求、事件投影、面板、展开结果与账号切换 | 原问题 run-xrl3nlr1/node-knowledge/withdrawn-output.png。通过 run-47b1qkng/node-knowledge 下的 model-sources、classic-private-location、multi-no-hits、citation-withdrawn、after-retirement |
| N05、06。默认值与显式返回混淆，最后一张卡可能被详情遮挡 | node-returns 39 项。5 节点图单步只算 3 步，没有正式回复和输出。两次正式运行各 18 条事件，均按顺序交付两条回复和两个返回。0 和 false 保留，缺失字段命中默认，另一次显式填值覆盖。模拟已受理但丢回执后复用原提交标识和任务。重复名定位到行 | run-_mjv6zej/node-returns 下的 return-ports、duplicate-name、debug-preview、recover-submission、latest-packets、replay-canvas。原粘贴回归 run-h5b_1bmd/canvas-actions/failed.png，修复后 run-_mjv6zej/canvas-actions |
| N07。顺序调用只生成一次，却允许编辑轮数并按旧值记账 | 先得到 fixed / 9，修复为实际 fixed / 1，冻结配置仍是 9。切换保留未应用轮数，FunctionCalling 仍为 3。调试、授权、回放、用量、上限转异常，预测与通用画布均通过 | run-47b1qkng 的 agent、prediction-agent 下有 settings、runtime、replay。原错误见 `.tmp/np-agent-red-.venv.log` |
| N08、09。旧分类策略和重排可能改变路由含义，组合条件缺少未求值信息 | node-routes 26 项，分类和 IF/ELSE 各在重排前后走两个具名出口与默认出口，共 12 次。核对稳定出口、聚合命中、短路和冻结图。关键词或模型分别检查 | run-fautec_a/node-routes 下的 classifier-mode、classifier-keyword-error、branch-move、branch-new-market、classifier-history、branch-history |
| N10。恢复时需复查动作和输入，重建同名动作不能误接旧线 | node-review 29 项，通过、退回、超时 3 条实跑，5 秒时限实测 5594 ms。断开及撤销恢复原线、页面刷新、批准重放保护。重启和非所有者由服务测试覆盖 | run-fautec_a/node-review 下的 review-detached、review-restored、approve-pending、revise-replay、timeout-replay |
| N11、12。子图未完成参数丢失，高亮层挡住编辑框，错误位置难辨 | node-repeat 58 项，9 次运行。7 次完成，1 次达到上限按约拒绝，1 次在第二轮重试期间取消。确认行级错误、并发后顺序、局部初值、显式退出和只读回放 | 原问题 run-0x9m7648/node-repeat/failed.png。复测 run-a2l0ufmn/node-repeat 下的 each-code、each-incomplete、each-result、each-error、loop-limit、loop-canceled、repeat-replay |

第 2 批另跑 `node-chain node-knowledge knowledge-multi knowledge-single llm agent chat prediction-agent`，run-47b1qkng 八项通过。Python 3.11 和 3.13 分别 40 项通过，见 `.tmp/np-phase2-models-*.log`，5 个工作流 CJS 脚本通过。子流程与局部路径分别在两版各通过 61 和 63 项，见 `.tmp/np-repeat-v2-*.log`、`.tmp/np-paths-integration-*.log`。不同组有重复用例，不相加。

提前处理第 6 批的 P0 问题。旧版 actualKey 不再为未知卡分配执行器。未应用编辑和子图旧卡中的嵌套凭据在写入前被拒绝。初次重构引入的加载失败保留在 run-mqot8_uw，修复后 run-_n7hsow9 的 migration、upgrade、node-editing、node-chain 全通过。两版联合演练 60-node-upgrade、61-node-legacy 在 `.tmp/scenarios-xgprzlx0` 和 `.tmp/scenarios-zkobg4h5` 通过。仅在临时库预置历史绑定，调度线程已停用。

## 第 1 批 · 入口与结构化输出 · 2026-12-20

本轮独立克隆的证据根目录为 `.tmp/workflow-browser/`。每个场景有 result.json、夹具日志与截图。不在仓库中保存运行文件。已通过 gstack /browse 查看首链、错误定位、端口、草稿、迟到响应与入口截图，包括 `.tmp/np-view-dapsh04t/entries` 和 `.tmp/np-view-c00kuavp/ports`。

| 问题、入口与预期 | 实际核验 | 证据目录与文件 |
| --- | --- | --- |
| 新建空画布，用户输入 → LLM → 输出。消息引用证券和研究问题，模型声明文本、数值和布尔字段 | 刷新重开后发出 3 次匹配的回环请求。2 次成功，0 和 false 保持类型。1 次返回错误类型，WORKFLOW_MODEL_SCHEMA 阻止下游。停用模型无法通过校验 | run-ryldylrw/node-chain，messages.png、model-schema.png、model-observations.json、output-runtime.png、type-error.png |
| 编辑入口，把 question 改为 inquiry | 先显示引用影响。按诊断返回 messages.1，重新选变量并保存新版本，再次运行成功。历史冻结图和事件不变 | 同目录 broken-reference.png、located-message.png、repaired-runtime.png、frozen-run.png、history.png |
| 同名模型、切换模式和身份，故意让模型建议晚于表单变更 | 28 项通过。两条路径分别返回结论甲和结论乙，stock 为 SYN.A。6 次延时建议不能覆盖新的草稿，展开编辑器保留光标与选区 | run-ryldylrw/node-editing，twin-picker.png、source-location.png、twin-output.png、owner-restored.png |
| 多个输出入口叠在一起，value 误读消息，复制组覆盖原图 | 25 项通过，2 次实跑。命名入口分行，显式 value 传 0，旧线仍传正文。插入模板保持数据，插入分支先选择出口。修正高度后原图与副本 8 个数据口均可命中。保存重开保持端点、字段和模板引用 | 复现 run-w7n0x4gu/node-ports/copies.png。通过 run-suv96o2a/node-ports 与 run-ryldylrw/node-ports，through-template.png、branch-options.png、copies.png、reopened.png |
| 导入自称系统的自定义图、本机配额失败，业务键和凭据草稿 | 22 项通过。只运行导入的两个节点。保留嵌套 headers、environment、token_count、0 和 false。疑似凭据不落盘不提交。恢复写入后刷新仍可编辑。替换画布支持表单撤销 | run-w1rg_alp/draft-safety，import-validation.png、import-result.png、quota-denied.png、draft-restored.png |
| 手动、每日定时、Webhook、GitHub 推送与发布 | 仅本机隔离目录和模拟事件，按实际保存版本验证输出和入口时间线。自动入口仍需独立配置和启用 | run-ryldylrw 下 input、schedule、webhook、github-push、github-release 的 timeline.png 与 result.json |

分组复跑 `run-ryldylrw` 14 个场景通过。凭据修补后 `run-w1rg_alp` 的 node-chain、node-ports、draft-safety、migration、http 5 个通过。浏览器拖动使用真实 DOM 上的 PointerEvent，结合中心命中、实际连线和输出验证。键盘使用 gstack。Python 3.11.15 和 3.13.9 分别运行 test_workflow_literals、test_workflow_tool_contract、test_workflow_mapping 共 33 项通过，5 个 test_workflow*.cjs 通过。不同批次的重复场景不累计。性能以第 0 批为对照，完成共用面板改造后复测。

[能力矩阵](professional-node-matrix.md) · [实施计划](professional-node-plan.md) · [专业工作流](professional-workflow.md)

## 第 0 批 · 2026-12-20 修改前

独立克隆基线 `be05a8ffec3354096bddad23715329c6cb84a330`，工作区干净。只读核对远端 main 为 `1b7fd5e`。旧远端节点开发和验收分支均为当前基线祖先，分别相差 588 和 546 笔，保留领先 main 的 65 笔本地成果。新本地分支为 `codex/professional-node-upgrade`。原工作区、8767 和已运行的 8768 均未用作夹具。

以下均为独立克隆里 `.tmp/` 下的本地记录，原始日志、图、合成请求和数据库不纳入 Git。公开文档中的路径方便在同一次本机运行中定位证据。以下场景通过表示原断言满足，不能代替新增的专项验收。

| 证据 | 目录或文件 | 结论 |
| --- | --- | --- |
| gstack 官网 | np-dify-do8lghb8/docs、np-dify-1j4gkej8/docs、np-dify-pvenzrdk/docs、np-dify-yzorwtck/docs | 入口及 26 页，展开选项，另核英文六页。折叠图片初次未截全，补看官网关联配图及 Agent 外部输出页。可查 np-view-_segfesl/docs |
| 节点与端口 | np-panels-nb1_waz8/panels/audit.json、同目录 PNG。浏览命令见临时 np-baseline.py 和 np-baseline.js | 25 个变量面板、12 个预测面板、5 个兼容面板。实际目录与节点库集合一致。无未捕获的浏览器异常 |
| 优先场景 | workflow-browser/run-gn1kkvid、round2-nodes-before-core.log | canvas-actions、catalog、input、prediction-panels、migration、upgrade、branch、llm、human-output 共 9 项通过 |
| 扩展场景 | workflow-browser/run-or8t3ksz、round2-nodes-before-flows.log | 35 项通过，覆盖检索、模型、两类流程、转换、工具、子图、审批恢复、版本、触发及跨模式 |
| 查看界面 | np-view-iw4y27qr/before、np-view-1bt4ybaa/core | 逐项检查卡片、右侧面板和历史，另查诊断、模型设置、失败分支、人工等待、重开和回放 |

### 可复现证据

- `var-output.png` 对应依赖、ticker、question 三个入口的中心均为 (365,198)，实际命中 question。`var-knowledge.png` 的两入口中心为 (365,197)，三出口为 (513,197)，可见主出口实际命中透明 hits。多库同样重叠。用每口矩形中心的 elementFromPoint 复核。
- `search.png` 中按 market_breadth 搜不到节点，if 与行业也没有匹配。旧卡片和草稿的首个节点可被库覆盖。`branch/configured.png` 显示两组与默认路，现有操作未提供整组移位。
- 内存小图与源码对照发现入口 value 默认取 message、错误端口被接受、缺字段草稿影响目录、子图编辑重绘、调试训练写记录、知识别名绕过撤权复核、HTTP 重试不复核及合成邮件标记漏判。需要固化为能独立重放的测试。以上不包含任何真实投递或正式数据。

### 交互基线

在 gstack 隔离 Chromium 的 1440×900 视口，同一四节点小图含两个同名 LLM，长消息约 3,200 字。每类预热 6 次再取 40 次。performance.now 测量触发事件至读取详情与画布布局完毕的同步时间，按帧间隔进行。中位数取中间两样本平均，P95 取排序后第 38 项，单位毫秒。该值不含屏幕呈现或网络等待。以下为单次本机样本，后续用同一程序复测。

| 操作 | 中位数 | P95 | DOM 变化 |
| --- | ---: | ---: | --- |
| 入口与长消息切换 | 23.60 | 28.90 | 5237 → 5237 |
| 同名模型切换 | 19.35 | 28.30 | 5237 → 5237 |
| 交替滚轮缩放 | 3.40 | 4.40 | 5237 → 5237 |
| 编辑长消息 | 3.85 | 6.00 | 5239 → 5239 |

切换第一组时浏览器资源条目增加 1，其余三组无变化。消息控件未替换，光标仍在第 88 位且保有焦点。
