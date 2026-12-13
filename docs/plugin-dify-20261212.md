# Dify 文档逐篇对照 · 2026-12-12

使用 gstack /browse 访问[指南入口](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs)，实际跳到速查表。展开按插件类型、完整示例、类型规范、高级开发和发布目录。下列链接对应读取到的中文页面，含代码、配置和限制。工作流页面使用实际的 cloud 路径。中文站标注自动翻译，以下为本项目的适配判断。缓存仅用于此次审阅，不分发官方原文。

|文档名称|官方链接|核心机制|关键配置|当前项目对应模块|可借鉴内容|实施建议与状态|
|---|---|---|---|---|---|---|
|速查表|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/cheatsheet)|CLI 初始化、开发进程、打包|3.12、plugin init/package、标签|pyproject、registry|标注来源和版本|完善现有清单，沿用项目 Python 3.11+|
|工具插件|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/tool-plugin)|一个提供者声明多个工具，各自校验输入和输出|identity、tools、form/llm、credentials|analysis_tools、mcp_layer|区分表单固定参数与模型推断|本轮增加逐参数编辑和输出声明|
|Tool OAuth|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/tool-oauth)|管理员注册客户端，用户回调换取访问与刷新令牌|redirect_uri、client_id、expires_at、最低版本 1.7.1|store、MCP 配置|刷新失败时要求重新授权|需要决策，现有 Bearer 不具备 OAuth 撤销与用户级回调|
|模型供应商|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/creating-new-model-provider)|提供者验证凭据，模型转换请求、响应、异常|predefined/customizable、features、stream|models、model_catalog|选择模型前检查能力|完善多轮调用检查，不新增远端模型|
|Agent 策略|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/agent-strategy-plugin)|LLM 生成参数、调工具、回传结果再判断终止|model-selector、array[tools]、query、max_iterations、父子日志|workflow_agent|分清允许列表及实际调用|完善脱敏回执与预算|
|数据源|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/datasource-plugin)|网页、在线文档或云盘经枚举、内容读取进入知识管道|page_id、workspace_id、output_schema、文件 MIME|private_knowledge、finance_context|保留来源和时间|复用现有引用，不新增云盘授权|
|触发器|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/trigger-plugin)|构造、续订、删除订阅，分发并过滤事件|API Key/OAuth、事件参数、output_schema、最低 1.10|workflow_github、workflow_webhook|重放与事件映射|已有专用入口，重测|
|Endpoint|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/endpoint)|组级设置与请求处理分离，原示例已移除|settings、path、method、secret-input|server、workflow_http|限定入口与参数|公开新服务需决策|
|Flomo|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/develop-flomo-plugin)|凭据校验与写入动作分离，返回状态|api_url、content、异常分支|mail_core、MCP|验证和真实发送分离|本轮只模拟投递|
|Slack Bot|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/develop-a-slack-bot-plugin)|接收订阅、调用应用、关联会话并回复|app-selector、Bot Token、POST|workflow_chat、webhook|按会话及事件追溯|外部账号需决策|
|Markdown 导出器|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/develop-md-exporter)|同提供者的 Word 和 PDF 工具独立产出文件|markdown_text、document_name、blob、mime_type|plugins/builtin、reporting|产物与摘要分离|已有导出，未引入新的转换器|
|多模态工具|[原文](https://docs.dify.ai/zh/develop-plugin/dev-guides-and-walkthroughs/develop-multimodal-data-processing-tool)|会话上传图片，再组织分段及文件对象|files、output_schema、父子块|workflow_llm、document_formats|文件引用保留范围|沿用既有文件权限，禁止任意路径|
|选择类型|[原文](https://docs.dify.ai/zh/develop-plugin/getting-started/choose-plugin-type)|按调用发起方选择扩展|插件类型、模板|contract|区分服务与插件|已核实静态边界|
|通用规范|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/general-specifications)|声明和实现分离|ProviderConfig、selector|contract、schemas|验证声明|完善类型失败提示|
|Manifest|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/plugin-info-by-manifest)|身份、资源、扩展和运行器声明|version、plugins、permission、privacy|registry、doctor|区分接口与实现版本|本轮派生来源、用途、依赖状态|
|工具返回|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/tool)|显示消息与可引用变量分开|text/json/files、output_schema、create_variable_message|workflow_values|声明后仍需实际赋值|本轮增加字段选择|
|远程调试|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/remote-debug-a-plugin)|工作区授权后通过调试服务接入|URL、Key、.env|browser_console_fixture|隔离调试环境|远程服务不适用|
|日志|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/plugin-logging)|标准日志处理器|plugin_logger_handler|execution|结构化事件|完善字段脱敏|
|持久化存储|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/persistent-storage-kv)|同工作区跨轮次读写|session.storage、键、配额|store.state|按身份分区|复用现有表|
|模型设计规则|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/model-designing-rules)|模型参数模板及可选能力|parameter_rules、max_tokens|model_catalog|模型限制明示|已有，回归|
|模型 API|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/plugin-types/model-schema)|模型输入输出及用量接口|LLMResultChunk、usage、错误映射|models|区分流式与汇总|复用真实响应|
|反向调用|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/reverse-invocation)|插件请求宿主能力|App/Model/Tool/Node|orchestrator|授权从宿主派生|不开放任意回调|
|调用应用|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/reverse-invocation-app)|分别调用对话和流程|session.app、inputs|workflow_chat|会话隔离|保留原入口|
|调用模型|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/reverse-invocation-model)|模型调用与摘要|session.model、prompt_messages|models|集中预算|完善多轮检查|
|调用工具|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/reverse-invocation-tool)|内置、工作流、自定义分别路由|provider、tool、parameters|workflow_tools|按明确标识调用|本轮锁定绑定|
|调用节点|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/reverse-invocation-node)|参数提取、问题分类返回具名输出|NodeResponse.outputs|workflow_values|声明允许输出|不扩展通用执行权限|
|Bundle|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/bundle)|封装插件组合|difybndl|工作流模板|声明依赖|外部包执行不适用|
|自定义模型|[原文](https://docs.dify.ai/zh/develop-plugin/features-and-specs/advanced-development/customizable-model)|动态参数和估算输入量|validate_credentials、get_num_tokens|models|估算区别于实际|保留现有费用口径|
|发布概览|[原文](https://docs.dify.ai/zh/develop-plugin/publishing/marketplace-listing/release-overview)|市场、GitHub、本地分发|版本和隐私要求|plugins/github|标明来源|本轮不发布|
|本地文件发布|[原文](https://docs.dify.ai/zh/develop-plugin/publishing/marketplace-listing/release-by-file)|打包并校验签名|difypkg|github、registry|信任边界|运行外部包需决策|
|工具节点|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/tools)|在画布选择动作和凭据|凭据引用、参数|workflow-node-ui|选择与执行分离|本轮新增表单|
|Agent 节点|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/agent)|经典策略及新版独立 Agent 输出和路由|策略、上限、输出|workflow_agent|限制工具集合|增强经典链路，新沙箱不适用|
|LLM 节点|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/llm)|上下文、结构化输出、视觉和失败策略|模型、提示词、重试|workflow_llm|按模型检查输入|已有，回归|
|用户输入|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/user-input)|声明用户输入与文件|文件列表、结构化字段|workflow_values|显式类型|保留已有输入|
|变量赋值|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/variable-assigner)|会话状态跨轮写入|覆盖、设置、清除|workflow_chat|约束作用域|已有，回归|
|变量聚合|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/variable-aggregator)|互斥分支同类值汇聚|组、变量类型|workflow_branch|缺失值区别于空值|本轮验证映射|
|文档提取|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/doc-extractor)|文件转文本或文本列表|单文件、数组|document_formats|文件大小与模型窗口|保留文件契约|
|知识检索|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/knowledge-retrieval)|检索结果作为下游上下文|查询、result、引用|workflow_knowledge|保留证据|已有，回归|
|触发器概览|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/overview)|多种启动源与日志|发布、测试监听|workflow.TRIGGERS|标明触发来源|已有，回归|
|定时|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/schedule-trigger)|时间驱动|时区、Cron|workflow|显式时区|仅沿用现有周期|
|集成|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/plugin-trigger)|授权、订阅和事件选择|订阅、过滤条件|workflow_github|区分监听和发布|保留 GitHub 范围|
|Webhook|[原文](https://docs.dify.ai/zh/cloud/use-dify/nodes/trigger/webhook-trigger)|请求内容映射为输入|Headers、Body、响应|workflow_webhook|验签、重放保护|不新增公网入口|
|异常处理|[原文](https://docs.dify.ai/zh/cloud/use-dify/build/predefined-error-handling-logic)|默认值与失败分支|error_type、error_message|workflow_runtime|区分可恢复故障和硬限制|权限与预算不得通过降级绕过|
|变量检查|[原文](https://docs.dify.ai/zh/cloud/use-dify/debug/variable-inspect)|查看、测试修改和重置|节点缓存值|单节点调试|区分调试和持久化|本轮验证测试输入|

采用机制层的提供者分组、参数和可消费输出。数据结构仅复用 MCP 的 JSON Schema 子集，不能直接读取 Dify YAML。执行 Dify 包还需要独立运行时、签名、资源隔离和凭据代理，未授权引入。
