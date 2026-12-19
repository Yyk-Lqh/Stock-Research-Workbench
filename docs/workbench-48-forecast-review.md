# 48 · 普通模式预测复盘与到期评价

2026-12-19 · 第二轮 · 本地分支 `codex/forecast-review-center` · 主线基线 `1b7fd5e`

[研究首页](workbench-48-home.md) · [评价契约](forecast-evaluation.md) · [控制台接口](control-api.md) · [复盘业务演练](workbench-51.md) · [交接](development-handoff.md)

## 从证券到回执

1. 在普通模式的研究首页搜索证券，核对代码和交易所，点击新建研究。已有资料绑定标的时，另开会话可保留原草稿。核对行情提供方、数据时间、是否演示以及可用工具。大厅展示的报价不会直接填进预测。
2. 在分析资料填写上游预测的模型版本、方向或数值与单位、周期和有效期，也可以导入预测 JSON。已有训练版本和可访问的快照时可生成预测。对话栏的分析模型用来解读证据。选择专家、工具或资料后可做分析前检查。没有选定可用模型时请先配置，也可在独立测试环境使用离线示例。
3. 为每条事实填入名称、值、单位、来源、观测时间和数据可用时间。两个时间输入框使用浏览器本地时区，保存时转换到 UTC。只修改事实保留原预测编号、生成时间、数值、指标、图表和评价定义。更改预测会生成新编号，需重新核对评价定义。
4. 需要后续复盘时，勾选“本轮先归档预测，再进行分析”。声明评价指标、单位、目标时点、时区、平盘阈值和事前基准。可明确选择事前已可用且单位匹配的数值事实作为基准，复制时保留原来源和两个时间。修改事实后请主动核对基准，防止把不同口径当作同一指标。
5. “按不复权收盘价补全空项”只补未填项，使用 CNY 和上海时区。小时周期精确加上声明的小时数。自然日按上海日期推进，交易日须提供来源和完整后续日历。日周期的辅助时间为当地 15 时，操作者仍需核对实际开市安排。没有日历时不会猜出下个交易日。有效期、目标时间和事实公开时间分别校验。
6. 填写问题，打开“分析前检查”。根据定位修正错误，核对资料范围、模型和工具授权后主动发送。检查或切换标的均不会触发分析。可在工作进度查看任务，在报告与证据查看预测、引用和上游提供的图表。从报告跳到当时归档的记录。
7. 研究首页的“预测复盘”列出待到期、到期待观测、已评价数量及最近三条评价。点击状态进入个人列表，按证券、预测生成日期和状态筛选。可从详情查看原报告和关联任务。返回时恢复筛选和阅读位置，刷新会重新取数。
8. 打开到期记录，填写实际值、可用时间及来源，或导入 UTF-8 JSON、单行 CSV。观测时点锁定为目标时点。确认数据确实在观测时点可用后才可使用同一时点。实际值始终由用户填写、导入或明确选择来源。
9. 预览后核对实际观测、方向、误差、单位、数据标记、时点及内容摘要。只有可评价时才出现“确认观测并保存评估”。收到账户内的正式回执后，可从列表打开历史表现。关闭、切换任务或刷新详情会丢弃本轮未保存观测。断线后如不能确定保存结果，先刷新详情查阅回执，再决定是否重试。

## 数据与权限

复用工作区 `forecasts/records` 和 `forecasts/evaluations` 以及原任务事件。工作区已有的 CLI 归档继续按原方式读取。个人列表要求当前身份拥有的普通模式主任务，不纳入未绑定任务的文件、其他身份、专业模式、子任务或调试记录。已登记预测的任务即使后续分析失败，也能通过一致的注册事件找回预测。报告缺失时只显示已有证据。

- `control/forecast_scope.py` 约束登记记录的归属。任务、事件、预测文件和评价文件的标识须一致。任务删除不使同一条预测转移给另一身份。
- `control/forecast_review.py` 通过 SQLite 索引查出允许访问的关联，选同一预测的最新任务，再核验文件。遇到损坏、冲突、读取超限或权限丢失会报错。缓存只保存当前工作区的投影。命中仍查权限及归档和回执的文件元数据。详情与写入重新读取归档。工作区文件仍须受操作系统保护。
- `control/forecast_preview.py` 在保存前按原截止时点重算预览。写操作持有数据库写事务并在归档写锁下复核预测和评价历史。相同观测重试返回原回执，新的有效观测追加修订。并发变化时先刷新并重新预览。任何评价都不会改写原分析和原始预测。
- `control/web/modules/forecast-review.js`、`forecasts.js`、`observation-preview.js` 复用原记录区。异步响应须匹配当前模式、身份和详情，离开页面会取消旧请求并移除观测表单。
- `research-draft.js` 和 `analysis-input.js` 核对编号、时间、模型、周期及事实归属。生成预测或读取定义期间改变输入会保留最新草稿。

## 个人查询

请求沿用控制台授权和同源保护。普通模式显式携带 `X-Analysis-Mode: standard` 及当前 `X-Memory-Key`。写入和预览同时要求现有 CSRF 保护。禁止把密钥放入 URL 或日志。

