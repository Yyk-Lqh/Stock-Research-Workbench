# 41 · MCP 逐项授权与故障定位

**2026-12-19 补充**　[发现和授权](workbench-round2-workflows.md#工具从发现到运行)增加派发前和返回后两次检查，撤销授权后不再把在途结果交给后续节点。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 5784eba · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

同一服务授权两项工具后撤销其中一项，服务级角色列表无法定位具体影响。

plugin_impact.py 在原详情的 tools 中逐项追加 roles、reviewed、blocked。plugin-details.js 按工具显示复核、命名限制及主 Agent 引用，并汇总最多 5 条已结束调用。未发起自动发现或授权。

## 本机验证

test_plugin_impact 6 项和 test_workflow_tool_contract 10 项通过。变更契约、重绑、撤销、保留待提交设置、重新校验已覆盖。重绑任务 42980d65191a4df9b3fb0c95ce146b2d。

浏览器回执和截图位于 `.tmp/workflow-browser/run-51uo33td/plugin-details/`，可查看 result.json 和 contract-drift-1366x768.png、contract-drift-390x844.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case plugin-details` 可复测相关界面。

## 限制和下一步

本地复核结果不代表在线状态。后续扩展不同服务的故障分类，并验证服务重启中的撤权。
