# 45 · 预测、历史评价与审批

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · 7b7f6b3、461016a · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

预测后才完成的归档或事实可能进入过去评价。预测和基准误差的分母不一致会影响比较。

finance_tools.py、workflow_database.py、workflow_runtime.py、workflow_tools.py 在读取时比较实际时刻，限制归档身份、模式和合成标志。按可比样本计算基准及预测 RMSE，单列方向样本。沿用历史表现工具和审批页面。

## 本机验证

test_prediction_analysis 9 项、test_forecast_tasks 28 项通过。任务 f1daa25f483f4e329ea471ffa13ed198 检查日历、口径修正和审批。独立业务演练 3f1f44d50a7d477daf69284a7b878fe9 验证重启、复盘和一次模拟交付。

浏览器回执和截图位于 `.tmp/workflow-browser/run-d4mp3nf_/prediction-analysis/`，可查看 result.json 和 approval-1366x768.png、approval-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case prediction-analysis` 可复测相关界面。

## 限制和下一步

没有用真实收益验证预测效果。仍需多市场交易日、退市样本、复权历史与样本外稳定性验证。
