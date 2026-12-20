# 专业工作流节点专项验收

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
