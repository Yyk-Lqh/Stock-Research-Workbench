# 42 · 插件升级和引用关系

**2026-12-19 补充**　新增[开发者演练](workbench-plugins-guide.md)和[导出可靠性验证](workbench-round2-workflows.md#工具从发现到运行)，覆盖版本切换、按身份授权和写入期间撤权。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 5784eba · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

续验见[插件升级、人工确认恢复和回退](workbench-42-compatibility.md)。本轮 19 组业务演练、6 个浏览器场景和离线安装通过，以下保留此前验收范围。

## 本轮范围

更新工具声明时，单看服务启用开关会漏掉角色和已保存工作流中的旧绑定。

复用第 41 阶段服务详情和既有更新预检。补充[插件开发说明](plugin-development.md)，列出发现、复核、配置、授权与回退顺序。没有新增第三方代码执行入口。

## 本机验证

local-plugin 和 plugin-details 两个场景通过。本地声明安装、预览及契约变化分别取证，后者另有 390×844 的 contract-rebind 截图。

浏览器回执和截图位于 `.tmp/workflow-browser/run-nvaku9j8/local-plugin/`，可查看 result.json 和 installed.png。本阶段没有单独的手机截图，通用界面移动端覆盖见[第 49 阶段](workbench-49.md)。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case local-plugin` 可复测相关界面。

## 限制和下一步

行情、财务、研究、MCP、模型、图表、报告、工作流节点、导出这九类仍需逐类验证兼容升级。内置适配器和本地导出声明有不同权限边界，不支持任意第三方包。
