# 股票研究工作台开发路线与能力矩阵

2026-12-15 · 本地分支 `codex/workbench-phase37` · [验收与后续交接](development-handoff.md)

## 37–52 实施顺序与验收矩阵

2026-12-15 起开发目录为 .tmp/workbench-37，分支 codex/workbench-phase37，基线 9be3259。下表为启动审计与计划，验收结论见[交接](development-handoff.md)。前轮结果仅作参照。

|阶段及优先级|现有入口及缺口|依赖、实施与通过条件|
|---|---|---|
|37 P1 执行链|workflow_revision_runs 可读邻居，时间线限单节点|在执行器记录实际入边，跨节点从同一任务重新鉴权。跳过不误报，返回保留尝试与滚动|
|38 P1 调试|有按版本运行的路径覆盖，缺全局顺序|复用 37 投影，按事件顺序列耗时、错误、调用与未知量，比较两次运行并脱敏导出|
|39 P1 画布|框选后编辑仍针对单节点|批量移动删除、撤销、保护入口与草稿，验鼠标及键盘|
|40 P0 自定义工具|规范可解析，固定示例不访问 HTTP|独立回环许可与 GET 校验，重定向、超限、旧契约均拒绝|
|41 P0 MCP|已有发现、工具绑定、角色授权|接续 40，按服务与工具复测撤权、引用、更新及恢复|
|42 P1 插件|已有清单、预检与回退，声明安装限导出|依赖 41，逐类核对九种扩展的依赖、契约和停用，不加载未知代码|
|43 P1 多角色|Agent 策略与子任务已分开实现|以受控模型验证并发、去重、共享预算和中途撤权取消|
|44 P0 行情|已有行情缓存和本机样本|核对来源、时间、复权、缺失和降级，不把缓存或样本当实时|
|45 P0 预测|已有预测模板和复盘|依据 44 明确事前截止、基准和样本外误差，审批后仅模拟投递|
|46 P0 知识|已有私有检索、索引和记忆|联测 45，未来资料与其他身份的引用均不可进入结果|
|47 P1 模板|已有可复制目录及触发器|逐个验证快速、深度、对比、行业、复盘、自选、风险、预测、财报和多角色模板，检查重复调度|
|48 P1 普通模式|已有基础工作台与工具目录|从查询至报告复盘，直接访问专业接口也须拒绝|
|49 P2 界面|有多尺寸脚本，新增入口待覆盖|10 个视口检查交互、焦点、深浅主题与溢出，保留截图|
|50 P2 性能|已有六万事件和千工具样本|加大归档、测中位数与 P95，复核并发写和关闭恢复|
|51 P1 联验|已有八组业务脚本|补 GET、跨节点、取消及多角色真实执行回执，逐项记录十条路径|
|52 P0 发布前|已有 CI、离线包和卫生检查|双版本全量、构建、旧数据与隔离恢复、文档及变更清单，无远端写入|

## 本轮增量研究

2026-12-15 11:16（上海），用 gstack /browse 访问以下官方页面。其余能力沿用下方逐项审计，未经本轮复测的条目不作新结论。