|接口|参数和返回值|
|---|---|
|`GET /api/forecasts?review=summary`|完整计数 `counts` 和最近 `recent`，首次需要核验超过 20 条时只提示同步|
|`GET /api/forecasts?review=1`|可选 `subject`、`state`、`start`、`end`、`before`、`limit`。返回 `as_of`、`items`、`total`、`next_before`|
|`GET /api/forecasts?review=stats`|同上，去掉 `state`。仅对已有评价的记录分组，`groups` 和 `total` 均以组为单位|
|`GET /api/tasks/{task_id}/forecast`|读取有权访问的原预测、定义和回执。普通模式符合来源条件时提供 `market_observation`|
|`POST /api/tasks/{task_id}/forecast/market-observation`|按次授权请求 `subject`、`forecast_record_id`、`market_revision`，返回本次查询的候选及来源信息|
|`POST /api/tasks/{task_id}/forecast/preview`|提交 `observation`，或 `format` 加 `content`，或 `candidate_id`。可附 `as_of`。状态为 `not_due`、`awaiting_observation` 或 `ready`|
|`POST /api/tasks/{task_id}/forecast/evaluate`|提交 `preview`、`forecast_record_id`、`observation_id` 和 `preview_id`。前者是原预览请求加响应固定的 `as_of`，其余取自预览响应|

- 证券代码优先匹配标准代码，也可输入部分文字。日期是**预测生成日**，起止都包含，按上海时间切日。状态为 `all`、`pending`、`due`、`evaluated`。页大小默认为 20，范围 1 至 50。先在可访问记录中完整筛选，再按最新任务行号递减分页。下一页沿用相同条件和 `next_before`，为空即结束。跨页时点可能变化。
- 不带 `review` 的兼容查询保留原任务扫描语义。其 `scanned_tasks` 不可用于表示预测总数。旧版手工保存客户端仍可提交前三项，无法检测预览后其他修订的变化，建议统一传四项。行情候选必须带 `preview_id`。
- 一次冷请求最多核验 384 条，受原读取字节预算进一步限制。返回 `needs_sync` 时无完整列表、计数或评分，列表可附 `synced`、`total_records` 表示临时覆盖进度。页面有界重试，仍未完成时可手动继续。返回完整结果前复查早先批次。没有把浏览器用作全库扫描器。
- `FORECAST_BUSY` 或 `FORECAST_CONFLICT` 时核对当前记录和修订后再试。身份或模式错误时回到原身份和模式。对于归档损坏，先核对可信备份和任务关联，禁止删掉错误记录制造完整统计。

## 采用授权日线

`control/market_observation.py` 仅对支持的沪深 A 股、已到期、工作日上海时间 15:00、`close_unadjusted` 和 `CNY` 开放入口。打开详情不会发起采集。用户在工具中配置来源后，仍要明确确认本次证券及查询，再核对候选日线的日期、来源、观测、可用及采集时间。确认采用之后仍要预览和主动保存。

服务端逐源检查授权。停牌、缺失、复权口径不清、非目标日期、合成属性不符或无法证明可用时间的记录均不能直接使用。不得用上个交易日、当天最新报价或演示行情填补。候选仅保留在进程内，最多 128 条、有效 900 秒。重启、过期、撤权或来源变更后重新查询。合成夹具只证明接口和本地授权链成立，真实提供商仍需单独核对口径、时点和权限。

## 怎样阅读误差和统计

- 实际方向取实际值减事前基准，变动绝对值小于或等于平盘阈值时为持平。只有提供方向的记录才计入方向分母。页面直接列出命中数和方向样本数。
- 数值误差为实际值减预测值。详情列绝对值和绝对相对误差。后者使用实际值绝对值作分母，实际为零时明确无法计算。
- 按标准证券、指标、单位、合成标志、周期数与单位、预测模型版本、时区和平盘阈值分组。每个预测只取最近可见修订，历史修订仍在详情可查。覆盖起止日取该组实际预测生成日，趋势列出最近 12 个有样本的生成月份。
- 数值预测的 MAE 为绝对误差平均，RMSE 为平方误差均值的平方根。对照采用每一条事前基准维持不变的假设，仅计算同一批有数值预测的样本。方向样本、数值样本和总数分列，空样本无错误率推断。单次误差无法证明模型稳定性，评价指标不代表交易收益。

## 本地复现

在独立克隆根目录运行，所有流程使用合成资料和临时工作区。

```powershell
$env:PYTHONPATH="$PWD\src;$PWD\tests"
$env:PYTHONIOENCODING="utf-8"
$env:TMP=$env:TEMP="$PWD\.tmp"
$p=".venv/Scripts/python.exe"
$B="C:/Users/31459/.agents/skills/gstack/browse/dist/browse.exe"
& $p scripts/build_console.py --check --check-budget
& $p -m unittest -v test_forecast_review test_forecast_statistics test_forecast_guards test_forecast_scope test_forecast_recovery test_forecast_journey test_forecast_benchmark
& $p scripts/check_business_scenarios.py
& $p scripts/run_workflow_browser.py --browse $B --case research-journey --case forecast-review --case forecast-archive --case observation-preview
& $p scripts/benchmark_forecast_review.py --rounds 20 --sizes 100 1000
```

## 实测与边界

首批实现见 `4610bcb`、`9b58544`、`fbdb433`，授权日线见 `99a3aed`、`6a1e7a2`，分批读取与并发复查见 `4cbc5fc`、`8ff69cf`。第一轮定向测试在 Python 3.11.15 和 3.13.9 各执行 334 项，333 项通过，1 项受 Windows 符号链接权限限制。冷读修订后独立回归两版各 55 项通过。以上各组有重叠。

隔离浏览器 `research-journey` 从首页选股，导入带数值和方向的合成预测。与原任务核对图表，等待目标自然到期，确认一次预览、一次保存并回看分组。预测 110、实际 112、事前基准 100，单样本 MAE 分别为 2、12。11 种视口覆盖 320 至 1920 像素，均为桌面浏览器模拟。原始截图、失败样本、重试记录与压测数据只保存在本机 `.tmp`。详见[性能](workbench-50.md)、[联合验收](workbench-51.md)和[发布条件](workbench-52.md)。
