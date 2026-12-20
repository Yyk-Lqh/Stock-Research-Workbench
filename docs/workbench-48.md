# 48 · 普通模式行情填写与授权

## 第二轮补充 · 2026-12-19

从首页“预测复盘”按状态进入个人记录，按证券和生成日期筛选并查看原始任务、报告、观测、回执和同组误差。新建研究可分别填写数值、方向和单位。事实编辑保留上游预测标识，观测和可用时间独立。归档前可使用一条明确选择的事前数值事实填写基准。

详见[完整操作、权限、接口和复现命令](workbench-48-forecast-review.md)。以前按任务页扫描的接口为兼容入口，个人复盘和首页统计使用完整筛选查询。 通过[授权日线](workbench-48-forecast-review.md#采用授权日线)保存的新评价可核对原始采集依据。数据声明与权限仅适用于该次查询。

## 早期阶段记录

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · f57cc61 · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

## 本轮范围

无效证券代码会使行情工具禁用，缺少直接修改入口。

composer-controls.js 在可用的已安装行情工具旁提供代码填写操作，定位到分析资料的标的代码。保留初始草稿，切换标的后重新授权。不新增 API 或默认选择。

## 本机验证

375×812 从 DEMO.SZ 定位到标的输入，改为 600519.SH 后验证仍未勾选。明确授权后生成报告。tool-directory、tool-input-preview、usage-guide、mode-isolation 等场景验证历史、预检重试和权限。

浏览器回执和截图位于 `.tmp/workflow-browser/run-ga5ep1d8/market-context/`，可查看 result.json 和 ticker-entry-1366x768.png、ticker-entry-375x812.png。窄屏为浏览器模拟视口。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case market-context` 可复测相关界面。

## 限制和下一步

[个人自选股](workbench-48-watchlist.md)已支持普通模式手动增删和标的预填。[最近研究与历史报告](workbench-48-research.md)已支持按标的归并、从自选股回看和原会话续接。[个人报告中心](workbench-48-reports.md)可按标的、上海日期和分析状态逐份查询，保留本标签页的翻页位置。[快速股票查询](workbench-48-lookup.md)把个人历史、自选和新会话预填接到同一个入口。[历史报告对比](workbench-48-comparison.md)可从任一历史入口跨页选择两份同一证券的报告。[研究首页](workbench-48-home.md)整合查询、最近五份报告、自选及模型和行情授权入口。[数据源设置](workbench-48-sources.md)支持核对来源、暂停大厅自动刷新和移除草稿中的行情工具。工作区来源顺序仍由本机配置决定。[常用工具](workbench-48-common-tools.md)支持按最近使用、次数和安装状态查看工具，精确回看调用并返回原草稿。[分析前检查](workbench-48-analysis-check.md)整合资料、模型和本轮工具的校验，可从问题直接返回修正。
