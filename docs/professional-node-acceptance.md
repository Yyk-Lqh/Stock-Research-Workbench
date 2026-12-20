# 专业工作流节点专项验收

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
