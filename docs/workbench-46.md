# 46 · 知识库的历史可用日期

**2026-12-19 补充**　[资料时点与记忆](workbench-round2-workflows.md#角色证据和资料时点)补充行级时间、撤销、历史版本及模型调用期间的权限复核。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 461016a · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

最新进展见[资料时点、预测与引用复核](workbench-46-cutoff.md)。20 组业务演练通过。下文保留上一轮实现与当时的限制。

## 本轮范围

只有发布日期的资料在同一天可能晚于预测，使用当天检索无法区分先后。

workflow_tools.knowledge_day、orchestrator.py 和 workflow_runtime.py 对带评价定义的请求取指定时区前一日。专业历史评价无定义时用 UTC 前一日。普通非历史用途保持原日期。检索界面与 API 无变化。

## 本机验证

test_a2a_knowledge 7 项及 test_forecast_tasks 28 项通过。多库选择、模型上下文及引用定位见浏览器回执，身份、工作区和模式隔离另见 test_mode_isolation 11 项。

浏览器回执和截图位于 `.tmp/workflow-browser/run-e69ujvw4/knowledge-multi/`，可查看 result.json 和 citation-document.png。本阶段没有单独的手机截图，通用界面移动端覆盖见[第 49 阶段](workbench-49.md)。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case knowledge-multi` 可复测相关界面。

## 限制和下一步

这是保守选择，同日早于预测的文档也会被排除。下一步保存精确发布时间和时区，验证资料撤销、失效与长期记忆索引一致性。
