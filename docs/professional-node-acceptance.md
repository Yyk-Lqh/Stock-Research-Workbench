# 专业工作流节点专项验收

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
