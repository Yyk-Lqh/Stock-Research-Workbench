# 44 · 历史行情的来源和降级

**2026-12-19 补充**　[离线行情与时点](workbench-44-offline-data.md)及[到期观测核对](workbench-48-forecast-review.md)记录日历、复权、成分变动、披露修订和来源复核。

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · debb11f · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

同一来源在同一天给出冲突收盘价时，按日期覆盖会静默采用最后一条。

workflow_stock.py 检查价格与日期，冲突时整组回退，记录 basis、data_kind 和 fallback。图表标明历史收盘、来源、截止日与可确认口径，未知口径保持未知。

## 本机验证

test_market_context 和 test_workflow_stock 各 6 项通过。f0066ce2edba4fb08bd4c3af1fc59db7 使用本机合成行情，工具回执、输入优先、重复请求和截止日由浏览器脚本核对。

浏览器回执和截图位于 `.tmp/workflow-browser/run-ga5ep1d8/market-context/`，可查看 result.json 和 market-report.png。本阶段没有单独的手机截图，通用界面移动端覆盖见[第 49 阶段](workbench-49.md)。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case market-context` 可复测相关界面。

## 限制和下一步

外部行情的复权、停牌、交易日、时效和第三方可用性尚待真实环境验证。补充分红及拆并股样本。
