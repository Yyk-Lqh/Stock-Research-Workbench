# 43 · 受限多角色并发

**2026-12-19 补充**　[角色费用与证据](workbench-round2-workflows.md#角色证据和资料时点)记录独立费用上限、补查、共享引用和冲突处理。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · f3938cb · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

同时安排预测、风险、建议任务时，串行执行会等待前一角色，协作调用还会覆盖子任务关联信息。

orchestrator.py 并发执行三个既有角色，保留父子任务关系和共享预算，按计划顺序汇总、去重证据。取消后等待子任务退出，禁止继续合并。沿用原任务接口和进度界面。

## 本机验证

test_control.OrchestrationTests 23 项通过。13-roles.json 和 14-cancel-roles.json 分别记录主任务及三个子任务。前者含子任务 72d69211bdb148cbb6020faa6415b16f，后者含 a2a87447bc1b495d92fe958c0ef79ddc。浏览器仅验证现有 Agent 路径。

浏览器回执和截图位于 `.tmp/workflow-browser/run-ub_0haka/prediction-agent/`，可查看 result.json 和 runtime.png。本阶段没有单独的手机截图，通用界面移动端覆盖见[第 49 阶段](workbench-49.md)。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case prediction-agent` 可复测相关界面。

## 限制和下一步

首轮只验证角色并发。后续已加入三种本机角色的独立授权、并发只读补查、撤权与引用复核，详见[追加验收](workbench-43-role-tools.md)。[角色执行限额续作](workbench-43-role-limits.md)已加入独立调用上限和超时。八种独立角色及自定义迭代策略仍待实施。
