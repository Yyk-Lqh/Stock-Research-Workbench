# 44 · 离线行情、行业成分和财报的历史时点

2026-12-19 · `codex/forecast-review-center` · 基线 `1b7fd5e` · 日历与模型链 `7006a1f`

[历史行情来源](workbench-44.md) · [同业营收比较](workbench-47-industry.md) · [本地工具开发](plugin-development.md)

## 如何查询历史行业成分

本地数据面 MCP 增加只读工具 `datamart_industry`。它只读取指定数据集下的 `industry_membership.csv`。调用者要明确指定分类版本、合成标志和带时区的截止时间。工具会返回当时已生效、已可用的目标证券所属行业和其他同业，保留每条记录的来源和两个时间。

以下示例全部使用**合成数据**。证券代码仅用于演示路由，分类与变动不代表真实公司。为演练指定独立目录，把 CSV 保存为 UTF-8。可在 PowerShell 使用以下命令创建新的临时样本，不会覆盖同名历史文件。

```powershell
$folder = New-Item -ItemType Directory -Path (Join-Path .tmp ([guid]::NewGuid().ToString()))
$env:STOCK_PREDICT_MAILER_DATAMART_BIG_DIR = $folder.FullName
@'
symbol,classification,industry,action,effective_at,available_at,source,synthetic
600519.SH,演练分类一版,甲类,assign,2025-01-01T00:00:00+08:00,2025-01-02T09:00:00+08:00,演练文件A,true
000001.SZ,演练分类一版,甲类,assign,2025-01-01T00:00:00+08:00,2025-01-02T09:00:00+08:00,演练文件A,true
000001.SZ,演练分类一版,乙类,assign,2025-04-01T00:00:00+08:00,2025-04-18T15:00:00+08:00,演练更正B,true
600519.SH,演练分类一版,,remove,2025-05-01T00:00:00+08:00,2025-04-29T12:00:00+08:00,演练退出C,true
'@ | Set-Content -LiteralPath (Join-Path $folder.FullName industry_membership.csv) -Encoding utf8
$env:PYTHONPATH = "$PWD\src"
& .venv/Scripts/python.exe -c "from mcp_server.industry_history import members; print(members('600519.SH','演练分类一版','2025-04-18T14:59:59+08:00',True))"
```

在同一环境下运行 `python -m mcp_server.datamart_servers` 可通过标准输入输出连接。工具发现后按工作区策略复核并授权 `datamart_industry`。示例参数如下。

```json
{
  "dataset": "big",
  "target": "600519.SH",
  "classification": "演练分类一版",
  "as_of": "2025-04-18T14:59:59+08:00",
  "synthetic": true,
  "limit": 50
}
```

|查询时点（上海）|目标状态|同业结果|
|---|---|---|
|2025-04-18 14:59:59|甲类|000001.SZ 属于甲类。更正尚不可用|
|2025-04-18 15:00:00|甲类|000001.SZ 的乙类更正已可用，同业数为 0|
|2025-04-30 10:00:00|甲类|退出已公布，尚未生效|
|2025-05-01 00:00:00|`no_membership`|保留退出记录，禁止用当前股票池补历史成分|

### 输入边界

- `dataset` 仅为 `big` 或 `small`，分别对应 `STOCK_PREDICT_MAILER_DATAMART_BIG_DIR`、`STOCK_PREDICT_MAILER_DATAMART_SMALL_DIR`。默认选择大池，两个目录间不会自动回退。请求不能指定路径。服务进程应仅配置已获使用许可的数据目录。
- 复用工作台沪深 A 股候选代码规则，不验证证券当日是否实际上市。分类版本应写进 `classification`。同一版本的 `assign` 必须填行业，`remove` 必须留空。两类动作都需要非空来源。CSV 的 `synthetic` 只接受小写 `true` 或 `false`，MCP 参数使用 JSON 布尔值。
- `effective_at` 记录分类生效时点，`available_at` 记录信息实际可用时点。两者都不得晚于查询截止时间，截止时间不得超过现在。先选最近生效的变动，再选该变动中最新可用的修订。同一证券、同一生效及可用时点的矛盾记录返回 `DATA_CONFLICT`，不会按文件顺序覆盖。
- 文件限普通文件、4 MiB、2 万条事件。每页 1 至 100 条同业，目标单列。下一页传入原始条件、`offset=next_offset` 与 `view_id`。若视图改变，返回 `VIEW_CHANGED`，从第一页重新读取。视图指纹用于分页一致性，不证明供应商真实性。
- `historical_pool_verified`、`point_in_time_verified` 均为 `false`。样本来自使用者声明，未认证覆盖、历史修订完整性或公开时间。此工具不自动执行行业研究模板或补造财务指标。

