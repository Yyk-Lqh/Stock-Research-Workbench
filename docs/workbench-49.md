# 49 · 界面与移动端回归

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 033deab、f57cc61 · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

原十种视口没有覆盖 1280×720 和 430×932，单看宽度也无法证明返回按钮可用。

scripts/run_workflow_browser.py 保留原尺寸并增加两个断点。测试返回按钮和证券代码入口的命中，浏览器脚本检查滚动、焦点与草稿。无新增 API。

## 本机验证

8 个页面状态与 7 个预测流程状态各验 12 个尺寸，180 份布局记录均可见、页面横向溢出为零。theme-gallery 验证 18 个主题选项，另验窄屏 320、390 输入和模型设置窗口。

浏览器回执和截图位于 `.tmp/workflow-browser/run-d4mp3nf_/viewports/`，可查看 result.json 和 analysis-1366x768.png、analysis-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case viewports` 可复测相关界面。

## 限制和下一步

仅模拟视口。还需手持设备、软键盘、屏幕阅读器、高缩放与全部弹窗的主题组合检查。
