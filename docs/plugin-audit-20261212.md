# 插件与工作流审计及实施计划 · 2026-12-12

## 基线

原目录 codex/account-pages-full-width @ 3f62fdb，已修改 215，暂存 0，未跟踪 120。git ls-remote 与抓取后的 origin/main 一致，bcf2734494eda1b2f3611ff4114261a1fe12cda6，HEAD 落后 265。即使忽略未跟踪内容，server、workflow、构建脚本等仍与主线有差异。独立检出 .tmp/plugin-20261212 从 main 开始，不复制本机密钥、数据库或原目录 dist 中的 0.5.0 wheel。遵循会话 AGENTS.md 的浏览器约束，基线未追踪其他 AGENTS.md。隔离夹具使用 127.0.0.1 和独立临时数据。Python 3.11.15，Node 24.16，uv 锁文件全依赖环境 .qaenv。基线 build_console --check --check-budget 成功，gstack /browse 由 scripts/run_workflow_browser.py 启动本检出，agent、tool-runtime、tool-loading 3/3 通过，证据 .tmp/workflow-browser/run-xnnytq9i。未把原工作区服务当成本轮验收环境。

[官方文档记录](plugin-dify-20261212.md)。项目侧对照双语 README、插件系统设计、控制台及 API、analysis-composer、mode-isolation、professional-workflow、tool-loading-acceptance、此前两种模式验收及复测、优化路线和 12 月 11 日审计。以下“已验证”可为代码路径核实，运行结果单列。页面和行为以本次实测为准。

## 功能对照

|功能模块|Dify 实现机制|当前项目实现|实际差距|借鉴方案|优先级|
|---|---|---|---|---|---|
|插件声明|Manifest、Provider、Tools|静态 Registry、MCP 服务|用途分散，设计文档滞后|派生来源、用途、诊断|P2 已验证|
|凭据与权限|提供者凭据、授权|加密配置、只读/邮件、角色、个人安装|普通预检较完整，专业未锁发现记录|发起前复核快照和权限|P0 已验证|
|工作流工具|参数配置、结构化输出|整对象和 value，预测只读检查|字段映射不足|可选映射与输出，旧字段兼容|P1 已验证|
|Agent|策略循环与日志|固定、Function Calling、ReAct|预算、敏感数据和追溯不一致|复核调用和摘要|P0 已验证|
|触发器/知识|订阅、资源加载|定时、签名事件、私库|通用订阅和云盘超出当前需求|保留专用执行器|P3 待验证|
|发布与自定义|包、Endpoint|声明式 GitHub 导出和本机 OpenAPI 摘要|无第三方运行时|保留限制|P3 需要用户决策|

## 项目链路

|模块|实际入口|当前能力|已发现问题|代码证据|调整方案|
|---|---|---|---|---|---|
|静态插件|插件面板、GET /api/plugins|doctor、依赖、来源、导出|文档四类，实际五类十二项，通知无实现|plugins/{contract,registry,doctor,github,errors}.py、builtin|修正文档及清单校验，使用同一注册表|
|MCP|工具中心 → 测试与发现、授权|POST /api/mcp/{id}/test、tool-review，state 存发现签名|重名工具在记录时后者覆盖前者，调用取第一项|analysis_tools.record_discovery、mcp_layer.call|重复拒绝、权限复查|
|普通|输入区 → 本轮工具|GET /api/memory/tools、preview、freeze、require_current、任务活动|个人安装和主角色权限是不同状态|composer-controls、analysis-input、analysis_tools、orchestrator、desktop-records|保留省略继承、[] 禁用、显式选择；核验双身份|
|目录|工具中心、插件画布|搜索、标签、安装、删除、失败重读|工作流选项只列预测内置项，MCP 工具卡无加入入口|tools-center.js:585-705、plugin-board、desktop-interactions、desktop-settings|可组合筛选与真实跳转|
|专业|节点编辑、调试、运行、历史|GET /api/workflows/tools/mcp 只给绑定名称；执行前重读权限|无可编辑逐项参数，版本变化绑定未固定|server.py:441、workflow_values.py:1431、workflow.py:275、desktop-workbench、workflow-node-ui、workflow-canvas-ui、workflow-chat|增加 definitions、契约指纹、参数、下游值|
|模型与 Agent|两类 analysis 节点|模型能力、最大轮次、预算|顺序模式与动态脱敏不一致|workflow_agent.py:145,256、models、execution|统一复查与记录，禁止记录推理|
|业务|行情和预测模板|沪深日线、观测收益/回撤/均线/波动、预测历史与评价、图表和报告|计算和模板有分工，预测检查只写历史|finance_tools、workflow_stock、workflow_runtime、mcp_presets|复用已有计算，增加结果消费|
|自定义|本机 OpenAPI 导入|提取方法、路径与参数名，localStorage 摘要|无执行器、密钥托管或运行授权|tools-center.parseSchema、workflow_http|仅作资料；任意调用须另决策|

控制配置在 schemas.py、store.py 和 agent_service/config.py 等处，基线无 control/config.py。工作流保存图与版本，运行时再冻结绑定。旧历史回看与重新运行分别验收。通过真实页面检查已接通的入口，未实测按钮不推定正常。

## 节点矩阵（基线，直接执行与下游分开）

