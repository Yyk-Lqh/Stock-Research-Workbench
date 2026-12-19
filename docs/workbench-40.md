# 40 · 本机 OpenAPI 只读工具

**2026-12-19 补充**　[工具开发与复核](workbench-round2-workflows.md#工具从发现到运行)补充必填输入、标量类型、枚举范围及输出映射的检查。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 4088f61、f6fbd7a · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

导入文件后更改请求参数，固定样例无法确认查询是否到达本机服务。

src/mcp_server/openapi_mock.py 校验端口、请求和响应，mcp_presets.py、mcp_layer.py、store.py 绑定许可与摘要。index.html 和 openapi-mock.js 增加 GET 选项。POST /api/mcp/presets/openapi-mock 增加 local_get。

## 本机验证

test_openapi_get 4 项和 test_openapi_mock 7 项通过。固定示例与专用 HTTP 服务分别返回 12.5 和 19.75。工作流及 Agent 任务 e1fa4b3ace56459fa5668e85e20642b0、4306ca7eb7c74a2dbb73808e1ff8f036。复测拒绝重定向、超时、过大响应、错类型、改端口和撤权。

浏览器回执和截图位于 `.tmp/workflow-browser/run-v9kprslw/openapi-mock/`，可查看 result.json 和 local-get-1366x768.png、local-get-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case openapi-mock` 可复测相关界面。

## 限制和下一步

见[使用说明](openapi-1214.md)。只用于专用本机端口，外部服务、凭据与写请求未启用，需另行授权。
