# 47 · 收盘风险监测与自选股复盘

**2026-12-19 补充**　[应用模板与触发](workbench-round2-workflows.md#研究与风控联合复核)增加双角色复核、缺口说明、模拟时槽和回调受理后的重启验证。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · debb11f、8b69fac、afd7fa8 · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

目录缺少可直接运行的收盘阈值判断和自选样本汇总。仅比较原始涨跌会造成日期不一致时误读。

workflow_templates.py 和 workflow-templates.js 为原目录增加 stock-close-alert 和 stock-watchlist。使用已启用的日线能力，无需模型，不自动投递。可复制后独立修改。

## 本机验证

test_workflow_library 10 项、test_workflow_research 14 项通过。浏览器验证模板依赖与副本，另验调度 82757f25a66847a28d537f132458bd6f 和本地 webhook 6b314be5c89c47aeb88a993ab17d8418。新模板的执行器验证使用合成收盘记录。

浏览器回执和截图位于 `.tmp/workflow-browser/run-23bqy8es/library/`，可查看 result.json 和 watchlist-1366x768.png、watchlist-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case library` 可复测相关界面。

## 使用参数

- 收盘波动风险监测输入证券代码和 2、3、5 或 10 的百分比阈值。用最近两个可用历史收盘值比较涨跌幅绝对值，含等于。100 到 95 达到 5%，到 95.001 未达到。无足够行情时返回「无法判断」。结果保留日期、数值与来源，可能跨越停牌或缺失日期。
- 三只自选股收盘复盘输入 first、second、third，例如 600519.SH、000001.SZ、600000.SH。查看每只的两个收盘点及来源。代码重复、日期错位、复权口径未知或不同、数据缺失时不在报告中汇总家数。9、10、11 分别对照前收 10 时，汇总为上涨、下跌、持平各一只。列表不代表市场整体，未写入个人自选设置。

|需求场景|可复核的现状|待补|
|---|---|---|
|快速研究|stock-market-snapshot 查收盘及走势图|更多市场|
|深度研究|stock-research，研究、证据和人工补充|跨数据源口径|
|多股对比|速览附加对照证券或 watchlist 并列三只|任意长度篮子|
|行业研究|[同业营收比较](workbench-47-industry.md)按所给分类、期间和口径计算中位数|自动获取并核验成分、扩展财务指标|
|每日市场复盘|[清单覆盖与涨跌分布](workbench-47-daily.md)，核对两日行情并逐行保留来源|自动获取成分、交易日历和行情|
|自选跟踪|三只代码单次复盘，另有[普通模式个人清单](workbench-48-watchlist.md)|跨模式显式导入与变更历史|
|风险监测|相邻收盘阈值|长期回测与持续监测|
|完整预测|stock-prediction-analysis 复核及模拟投递|真实数据环境|
|财务报告|stock-filing-review 研读合成材料|多期报表比对|
|多 Agent|三个并发子任务与有序汇总|独立模板与工具权限|

## 限制和下一步

仅为单次检查，未创建常驻提醒。行业研究已补充独立样本模板。每日市场复盘已支持指定样本。全市场覆盖仍待核实，多角色研究仍需独立模板。