|插件或工具|普通|专业通用|专业预测|绑定节点或消费者|输入输出|权限要求|
|---|---|---|---|---|---|---|
|MCP 实例多工具|安装只读上下文|直接|上下文/Agent|tool、analysis、retrieval|对象 → 对象或事实|启用、只读、主角色；普通显式还需身份安装与复核|
|沪深日线|专家选用|直接|经资料|tool、analysis|代码 → 历史序列|工作区行情与适用授权|
|市场上下文、六项本地金融工具|可安装|无直绑|消费资料|普通分析、专家|标的/时点 → 观测与出处|当前身份和资料权限|
|预测检查、事实/序列盘点、归档、邮件预检|无|无|直接|tool|context → 检查结果|任务上下文；邮件预检不投递|
|行情源三项|看板|不任意绑定|不任意绑定|行情适配器|报价、K线|market.json 来源|
|私库|上下文|直接|直接|knowledge、knowledge-retrieval-v2（通用）|查询 → 片段与引用|身份、知识库、时间|
|模型|主角色、专家|直接|主角色|analysis、llm、classifier、extract（按配置）|文本/上下文 → 结果|模型能力与外发配置|
|图表、报告|报告链|消费文本|直接|chart、report、merge|分析与序列 → 图表和报告|注册且兼容，纯文本不是 HTML 选项|
|数据导出|CLI|无|无|dataset-export|快照 → CSV、JSONL、Parquet 或声明式格式|依赖、指定快照|
|交付|邮件策略|直接|直接|delivery|确认 → 回执|专用通道、白名单和授权|
|输入与业务资料|表单|输入、文件|输入、校验、归档|input、validation、forecast、trained_prediction、document|输入、文件、预测 → 结构值|模型范围、所有者|
|变换与控制|无|消费|有限条件边|branch、aggregate、assign、template、list、code、iteration、loop、human|上游 → 分支/映射/子图/人工恢复|显式引用、子图限额|
|外部读取|无任意执行|http|database|HTTP、SQLite|请求 → 受限结果|专用白名单或本地只读|
|触发/输出|独立任务|启动/消费|既定链路|schedule、integration、webhook、answer、output|事件 → 输入，结果 → 回复|订阅、签名、所有者|

## 实施清单及批次

|编号|问题|复现步骤|用户影响|根因|修改方案|验收标准|
|---|---|---|---|---|---|---|
|1 P0 已验证|重名与权限变化|发现同名工具，或发现中撤权|调用与批准对象不一致|字典覆盖，普通直接调用缺末端复查|统一拒绝重名、重新读取配置|零外调，错误可区分|
|1 P1 已验证|清单非法值异常|传非字符串依赖|类型异常逃逸|正则和集合先行|规范化失败语义|拒绝并返回插件错误|
|2 P2 已验证|目录筛选不全|找指定节点可用项|难辨安装、授权和来源|仅标签和搜索|组合筛选、重置和详情|窄屏键盘、身份切换、重试|
|3 P1 已验证|不能从 MCP 卡绑定或逐项输入|选择需多参数工具|需要先构造整对象|目录仅标签，工具仅 source|目标选择、动态参数、输出路径|调试、保存、整图、下游结果一致|
|3 P0 已验证|旧流程绑定更新|保存后改变端点或 Schema|新调用含义变化|运行才快照|新绑定固定版本，旧配置保留兼容|变更后拒绝并提示修复|
|4 P0 已验证|顺序结果原样传模型|工具返回敏感键|模型可能收到原值|两条路径处理不同|统一敏感字段过滤|模拟模型入参及日志无测试密钥|
|4 P1 待验证|预算及回执|给 Agent 限量多轮|一次调用可能重复扣减|多层 reserve 与 tool 包装|实测再改，明确调用与发现|上限、禁用、失败回执可核对|
|5 P1 已验证|预测检查结果消费不足|串联检查与下游|只能看记录|未传可用状态|状态分支与受控摘要，提供可运行本地工具|验证有值、无值、故障与权限恢复|
|6 P2 待验证|联合回归与发布前检查|双身份、旧流程及七档宽度|部署后回归|交叉路径多|独立夹具、全量 unittest、构建预算、Node、Ruff、wheel|逐项留证，不真实发送|
|P3 需要用户决策|通用外部执行|导入 OpenAPI 摘要|不可直接调用|缺凭据范围、请求审查和响应校验|可评估限定已配置 HTTP 操作、逐条审批、输出脱敏与审计|未授权不开放|

每批以独立源码、测试、构建结果复核。回退以该批文件差异为单位，保留历史数据。真实行情、外部模型、GitHub 订阅与正式投递依赖外部配置，不将夹具表述为实盘。

## 实施后复核 · 2026-12-13

以上保留编码前判断。第 4 批预算疑点已经通过顺序和多轮测试定位并复核，顺序工具一次调用与一次最终模型回答共计两次，发现和执行分开记账。第 6 批完成全量、增量、浏览器、资源和离线安装检查。目录实际检查 320、390、768、820、1024、1366、1600、1920 共八种宽度。跨模块补充了两项风险，分别为未完成草稿中的凭据和合成资料发布时间晚于整点预测截止时间，均有回归。详见[验收报告](plugin-acceptance-20261213.md)与[开发指南](plugin-development.md)。