## 行情与复权

- 本地日线按交易所、代码和日期处理，按日期排序后截取。带交易所和不带交易所的同码混杂会要求澄清。日截面只返回最新有效交易日的记录，`missing_on_latest_date` 记录此前出现而当日缺失的数量，缺失不直接等同停牌。显式 `available_at` 或 `可用时间` 需要带时区并在截止时点前可用。仅给日期的旧文件保留未核验标记。
- 周回看只用当期 `周收益`。缺失时返回空值，不读取 `下周收益` 训练标签，不用现有股票池补历史名称。若本周还有更晚的交易日参与周统计，回看将退到先前可用观测日。候选周存在未发布资料时阻止不完整排名。旧历史预测文件仍无法证明当时训练使用的成分及模型版本。
- 契约使用交易所日历时按日历定位目标交易日。缺失报价、明确停牌、证券零成交的交易端点不计入标签。零成交不能单独证明停牌。未认证日历时仍使用基准观测日，旧实验使用多证券观测日的并集。若所有证券同日缺失，这两种方式均无法确认当日是否交易。
- 声明与契约相同的复权快照直接使用。显式 `unadjusted` 转 `backward_adjusted` 需本地导入契约内证券的公司行动。该项目的 `backward_adjusted` 以窗口末价为锚，除权日前的 OHLC 乘累计因子，成交量除以同一因子。特征窗口只使用截至特征日生效的事件，持有期收益以退出日为锚。撤销或更正因子不能通过重复导入静默改写。相同因子重导保留原始记录。
- `forward_adjusted` 和 `total_return` 只接受明确匹配的输入快照，不在本地猜测。公司行动的除权日与来源由本地操作者提供，未认证历史公告时间、现金分红的实际可执行收益或输入快照中的事后修订。真实数据仍受探索训练许可约束。

## 财报

采集主表保留不同披露日的财报版本。相同内容重复采集保留首次采集时间。截止视图按证券和报告期选已披露版本，不受行顺序影响。同一披露日指标冲突时阻止覆盖。仅有日期精度的视图保留历史未核验标志，原有分析服务继续按保守可用时间复核。MCP 本地财报示例还会拒绝所属季度晚于披露时点的记录，并阻止同一时点冲突快照进入分析。原有最近 24 小时要求保持不变。

## 验证方式

在独立克隆内运行以下定向回归。使用临时工作区、模拟采集响应、真实本地标准输入输出传输和离线模型。未连接外部行情、正式数据库、付费模型或真实投递。

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD\tests"
$env:TMP = $env:TEMP = "$PWD\.tmp"
foreach ($py in @(".venv/Scripts/python.exe", ".tmp/round2-py313/Scripts/python.exe")) {
  & $py -m unittest test_market_point_in_time test_calendar test_research test_model_registry test_contract_draft test_drift test_residual test_platform test_model_training test_training_extras
  & $py -m unittest test_industry_history test_datamart_point_in_time test_relative_core test_financial_disclosure test_crawler_quality test_crawler_analysis test_finance_context_mcp test_mcp_presets
}
```

两组回归分别为 75 项和 93 项，CPython 3.11.15 与 3.13.9 均全部通过。已复测季度切换、同季度冲突、延迟披露、同业成分变更与退出、工具发现、重复训练的模型文件摘要、子进程和历史回放。完整本机记录见独立目录的 `.tmp/验收证据-行情时点.md`。

Windows、CPython 3.11.15 本地合成样本，预热一次再测 20 轮。历史行业查询从读取 CSV 到生成 JSON，未计 MCP 传输。1 万条事件是 1000 个代码的多次变动，返回当前页 50 条。模型契约测试使用 1200 条日线和一次模拟拆股，内存中生成 900 行特征、870 条已到期标签。此处仅为本机结果。

|测试范围|中位毫秒|P95 毫秒|
|---|---:|---:|
|行业变动 100 条|3.280|3.595|
|行业变动 1000 条|18.935|20.788|
|行业变动 10000 条|171.276|184.552|
|内存 `prepare_rows`|80.024|92.641|