- [Dify 运行历史](https://docs.dify.ai/zh/cloud/use-dify/debug/history-and-logs)以顺序、耗时和数据流追踪复杂路径。本项目已有终态事件，增加同任务的入边和调用证据，避免仅按图推测执行。
- [Dify 变量检查器](https://docs.dify.ai/zh/cloud/use-dify/debug/variable-inspect)支持调试时编辑缓存。历史窗口保持只读，只展示来源、解析状态和类型，不返回变量内容。
- [n8n 单流程执行](https://docs.n8n.io/build/understand-workflows/understand-executions/view-executions-for-a-single-workflow)区分执行历史与版本历史，并限制凭据关联数据可见性。沿用保存版本和身份联合查询，删除后拒绝重新读取。

## 下一步实施顺序 · 从 a8c73f5 继续

|优先级|工作|验收条件|
|---|---|---|
|P0|补查结果返回时复核，同一轮分离主任务与子角色的读取范围|工具发现期间及返回前撤权均阻断。取消、超时、复核变化不向模型传递结果|
|P0|从本机通用分析接入单轮角色分工|只接受已安装、已复核、主 Agent 和本机角色共同授权的只读 MCP。每个角色最多指定一项，绑定不可重复。旧任务和对外 A2A 不继承|
|P1|补齐并发工具到报告的证据|两个角色同时读取，分别检验独立事实、共享限额、重复引用、冲突、部分失败、取消、模型切换和合并。用回环服务核对调用次数与历史|
|P1|设置页、对话栏和运行回执|明确本轮授权，换身份或会话不沿用。桌面和窄屏检查真实流程，旧版审批和工具回归|
|P1|后续补齐主备调用恢复到成文报告|核对异常分支、最终报告引用、恢复后不重复请求，回看原始历史|

以上五项已在隔离环境完成[追加验收](workbench-43-role-tools.md)。后续优先覆盖角色独立限时与取消、插件兼容性以及精确发布时间。

## 本轮进度与优先事项

37 的十四类回归与 38 的同版本运行调试均有本机证据。39 至 48 分项交付，49 至 52 为专项验证。各项结果及剩余工作见[阶段报告索引](README.md)与[交接问题表](development-handoff.md)。优先继续验证高并发取消、历史资料发布时间及备份恢复，再扩展插件类型、行业模板和普通首页。尚未开放外部授权或发布。

## 前轮阶段计划与状态

按权限和数据正确性优先处理。P0 表示运行安全或数据准确性，P1 表示主要使用路径，P2 表示扩展和体验优化。状态只针对左侧列出的范围。

| 阶段 | 本轮可核实结果 | 继续实施及通过条件 |
|---|---|---|
|15 合并审计|已验证合并树、安装资源、回归及旧版本兼容，修复行尾、测试隔离与连接队列|下一次集成前对比最新 main，重复打包及两版 Python 回归|
|16 预测|已验证 13 节点副本、历史查询、误差、审批、模拟投递和恢复|已加入结构化周期、日历和基准表单。[已支持口径预检与字段定位](workbench-27.md)，[已验证日历导入与时区摘要](workbench-28.md)，真实交易日仍需自行核实|
|17 工具中心|已验证目录排序、记录筛选、身份切换和历史跳转|[已增加可核实的数量摘要](workbench-26.md)。[已验证并发历史读取和未提交事务隔离](workbench-28.md)，下一步复测更大归档|
|18 插件|已验证本地导出声明、同源更新模拟、启停与单步回退|[已检查单个 MCP 工具的明确引用](workbench-26.md)。[已区分保存版、画布及未提交参数](workbench-27.md)，[已对照契约指纹并定位](workbench-28.md)，[已验证原工具重新绑定](workbench-29.md)，[已对照保存版和当前声明的顶层字段](workbench-30.md)，[已支持跨页选择两个历史版本](workbench-31.md)，[已标记下游引用、路径及字段变化](workbench-32.md)，[已支持目标版本路径切换及节点定位](workbench-33.md)|
|19 画布|已验证两种参数结构的映射、调试、追踪和替换|对数组缺失策略、批量选中、重做、快捷键逐项验收，保留旧图与草稿|
|20 Agent|已验证现有多工具协作、轮次、选择策略和顺序|多 Agent 并发取消时检验共享预算和引用去重，交叉验证模型配置与角色授权|
|21 MCP 与 OpenAPI|已验证本机规范、stdio 调用、回环 HTTP、撤权和契约变化|真实外部服务待环境验证。优先做受控 HTTP 只读绑定，逐个拦截越权目标、重定向、超时和大响应|
|22 可观测性|已验证按任务定位、同节点对比、脱敏参数、重试与降级|已在[目标版本路径](workbench-33.md)上增加[同版本运行对照](workbench-34.md)，区分静态可达、节点状态和显式参数读取。[已从工具详情只读定位到历史节点](workbench-35.md)。[已对照同一节点的尝试、分流与恢复](workbench-36.md)，下一步沿异常出口检查实际执行的备用节点及其调用|
|23 性能|已分离主题图层，完成同机六轮对照测量|[已完成 6 万事件与千工具验收](workbench-26.md)。[已测并发查询和数据库重开](workbench-27.md)，继续测试并发读写及备份|
|24 UI|已完成十个尺寸的十三个页面或弹窗状态，另有专项浏览器场景|补齐详情页逐断点、浏览器缩放、键盘全流程及主题组合。长文档可滚动、主操作可达|
|25 联合验收|八类场景使用真实本机执行器和合成输入，保存请求及回执|持续纳入变更后的回归，按接口授权范围再验证真实数据源。生产邮件、部署、推送与合并需另行授权|

## Dify 官方文档与项目取舍

沿用[前次逐篇研究](plugin-dify-20261212.md)与[插件审计](plugin-audit-20261212.md)。本轮用 gstack /browse 复核下表链接涉及的插件、工具授权、节点和调试文档。工具授权采用自托管版文档，云版同名路径检查时为 404。表内实施方案是本项目的工程选择。已有能力包含上一轮成果。

| Dify 能力 | 项目现状 | 已完成程度 | 存在问题 | 实施方案 | 优先级 | 验收方法 |
|---|---|---|---|---|---|---|
|[插件系统](https://docs.dify.ai/zh/cloud/use-dify/workspace/plugins)|注册表、声明导入、诊断、启停|受限可用|本地导入限导出器|保持清单白名单及内置解释器|P0|拒绝未知字段并验证停用后无法导出|
|[工具提供者与工具](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/tool-plugin)|MCP 服务与 binding 分离|已验证|部分工具无可运行样例|为契约提供合成示例|P1|发现、复核、撤权和替换|
|[Agent 策略](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/agent-strategy-plugin)|固定顺序、函数调用、ReAct|内置已验证|不支持第三方策略执行|复用预算、角色及轮次事件|P1|查看实际轮次并阻止越权工具|
|[模型提供者](https://docs.dify.ai/zh/cloud/use-dify/workspace/model-providers)|模型目录、修订号和能力检查|已有|外部提供者差异|依[提供者扩展](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/creating-new-model-provider)分离配置与适配器|P1|换版后拒绝旧测试回执|
|[MCP](https://docs.dify.ai/zh/cloud/use-dify/workspace/tools)|HTTP、stdio、发现、复核|本地已验证|外部状态依赖服务|按服务和工具分别复核|P0|契约漂移后阻止旧图运行|
|[自定义工具与 OpenAPI](https://docs.dify.ai/zh/cloud/use-dify/workspace/tools)|浏览器摘要和后端固定示例|部分|无通用 Body 或鉴权|先固定规范摘要及只读 GET|P0|JSON 与 YAML 等价，文件变化阻断|
|[Workflow](https://docs.dify.ai/zh/cloud/use-dify/build/workflow-chatflow)|版本化图、模板和触发器|已验证|模板输入契约不同|复制后独立保存|P1|原模板不变，副本可执行|
|[Chatflow](https://docs.dify.ai/zh/cloud/use-dify/build/workflow-chatflow)|工作流对话、会话历史|已有|模式切换易混淆|绑定当前身份、模式和对话|P0|跨模式读取被拒绝|
|[变量赋值](https://docs.dify.ai/zh/cloud/use-dify/nodes/variable-assigner)|会话变量、路径、模板|已有|旧配置结构不同|双结构分别校验|P0|空值、数组越界和旧草稿|
|[工具节点](https://docs.dify.ai/zh/cloud/use-dify/nodes/tools)|字段映射、预览、输出投影|已验证|缺失策略有差异|参数追踪只保留类型和来源|P0|调试及重跑都按当前权限|
|[Agent 节点](https://docs.dify.ai/zh/cloud/use-dify/nodes/agent)|授权子集、循环预算、观察结果|已验证|多角色协同覆盖有限|在调用前后核对角色授权|P0|撤权后阻断下一轮|
|[知识检索](https://docs.dify.ai/zh/cloud/use-dify/nodes/knowledge-retrieval)|资料筛选、引用和片段|已验证|外部索引依赖用户配置|保留本机检索路径|P0|研究报告引用合成公告，跨工作区不可读|
|[代码节点](https://docs.dify.ai/zh/cloud/use-dify/nodes/code)|受限程序和输出约束|已有|非任意包环境|保持受限运行与超时|P0|代码模板、错误分支和执行预算|
|[条件分支](https://docs.dify.ai/zh/cloud/use-dify/nodes/ifelse)|条件端口、独占出口|已有|未走分支变量不可用|关联条件与输出来源|P1|未命中分支不调用工具|
|[变量聚合](https://docs.dify.ai/zh/cloud/use-dify/nodes/variable-aggregator)|合并上游证据|已有|来源类型不统一|按端口和引用校验|P1|混合类型与跳过分支|
|[参数提取](https://docs.dify.ai/zh/cloud/use-dify/nodes/parameter-extractor)|结构化提取与失败处理|已有|模型能力不同|提取后核实字段类型和必填项|P1|错误输入不得填造数值|
|[迭代](https://docs.dify.ai/zh/cloud/use-dify/nodes/iteration)|列表和子图执行|已有|大输入压力待测|约束迭代次数与总调用|P2|空数组、部分失败和中止|
|[循环](https://docs.dify.ai/zh/cloud/use-dify/nodes/loop)|重复节点与停止条件|已有|跨轮次耗时定位|追加循环摘要|P2|验证最大轮次与提前停止|
|[人工介入](https://docs.dify.ai/zh/cloud/use-dify/nodes/human-input)|普通检查点及预测复核|已验证|退回后需新开运行|保留原稿并按响应恢复|P0|超时、撤权、重启、重复确认|
|[错误处理与重试](https://docs.dify.ai/zh/cloud/use-dify/build/predefined-error-handling-logic)|只读重试、分支、备用及人工补充|已验证|两种配置项不同|区分可恢复异常与权限错误|P0|主工具两次、备用一次、恢复无重复|
|[历史记录](https://docs.dify.ai/zh/cloud/use-dify/debug/history-and-logs)、[变量检查](https://docs.dify.ai/zh/cloud/use-dify/debug/variable-inspect)、[单步调试](https://docs.dify.ai/zh/cloud/use-dify/debug/step-run)|任务事件、回放和同节点比较|部分|跨流程对比有限|按版本与任务关联摘要|P1|只读回看不生成调用|
|[工具授权](https://docs.dify.ai/zh/self-host/use-dify/nodes/tool-node-authorization)|工作区、角色、复核和本轮选择|已验证|不同层次容易混同|界面逐层解释未授权原因|P0|安装不自动授权，恢复时复查|
|[升级与依赖](https://docs.dify.ai/zh/cloud/use-dify/workspace/plugins)|来源固定、指纹、引用检查和单步回退|部分|无跨插件依赖求解|更新前核实快照和候选清单|P0|预检后变动阻断，回退保留停用状态|
