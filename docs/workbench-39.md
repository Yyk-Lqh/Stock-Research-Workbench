# 39 · 专业画布多选与定位

**2026-12-19 补充**　修复保存后旧目录覆盖新卡片的问题。草稿连线修正后可从画布和对话运行同一版本，参见[专业工作流验收](workbench-round2-workflows.md)。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 59a1f45 · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

框选多个节点后拖动或删除，编辑动作仍按单节点处理。

desktop-workbench.js、workflow-canvas-ui.js、workflow-chat.js 按选择集移动或删除，保护入口，撤销时恢复草稿。补充排布、按名称或 ID 查找和定位。无服务端接口变动。

## 本机验证

CJS 画布脚本与浏览器验证移动、删除、撤销恢复两份草稿、入口保护、排布及查找。另验 migration 和 upgrade。

浏览器回执和截图位于 `.tmp/workflow-browser/run-v9kprslw/canvas-actions/`，可查看 result.json 和 find-node-1366x768.png、find-node-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case canvas-actions` 可复测相关界面。

## 限制和下一步

继续验证跨窗口粘贴、分组、缩略导航和完整键盘操作，避免覆盖旧草稿。
