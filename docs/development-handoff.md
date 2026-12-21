# 工作台交接与验收 · 2026-12-20

## 12 月 21 日节点说明

独立分支 `codex/usage-guide-refresh` 在 `b2fb186` 基础上加入[站内节点手册](console-workbench.md#在画布和节点手册间切换)。维护源文件后用 `python scripts/build_console.py` 生成控制台资源。手册路径、回到草稿及只读回放的复测方法见[使用指引验收](usage-guide-acceptance.md#2026-12-21-节点手册与画布跳转)。当前变更保留在本地分支，未替换正式环境。

## 12 月 20 日合并前核对

本轮从 `1b7fd5e` 起保留两批提交。第一批到 `be05a8f`，第二批到 `118f391`。下文的本机路径、未推送状态、场景数及耗时均为各阶段原始记录。

本次在专业节点版本上补回了[预测文件校验](random-forest-integration.md)、[模型选择恢复](analysis-composer.md)、[预测详情刷新](forecast-console.md)、[评估中断后的回执核对](observation-preview.md)与[桌面调用记录说明](tool-history-desktop.md)。原有 110 个浏览器场景之外，新增以下 5 项。若 gstack 安装在其他位置，请将 `--browse` 指向实际的可执行文件。

```powershell
$B = "$HOME/.agents/skills/gstack/browse/dist/browse.exe"
python scripts/run_workflow_browser.py --browse $B --case console-rejected-save --case prediction-import --case model-recovery --case evaluation-recovery --case forecast-detail-refresh
node tests/test_workflow_diagnostics.cjs
```

## 专业节点专项验收交接 · 2026-12-20

代码在独立克隆的 `codex/professional-node-upgrade`，从 `be05a8f` 接续，功能和测试截至 `4c53e73`。参见[最终验收](professional-node-acceptance.md)、[32 项矩阵](professional-node-matrix.md)和[运行记录的判读](professional-workflow.md)。本机的 `.tmp/专业节点验收索引.html` 可按节点名、类型、场景或分辨率查找原始证据，旁边有同名 Markdown。文件仅在验收机上提供，仓库不包含试用库、密钥或截图。

- 从仓库根运行 `python scripts/run_workflow_browser.py --list` 取得场景清单。用 `--browse` 指定 gstack /browse 可执行文件，重复 `--case` 选择一组。每组读取 `run.json` 的退出码与计数，逐项核对 `summary.json` 和各场景 `result.json`。若本机浏览器中断，保留出错目录，按场景重开浏览器再验。
- 改聚合卡时同时跑 node-routes、node-review、node-transform、data。编辑按绑定展示，回放按 `workflow_aggregate` 事件区分命中、空集与无证据。改面板时另跑 node-chain 与 node-views，核对两行说明、窄屏滚动、旧结果与当前表单隔离。
- 修改预测对话重试时运行 `test_workflow_chat` 和浏览器 `chat`。要同时验证旧任务退出、超时与等待期间删除流程，保留重复提交的幂等性。
- 修改脚本模块后重建 `memory.js`，再运行 `python scripts/build_console.py --check --check-budget`。本轮未提高原有预算。`workflow-nodes.css` 距上限仅 82 字节，继续扩展前先合并重复规则。
- 本机试用只用模拟模型、合成资料、回环接口和文件交付。仅在原独立克隆中可使用 `.tmp/np-resume-workbench.py` 恢复既有试用环境。端口 19737，关闭调度，保留原来的隔离工作区。无需改正式环境或主线。

## 专业节点第 6 批交接 · 2026-12-20

复测回放与切换时，同时运行 `validation`、`draft-safety`、`schedule`、`node-routes`、`node-review`、`agent` 与 `prediction-agent`。回放不能使用当前编辑图的触发、计划、校验或另存。模型故障事件、出口和下游结果可能分批到达。区分 `active_parents` 和具名数据字段，端口归属由 `routeDomain` 统一判断。

在本克隆中，若 gstack 验收共享同一控制台或模拟服务端口，`scripts/run_workflow_browser.py` 从 `d74711f` 起会等待前一个场景结束。锁只在 `.tmp/workflow-browser/ports` 下协调本克隆的脚本。检查占用时以是否能获取锁为准。文件会保留，勿手工清除。

旧卡在可运行版本的旧记录由 workflow_chat.save 单独保存在 legacy_nodes 中。编辑图重建见 workflow_annotations.editor_graph、WorkflowNodeUpgrade.editorGraph，切勿将其重新放进任务配置。改动保存路径时同步验证改名、显式恢复、同 ID 新卡以及旧记录凭据拦截。浏览器另跑 migration、canvas-actions、validation 和 upgrade。对比手动缩放、首次导入、切走后迟到校验和同版重开。

独立克隆 `codex/professional-node-upgrade` 从 `be05a8f` 接续。请保留未合并的本地提交。节点画布和调试主要在 `desktop-workbench.js`，引用与分类表单在 `workflow-node-ui.js`，旧配置转换在 `workflow-node-upgrade.js`。修改模块后运行 `scripts/build_console.py` 并检查预算。旧分类器缺策略时按关键词匹配，新建仍可用模型。复制和升级不要改动来源图、冻结任务和触发器绑定。

读取运行记录使用 `events?after=…&snapshot=1`。满页继续读，末页带同一读事务的公开任务。回归入口为 `test_workflow_run_snapshot`、`test_workflow_knowledge_guards`、`test_workflow_node_legacy`、`canvas-polling`、`node-database`。重点检查终态到达前不回显旧报告，迟到建议不覆盖手改内容。另见[分批复测与截图键](professional-node-acceptance.md)。市场大厅浏览器夹具固定在 20440，避开本机 8767、8768。

## 专业节点第 5 批交接 · 2026-12-20

独立分支 `codex/professional-node-upgrade`。资料分组编辑在 `prediction-material.js`，原文定位、预检、运行回执和系统角色布局在 `workflow-prediction.js`。通过 `scripts/build_console.py` 重建。公开任务图和回放均不返回本机 SQLite 路径，有权编辑的原配置仍由版本接口读取。注意可读文件没有正文要走业务分支，812e42a 修复过一次回归。

复测时向 `scripts/run_workflow_browser.py` 传入 gstack /browse 路径，并按需选择 `node-trained`、`node-prediction`、`prediction-analysis`、`prediction-review`、`prediction-panels`、`node-database`、`node-samples`、`stock-research`、`finance-context-mcp`。按[回执键和截图](professional-node-acceptance.md)核对，勿依赖上轮任务 ID。待验历史版本界面、跨模式延迟、端口与连线、性能、完整测试和安装包。

## 2026-12-20 专业节点接续

当前开发位于独立克隆的 `codex/professional-node-upgrade`。基线 be05a8f，计划 aff1b8a，首链与草稿 07503dd、77a1ef2、8648450、b233f73、9db4dd0，端口与复制 9655c7f、2bdbfaf，业务值保护 27dbc9a。[回执和复跑范围](professional-node-acceptance.md)按场景分组。继续用隔离服务，保留原开发环境。目录恢复新版本、显示上次运行和启用触发绑定是独立操作。

第 4 批见 87e2261、b6c7659、4539791、eba4a3b、c1675cf、7a25e15、466c681。用 node-transform、node-routes、node-sources、tool-recovery、tool-mapping 与联合演练 55–57、62 复跑。查看[模板和数据操作](professional-workflow.md)与[数据事件](control-api.md)时保留旧回执无附加字段的兼容路径。

第 2 批检索与授权 297a650、ded3e45、44dd68e，返回与粘贴 9483fbe、06f3859、2e27228，Agent 生效预算 8faa078。第 3 批 3e1fda7、76af5e9、c6c94e6、0c8cb4c、38e51c3。旧卡安全与显式迁移 737b414、3856c0d。切换模型、用户或资料范围后复测当前权限。旧绑定只用临时库预置，禁止以生产调度验证。

## 上一轮基线

已用 git ls-remote 核实 GitHub main 为 `1b7fd5eca3e1ef6559c07858f7e55552d705d1d7`。此前从 f86def3 快进合并普通模式的 27 笔提交，[对应 CI](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/runs/50434547048) 七项成功。本轮在独立克隆 .tmp/workbench-37 的 codex/forecast-review-center 分支本地开发，未推送或部署。原工作区保留历史修改，正式服务 8767 不参与测试。

[阶段索引](README.md) · [路线与来源](development-roadmap.md) · [执行链](workbench-37.md) · [运行调试](workbench-38.md) · [业务回执](workbench-51.md) · [发布前限制](workbench-52.md)

## 第二轮本机接续

2026-12-19 只读核对远端分支及 GitHub Actions 公开接口，最新主线运行仍为 50434547048，七项通过。独立克隆的 `8eee9f0` 已修订合并状态。接手时另有 22 个修改文件和 11 个未跟踪文件，包含未提交的复盘查询、观测表单、联合演练、压测与浏览器夹具。保留并复核这些改动。原目录分支 `codex/account-pages-full-width` 有 342 项本地更改。系统查询未见 8767 监听，未启停正式服务。开发和回归只使用隔离服务。

## 第二轮候选与当前结果

程序提交 `4fbf590b0068cedec10fc3611ba689e3a78a34bf`。对照基线为 `1b7fd5e`，后续提交只更新验收文档。当前为本地候选，未发布。2026-12-19 16:42 UTC 再次只读核实 GitHub，主线未变。其七项 CI 属于主线，未运行在本地候选上。

从普通模式“研究首页 → 预测复盘”进入。[操作与接口](workbench-48-forecast-review.md)说明个人筛选、事前定义、按次授权、预览确认、评价回执和同组基准。[本轮交付与外部条件](development-roadmap.md#第二轮实际交付与后续边界)按十个批次列出范围。专业模式见[回放、恢复与联合复核](workbench-round2-workflows.md)，插件开发见[本机演练](workbench-plugins-guide.md)。

| 项目 | 本机实际结果 |
| --- | --- |
| Windows 3.11.15 | 1,876 项，1,874 通过，2 项因符号链接权限跳过，1,548.372 秒 |
| Windows 3.13.9 | 1,876 项，1,874 通过，同样 2 项跳过，1,545.732 秒 |
| Ubuntu 3.14.4，WSL | 341 项定向全部通过，含工作区外数据库、归档及锁符号链接的两项检查 |
| [演练与回执](workbench-51.md) | 每个 Windows 环境 54/54 组。两个解释器均交叉核对 108 份脱敏回执，五组读取次数不同，写入请求和操作结果一致 |
| [界面](workbench-49.md) | 93/93 场景，1,156 张原图。另有 34 张安装包截图，边界样本与全站截图分开计数 |
| [性能与恢复](workbench-50.md) | 100 至 20,000 条分层测量，安装包 1,000 条档案连续往返 3,600 次。备份按任务数分四档，两个解释器共计时 160 次 |
| 工程检查 | 双版本编译、Ruff、控制台构建与资源预算、结构目录、运行图、命名、仓库卫生和差异检查通过。Node 24.16.0 检查 263 个文件、运行 18 组 CJS 均通过 |
| [安装包](workbench-52.md) | Windows 两版全新安装与旧库升级均通过。基础依赖环境另跑 838 项，800 通过，38 跳过。程序版本仍为 0.6.0，按提交和文件摘要识别 |

本机从 `.tmp/验收证据-第二轮联合验收.md` 查运行日志、失败记录、回执样本、安装包和补测程序。可打开 `.tmp/round2-gallery.html` 比较不同视口。验收组相互重叠，不能把分项相加作为总用例数。文档按 UTC 记验收日，界面默认按上海时区显示业务时间。

### 修复后的边界

- 早期全量回归中，Windows 替换临时 SQLite 副本报错。已在 `18f4607` 添加文件状态复核及限次重试，真实文件占用与拒绝路径已测。无法确认最初的占用进程。备份目标和真实来源的保护不变。
- 千条浏览器场景曾在数据准备阶段超时。`11ed5af` 逐批检查准备进度和实际服务启动。`4fbf590` 让长小数按可用宽度分栏。复测结果见第 49 阶段。
- 确认过的授权日线会产生版本 2 的证据回执。需要回退时保留现有目录，另用升级前已验证的备份。旧代码无法识别新日线回执。
- 仅使用临时工作区、合成资料、回环模拟及文件投递。实机移动端、获准的数据商样本、实际账单、真实邮件和生产迁移尚未核验。真实付费调用、正式投递、远端操作、替换 8767 或迁移正式库均需单独授权。
- 后续先核实获准样本的可用时间、复权与历史披露口径，并用真实移动设备检查触控、软键盘和读屏。万条压力测量不改变默认 1,000 条归档上限。

### 本机复现

从原工作区进入 `.tmp/workbench-37` 独立克隆，在该克隆根目录打开 PowerShell。旧的 `.tmp/venv313` 指向已失效的基解释器，保留原目录，改用 `.tmp/round2-py313`。本轮使用下列两个解释器和 gstack 1.60.1.0，其他环境按实际安装位置修改。先确认分支和本机可用的解释器。

```powershell
git status --short --branch
git log -1 --oneline
git diff --stat 1b7fd5e HEAD
$env:PYTHONPATH="$PWD\src;$PWD\tests"
$env:PYTHONIOENCODING="utf-8"
$env:TMP=$env:TEMP="$PWD\.tmp"
$p=".venv/Scripts/python.exe"
$p3=".tmp/round2-py313/Scripts/python.exe"
$B="$HOME/.agents/skills/gstack/browse/dist/browse.exe"
& $p --version
& $p3 --version
Get-Content "$HOME/.agents/skills/gstack/VERSION"
```

如需在另一份独立克隆中重建 3.13 环境，指定一个新的环境目录和可用的 3.13 基解释器。下例使用本机 uv 缓存和锁文件，不会访问网络。

```powershell
$env:UV_PROJECT_ENVIRONMENT="$PWD\.tmp\round2-py313"
uv sync --offline --all-extras --locked --no-install-project --python 3.13
if ($LASTEXITCODE) { throw "同步离线依赖失败" }
uv pip install --python $p3 --offline --no-deps --editable .
if ($LASTEXITCODE) { throw "可编辑安装失败" }
```

两套解释器各跑一次全量。建议串行执行，避免多个夹具竞争本地资源。端口竞争、文件锁、归档回执、到期边界与权限检查均保留。

```powershell
foreach ($py in @($p,$p3)) {
    & $py -m compileall -q src/stock_predict_mailer src/mcp_server tests scripts
    if ($LASTEXITCODE) { throw "编译失败 $py" }
    & $py -m unittest discover -s tests -v
    if ($LASTEXITCODE) { throw "自动化测试失败 $py" }
    & $py scripts/check_business_scenarios.py
    if ($LASTEXITCODE) { throw "联合演练失败 $py" }
}
& $p -m ruff check src/stock_predict_mailer src/mcp_server tests scripts
if ($LASTEXITCODE) { throw "Ruff 失败" }
& $p scripts/build_console.py --check --check-budget
if ($LASTEXITCODE) { throw "控制台构建或资源预算失败" }
foreach ($s in @("build_schema_catalog","build_runtime_diagram")) {
    & $p "scripts/$s.py" --check
    if ($LASTEXITCODE) { throw "生成文件不一致 $s" }
}
foreach ($s in @("check_naming","check_repo_hygiene")) {
    & $p "scripts/$s.py"
    if ($LASTEXITCODE) { throw "仓库检查失败 $s" }
}
foreach ($f in (git ls-files -- "*.js" "*.mjs" "*.cjs")) {
    node --check $f
    if ($LASTEXITCODE) { throw "语法失败 $f" }
}
foreach ($f in (git ls-files -- "tests/*.cjs")) {
    node $f
    if ($LASTEXITCODE) { throw "脚本测试失败 $f" }
}
& $p scripts/run_workflow_browser.py --browse $B
if ($LASTEXITCODE) { throw "浏览器验收失败" }
git diff --check 1b7fd5e HEAD
```

其余复现入口见[分档测量](workbench-50.md)、[全新安装和旧库升级](workbench-52.md)。本机 `.tmp` 下所有回执和截图均未纳入 Git。每次浏览器或演练会产生新的证据目录，使用脚本输出的路径核对本次结果。

## 接手前各批记录

下方记录保留各批当时的实现、限制和测试结果。请以本页上方的第二轮验收和[当前路线](development-roadmap.md#第二轮实际交付与后续边界)核对现状。

## 普通模式分析前检查

[分析前检查](workbench-48-analysis-check.md)记录资料、模型、行情与参数检查、焦点定位和只读验收。Python 双版本各 265 项定向测试、31 组业务演练和 18 个浏览器场景通过。本机证据见 `.tmp/验收证据-分析前检查.md`。

## 普通模式常用工具

[常用工具](workbench-48-common-tools.md)记录按个人调用频率和近期事件查看工具、回看卸载记录和定位现有草稿的操作。双版本各 218 项定向测试、30 组业务演练和 14 个浏览器场景通过。本机证据见 `.tmp/验收证据-常用工具.md`。

## 普通模式数据源设置与行情授权

[数据源设置](workbench-48-sources.md)记录工具安装版本、工作区行情源、浏览器刷新偏好和回执。复测索引见本机 `.tmp/验收证据-数据源设置.md`。下文保留此前各轮的验收范围。

## 普通模式研究首页

[研究首页](workbench-48-home.md)整合个人报告、自选股、快速查询和新建分析。普通模式无指定页面时优先恢复会话和草稿。双版本各 158 项定向测试、28 组业务演练及 13 个浏览器场景最终通过。截图和原始回执见本机 `.tmp/验收证据-研究首页.md`。

## 同一证券的历史报告对比

[历史报告对比](workbench-48-comparison.md)包括使用说明、隔离边界、回执、性能及复测命令。本机索引为 `.tmp/验收证据-历史报告对比.md`。双版本各 157 项定向测试和 27 组业务演练通过。后文保留各轮测试结果。

## 普通模式快速股票查询

[快速股票查询](workbench-48-lookup.md)整合精确查询、加入自选、回看历史和预填新会话。双版本各 151 项定向测试、26 组业务演练、12 个不同浏览器场景通过。见 `.tmp/验收证据-快速股票查询.md`。下文保留历史验收范围。

## 普通模式报告中心

[个人报告中心](workbench-48-reports.md)提供使用方法、接口、数据库升级验证和性能对比。Python 3.11 和 3.13 各运行 257 项定向测试，各通过 256 项，账号不支持符号链接各跳过 1 项。25 组业务演练与 8 个浏览器场景通过。最新本机证据见 `.tmp/验收证据-报告中心.md`。下文保留各轮独立结果。

## 最近研究与历史报告

[第 48 阶段个人研究](workbench-48-research.md)包含入口、权限、分组、回执和复测说明。双版本各 135 个定向测试通过，补充复测各 14 项与前述测试重叠。24 组业务演练和 8 个不同浏览器场景通过。本机证据见 `.tmp/验收证据-最近研究.md`。历史轮次按当时范围保留。

## 普通模式自选股

[第 48 阶段个人清单](workbench-48-watchlist.md)提供入口、接口、回执和复测说明。双版本各 127 个定向测试、23 组业务演练、6 个浏览器场景通过。本机证据索引见 `.tmp/验收证据-个人自选股.md`。后续历史段落保留原测试范围。

## 每日市场复盘与清单覆盖验收

[第 47 阶段每日复盘](workbench-47-daily.md)包含操作、结果口径、四份运行回执和复测命令。双版本各 176 个定向测试、22 组业务演练、6 个浏览器场景通过。打开 `.tmp/验收证据-每日复盘.md` 查看截图及日志。可用 `.tmp/每日市场复盘-合成行情.csv` 和 `.tmp/每日市场复盘-合成参数.json` 复测。下文保留历次测试范围。

## 行业研究模板与可比性验收

[第 47 阶段行业模板](workbench-47-industry.md)包含操作入口、样本口径、回执和复测命令。双版本各 167 个定向测试、21 组业务演练与 5 个浏览器场景通过。本机证据见 `.tmp/验收证据-行业研究.md`，可复制的样本保存在 `.tmp/行业研究-合成样本.csv`。下文各轮结果按原范围保留。

## 资料时点与预测验收

[第 46 阶段续验](workbench-46-cutoff.md)覆盖命令行、上传与检索接口、预测和报告复核。双版本各 314 个不同定向测试，20 组业务演练和三个浏览器场景通过。本机打开 `.tmp/验收证据-资料时点.md` 查看截图及任务。下文历史数据保留各自验收范围。

## 插件升级与人工确认恢复

[契约兼容与回退](workbench-42-compatibility.md)含接口、复测命令、阶段边界与任务 ID。本机证据在 `.tmp/验收证据-插件升级.md`。双版本各 350 个不同定向测试、19 组业务演练、6 个浏览器场景和离线安装通过。下文各阶段结果按原轮次保留。

## 角色限额与取消验收

[角色执行限额](workbench-43-role-limits.md)覆盖三类子角色、单独超时、总预算与同时取消。双版本各通过 315 个不同测试，18 组业务演练和 8 个浏览器场景通过。参见本机 `.tmp/验收证据-角色限额.md`。下列全量结果来自此前的工具分工版本。

## 追加验收

[第 43、51、52 阶段续作](workbench-43-role-tools.md)已验证本机角色分工、动态撤权、主备成文与历史回看。双版本各运行 1386 项，各通过 1384 项，2 项因符号链接权限跳过。15 组业务演练和 11 个浏览器场景通过，详见本机 `.tmp/验收证据-角色协作.md`。下文首轮统计保留原始口径。

## 基线与运行版本

- 启动及收尾只读核对 main 均为 `9be32591cdf787279d80a5a90035fb150ddfc8d1`。[PR #32](https://github.com/Yyk-Lqh/Stock-Research-Workbench/pull/32) 已合并，页面列出 78 笔提交。双亲 cda289a、4bf4742，合并树与后者一致。上一轮 workbench-1214 保留原样。[Actions #179](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/runs/49442084999) 成功，用时 32 分 44 秒。远端结果仅适用于该基线。
- 原工作区仍为带未提交修改的 codex/account-pages-full-width，起点 3f62fdb。本轮无旧补丁重放。8767 为 PID 20648 的 Python 3.11 launcher，原目录 config/agent-example.toml 和 data/agent-local。只读访问静态 memory.js 返回 200，页面文本长 3195499 个 UTF-16 单元，无 WorkflowCallLocation，与原工作区一致。上一轮独立克隆的对应文本长 2776014 且有该入口。进程未提供唯一后端提交号。未读取该服务的业务记录，未停止或替换该服务。
- 已验证第 37 阶段列出的路径及第 38 阶段同版对照。39–48 的可用增量、49–52 的验证范围见各报告。尚未实现全部产品目标。截图中的股票代码、价格、收益、角色结果均是测试样本。

## 问题与验收状态

|编号|所属模块|问题描述|复现步骤|影响范围|根因|修复方案|验收标准|当前状态|
|---|---|---|---|---|---|---|---|---|
|37-1|历史调用|看不到备用调用|让主工具连续失败后查看第一次尝试|已保存流程|定位只覆盖当前节点|记录入边并按授权版本读终态事件|跳到备用并保留原尝试、草稿与滚动|已验证|
|37-2|历史汇合|多条连线不证明命中|删除历史入边后重读|旧版本|缺运行来源|未知单独展示|无静态猜测|已验证|
|38-1|调试|难以定位两次运行差异|同版分别走行情和公告|对照与导出|原先只有路径覆盖|按节点 ID 对比，匿名序号导出|区分跳过、缺失和零值|已验证|
|39-1|画布|多选操作丢失草稿风险|选两节点删除后撤销|编辑器|操作只认单选|批量历史快照|两份草稿恢复，入口保留|已验证|
|40-1|OpenAPI|仅能返回固定值|对合成服务做 GET|工具与 Agent|未绑定许可目标|端口和规范联合摘要|真实回环响应，越权、超限与重定向被拒|本机已验证|
|41-1|MCP|服务可用但单工具受阻|撤销单项或变更契约|服务、插件|只看服务级引用|逐工具显示原因和角色|撤权阻断且旧记录保留|已验证|
|42-2|工作流恢复|旧契约消耗人工确认|等待时变更工具结构并复核|待确认与重启|仅检查服务配置|复用执行时契约检查|恢复原契约后仍可继续一次|已验证|
|42-3|插件维护|升级难判断读取影响|切换 CSV 分隔符再回退|后续导出|未解释生效设置|按写入器默认值预检|回退导出与原文件逐字节一致|已验证|
|42-4|节点定位|弹窗偶发消失|定位时并发后台检查|画布|背景请求覆盖手动校验|相同输入跳过重复请求|主动重叠时定位和替换仍可用|已验证|
|43-1|协作|子任务串行且身份关联不稳定|并发三角色后取消|角色汇总|原调度与行内调用共享上下文|共享限额、独立关联、有序汇总|取消释放且跳过合并|三角色已验证|
|46-2|历史资料|同日更正版提前进入预测|截止比更正版早一微秒|命令行、预测与引用|导入丢失时刻|保留偏移并在选择版本前比较时刻|只选早版，等于截止时刻可见，晚一微秒排除|已验证|
|43-3|角色执行|不能限制单角色消耗|同时请求响应时间不同的两组资料|补查及汇总|只按任务统一限额|角色单独计次和限时，继续共用总预算|迟到事实被丢弃，同时取消释放全部名额|通过|
|43-2|角色读取|角色没有独立事实|给两个角色选择不同工具|通用分析|原实现统一预取|分开授权并按轮代查|隔离引用、重试及撤权|已验证|
|51-2|恢复报告|终点只核对原始对象|主工具连续失败后查询备用|专业流程|原演练缺少成文节点|增加模板、答复、存档与复核用例|回看原尝试且不重复调用|已验证|
|44-1|行情|同日冲突被覆盖|注入重复日期不同价格|日线与图表|字典覆盖|整组回退并标口径|不混合来源|已验证|
|45-1|预测|时间越界与基准分母偏差|加入晚于预测的事实和归档|预测、复盘|截止精度和样本条件不同|逐时刻核对并对齐可比样本|拒绝越界，基准同样本|已验证|
|46-1|知识|同日资料可能晚于预测|只提供日级发布时间|历史评价|无日内时刻|保守截至前日|不纳入当日未知资料|已验证，精确发布时间待做|
|48-12|分析前检查|资料栏、桌面摘要与发送校验不一致|周期改成零，或旧预测仍在填写的有效期内|analysis-check、31-analysis-check.json|多处独立判断，部分只检查了过期时间|共用资料校验并检查生成时间、工具版本和参数|可定位原字段，预检不创建任务|已验证|
|48-11|常用工具|按名称定位可能匹配多个工具|从首页打开同名工具之一|30-common-tools.json、common-tools|搜索只按文字匹配|首次按完整标识定位，编辑后恢复文字搜索|正确定位且保留会话、输入和其他选择|已验证|
|48-10|行情授权|重装可沿用旧授权，撤权后返回的资料仍可能被采用|排队或返回前卸载重装|29-sources.json、market-settings|只查安装记录是否存在|绑定安装版本与来源顺序，调用前与返回时复核|拒绝过期版本，丢弃迟到结果，保留其他草稿工具|已验证|
|48-9|研究首页|退出时自动保存的空表单会被当作草稿|不输入资料，移除地址片段后刷新|28-home.json、research-home|只判断是否有快照|核对内容、会话及任务状态|空表单回首页，已有会话返回分析，跨身份清空列表|已验证|
|48-8|历史报告对比|原报告只能逐份回看|同一证券跨页选择不同周期报告|27-compare.json|原摘要未保留完整比较字段|单次只读查询、按选择顺序展示|身份与任务校验、可比条件、交换列与原报告核对|已验证|
|48-6|普通模式查询|查历史前要先找自选或打开报告中心|仅有证券代码时回看报告|26-stock.json|缺少统一入口|侧栏按完整市场代码读取个人报告与自选状态|别名、同号不同市场、空结果与版本冲突|已验证|
|48-7|草稿保护|存储写入失败可能丢失旧输入|模拟浏览器拒绝写入后新建或续接|查询窗口与历史报告|写入错误未返回调用方|返回存储结果并在切换前检查|保存失败保留原草稿，成功后仅预填代码|已验证|
|48-4|报告中心|同标的多份报告难以组合查询|按证券、上海日期和分析状态筛选第二页|25-reports.json|最近研究按标的归并|新增个人报告查询与独立页面|条件组合、跨页、重载和身份隔离|已验证|
|48-5|历史兼容|损坏任务导致归属恢复中断|插入无效 JSON 再初始化|旧库启动|迁移连接条件直接解析任务|先检查 JSON 有效性|保留原记录，其他报告可读|已验证|
|50-4|结构迁移|新时间索引被判为未知对象|对当前构造器运行结构检查|升级演练|目录未提取动态 SQL|固定索引定义并登记到基础任务库|识别新库，上一版只补索引，演练不改原库|已验证|
|48-3|最近研究|会话与标的不一一对应|同标的多轮、跨页和删除原会话|24-research.json|通用任务列表含非个人记录，未按结果归并|限定本人普通主任务并先归并再翻页|删除后回退，旧报告只读，继续前核对原会话|已验证|
|48-2|普通模式自选股|关注记忆不能直接作为用户维护的清单|切换身份和模式、并发更新后重启|23-watchlist.json|通用记忆有独立的有效期与确认规则|加密保存手动清单并校验版本|隔离、冲突、预填及授权回归通过|已验证|
|47-3|每日市场复盘|只看已有报价会漏掉缺报|报价表少一只、另一只复权不符|合成行情与四份回执|缺少独立预期清单|按清单核对来源、日期、复权和价格|有效、缺报、排除合计等于清单总数，零有效时不统计|已验证|
|47-2|行业研究|样本间缺少分类与可比性核对|在同一张表混入其他行业、不同口径或重复代码|行业样本报告|此前只有行情并列模板|按目标确定行业与口径，剔除无效记录|仅两家及以上同业计算中位数，旧版结果可复核|已验证|
|47-1|自选复盘|异常样本不宜直接汇总|错开日期、重复证券、口径不明|模板|缺可比性检查|逐只列明并阻断汇总|弱证据不作涨跌统计|已验证|
|48-1|普通分析|代码无效时难以找到修改位置|工具选择中使用 DEMO.SZ|行情授权|只显示禁用原因|聚焦标的字段并保留草稿|修改后仍待明确授权|已验证|
|52-1|验证|目录指纹不一致、子进程测试报错|全量发现测试|构建与 Windows 测试|存储文件变化及隔离环境限制|重新生成指纹，隔离目录外层复测|无表结构变更，失败用例回归通过|已验证，符号链接仍跳过|

## 首轮验证

本机相对路径均以本克隆为根。打开 `.tmp/验收证据-37-52.md` 可逐个查看 39 个通过的 gstack /browse 场景、448 张 PNG 和 14 份业务 JSON。重复场景仅计最后通过的一轮。未将截图、临时数据库、测试参数、原始日志或本机验收目录纳入 Git。手机尺寸均为浏览器模拟。

|批次|Python 3.11.15|Python 3.13.6|解释|
|---|---|---|---|
|全量 discover 初跑|1367 项，1 失败、6 错误、2 跳过|1368 项，6 错误、2 跳过|运行时测试仍在补充，次数不同。多条错误是同一用例及其清理重复报错|
|子进程与本机服务|4 通过|4 通过|沙箱外单独复测。两项符号链接测试仍受系统权限限制|
|主要流程及补充回归|143、71、33、57 通过|143、71、33、57 通过|相互重叠，包含修复后目录指纹测试。不可累加为独立总数|
|合并回归|320 通过，260.496 秒|320 通过，294.054 秒|end311.log 和 end313.log，含授权、流程、模板、备份、子进程和调度|
|追加涨跌分项与运行器|20 通过|20 通过|latest311.log 和 latest313.log。Ruff 指出测试闭包引用循环变量，已绑定每组样本|

首轮全量初跑的问题均已定向复测，追加验收已重跑 discover。符号链接相关跳过位于 test_diagnostics 和 test_forecast_evaluation。Windows 进程限制不通过修改时间预算或跳过用例处理。Ruff、Python 编译、构建一致性、资源预算、Schema、运行图、命名、仓库卫生、Git 空白检查、234 个 JavaScript 语法检查、18 组 CJS 和 0.6.0 离线 wheel 见 static-end.log、wheel-end.log。

业务演练捕获 150 次请求、32 条完成、5 条取消和 871 个事件。详细场景和局限见[联合验收](workbench-51.md)。[性能记录](workbench-50.md)包含 12 万事件查询和上轮对比。新控制台没有在 8767 上运行。

## 复现步骤

使用 PowerShell 在独立克隆运行。若要重建本地环境，使用 `uv sync --locked --offline --all-extras --python 3.11`。另一个环境使用 `UV_PROJECT_ENVIRONMENT=.tmp/venv313` 和 Python 3.13。离线同步需要本机已有锁定依赖缓存。临时目录及浏览器状态由测试脚本管理。不要指向原工作区的数据目录。

```powershell
# 以下命令均从独立克隆根目录启动
$env:PYTHONPATH="$PWD\src;$PWD\tests"
$env:PYTHONIOENCODING="utf-8"
$env:TMP=$env:TEMP="$PWD\.tmp"
$p=".venv/Scripts/python.exe"
$B="$HOME/.agents/skills/gstack/browse/dist/browse.exe"
git status -sb
git log --oneline origin/main..HEAD
& .venv/Scripts/ruff check src/stock_predict_mailer src/mcp_server scripts tests
& $p -m compileall -q src tests scripts
& $p scripts/build_console.py --check --check-budget
& $p scripts/build_schema_catalog.py --check
& $p scripts/build_runtime_diagram.py --check
& $p scripts/check_repo_hygiene.py
& $p scripts/check_naming.py
git diff --check origin/main
foreach ($file in (git ls-files '*.js' '*.cjs' '*.mjs')) { node --check $file }
foreach ($file in (Get-ChildItem tests/test_*.cjs)) { node $file.FullName }
foreach ($python in @($p, ".tmp/venv313/Scripts/python.exe")) {
    & $python -m unittest discover -s tests -v
    & $python -m unittest test_control.OrchestrationTests test_analysis_experts test_a2a_knowledge test_prediction_analysis test_workflow test_forecast_tasks test_workflow_revision_runs test_workflow_tool_recovery test_workflow_browser_runner test_openapi_get test_finance_tools test_mode_isolation test_market_context test_plugin_impact test_workflow_library test_workflow_stock test_schema_planning test_openapi_mock test_workflow_research test_workflow_call_timeline test_workflow_agent_node test_workflow_tool_contract test_workspace_backup test_workflow_schedule test_workflow_chat test_crawler_jobs.ProcessTests test_crawler_service.CrawlerTransportTests.test_http_discovery_and_status -v
}
& $p scripts/run_workflow_browser.py --browse $B --case tool-recovery --case revisions --case contract-history
& $p scripts/run_workflow_browser.py --browse $B --case library --case market-context --case prediction-analysis --case viewports
& $p scripts/check_business_scenarios.py
& $p scripts/benchmark_workflow_trace.py
& $p scripts/check_installed_wheel.py --offline
```

## 本轮提交索引

|提交|内容|
|---|---|
|5049b59|能力核对与路线|
|e8b977d、59a1f45、356a5c3|执行链、画布、调用恢复|
|e78aa65、033deab|运行对照与跨视口验证|
|4088f61、f6fbd7a、5784eba|本机 GET、目录指纹与工具级引用|
|f3938cb|子任务并发与取消|
|7b7f6b3、461016a|评价与资料时点|
|debb11f、8b69fac、afd7fa8|行情降级、风险监测与自选股|
|359ebb7|演练与负载基准|
|f57cc61|普通分析标的填写与授权|

## 下一轮

下一步把已有预测归档和待观测筛选接到普通模式研究首页。按当前用户和普通模式查询，区分尚未到期、待观测和已评价，支持返回原报告。进入详情不填写或提交观测值。自动获取行业成分及市场交易日历另行推进。补齐真实设备与长时压力证据后再评估发布。真实外部接口、生产数据、邮件、正式调度与远端操作均待明确授权。

---

# 历史交接 · 2026-12-14

本地开发分支 `codex/workbench-1214`，独立克隆位于原工作区的 `.tmp/workbench-1214`。本目录是继续开发的入口。原工作区、历史发布目录和正在使用的控制台均未切换到本分支。未推送、合并或部署。测试使用临时工作区、回环地址、模拟模型、合成资料和文件模拟邮件。

[阶段路线与 23 项能力矩阵](development-roadmap.md) · [预测使用说明](prediction-1214.md) · [工具历史](tools-1214.md) · [插件规范](plugin-development.md) · [OpenAPI 说明](openapi-1214.md) · [接口增量](control-api.md)

本地证据索引在 `.tmp/验收证据.md`，含 130 张定尺寸截图链接、各场景运行明细、业务回执、测试日志、提交和文件清单。下述相对目录均以独立克隆为根。证据文件不纳入版本库。

## 15 · 审计结论

- 启动与收尾两次核对 GitHub main 为 `cda289ac3f36c65283a6d1e7f9df13778530fc67`。[GitHub CI 第 176 次运行](https://github.com/Yyk-Lqh/Stock-Research-Workbench/actions/runs/49135742692) 页面显示成功，用时 32 分 31 秒。此结论只适用于已发布的合并提交。本地运行记录在 `.tmp/results/actions.log`。
- 合并双亲为 `bcf2734494eda1b2f3611ff4114261a1fe12cda6` 与 `6609e83c8f6812ed3cd5ac6e3f69951bd181ee2f`。第二亲相对第一亲共 69 笔，合并树与第二亲相同，第一亲至合并树共 114 个文件，增加 10071 行、删除 743 行。未发现合并时的文件丢失。树相同无法证明内部逻辑没有重复，运行路径按下列专项测试复核。
- 原目录 `codex/account-pages-full-width` 位于 `3f62fdb8e46e3f12a37383682319ab3b63b5b957`，相对所核对的 main 领先 0、落后 335。开始和收尾均无暂存，218 个修改和 131 个未跟踪文件。`.tmp/publish-1213` 的 main 干净。复查过 `desktop-plugins-1213/delivery14/report.md`、`plugin-20261212`、`release-temp-1213` 及历史交付目录，未重打旧补丁。
- 8767 的监听进程为 PID 20648，Python 3.11 运行 `stock_predict_mailer.operations.launcher`，参数含 `--component console --port 8767 --poll 2`。配置指向原目录 `config/agent-example.toml`，工作区和根目录均指向原目录 `data/agent-local`，包括控制库、邮件、注册表、私有知识及快照。只读核对服务返回的 memory.js 指纹为 `b322c3e4046c75316f32ac5a602647ebb815f9c12ed56ba9afaf9c1acb32903f`，与原目录相符。模板和预测复核独立脚本在该服务返回 403，不能按最新 main 验收。未能从静态资源反推出唯一后端提交。
- 合并基线独立归档、安装和回归，`base-only.log` 共 1295 项、1293 通过、2 项符号链接权限跳过。中途系统长时间挂起，未使用该轮时长评估性能。开发环境为独立锁文件安装的 Python 3.11.15 与 3.13.6，模块从本克隆 src 加载，另在全新环境验证安装包。

## 问题登记

| 编号 | 所属模块 | 问题描述 | 复现步骤 | 影响范围 | 根因 | 修复方案 | 验收标准 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
|15.1|构建|Windows 生成脚本比预算大|按 CRLF 检出后查大小|发布检查|行尾膨胀且主题图片内嵌|固定 LF，按路径读取 WebP|保持原预算并通过主题检查|已验证|
|15.2|Schema|新增服务校验后目录过期|执行生成检查|CI|源文件摘要已变|同步目录|生成检查无差异|已验证|
|15.3|仓库检查|无仓库夹具误用上级 Git|把临时目录放检出树内|单测|Git 向上查找|限制夹具发现上界|目录内外结果一致|已验证|
|15.4|本机 HTTP|连接超时|存在系统代理时跑知识接口测试|隔离测试|回环请求进入 http_proxy|测试客户端显式关闭环境代理|直连临时服务并核对原断言|已验证|
|15.5|静态资源|工具目录停在正在读取|高负载冷启动后进入工具页|工具中心|日志显示两个脚本连接被拒绝，排队容量可能不足|扩充等待队列并发核对资源原字节|重跑工具、目录、模拟服务和预测|重跑通过，拥塞原因属推断|
|16.1|预测|非合成输入可能带入合成事实或图表|返回混合 MCP 资料|报告与下游模型|来源标记检查不完整|提交分析前拒绝不一致资料|无模型调用、报告和投递|已验证|
|16.2|复核|旧输入易带入授权|勾选通知后切换记录|邮件|预测输入和当轮动作混合|只复用预测并清空通知|复用后收件人为空|已验证|
|17.1|工具|时间、任务过滤被拒绝|组合查询历史|两种模式|查询白名单不足|限定当前身份和模式后过滤|跨日、游标、身份切换|已验证|
|18.1|插件|预检和确认间候选可变化|预检后换源字节或停用|工作区声明|原先无版本快照|核对摘要、来源及事务内状态|阻止过期确认并可单步回退|已验证|
|19.1|参数|逐字段映射预览显示空对象|映射 subject 后预览|调试和替换|只读旧 bindings|两种配置分别读取和校验|参数可见，旧图可打开|已验证，见 fields-before.log|
|19.2|画布|连续提交可能重复发起|连续两次 requestSubmit|调试及整图|异步提交期间缺少保护|提交锁和相同请求复用运行键|任务请求只发一次|已验证|
|20.1|Agent|历史缺少选择依据|查看同工具多轮调用|追踪|回执缺策略及顺序|从实际执行事件记录策略和调用序号|不展示隐藏推理|已验证|
|21.1|OpenAPI|浏览器摘要无法执行|只导入接口摘要后查工具|工作流和 Agent|无后端服务|另加本机只读规范编译及 MCP 发现|授权后调用，文件改变后拒绝|本机已验证|
|22.1|调用记录|逐字段历史缺失来源与重试序号|只读 MCP 首次失败后重试|调试和历史|分支未传 trace 与 attempt|传递来源、类型、深度与序号|保留序号 1、2，参数原文不入追踪|已验证|
|23.1|性能|历史列表读取波动|对照六轮空历史样本|交互耗时|负载敏感，未定位单一原因|记录分项耗时并安排长列表压测|多轮稳定且无漏项|待进一步验证|
|24.1|电脑端|口径表单首版需长距离滚动|1366×768 启用交易日历|预测设置|桌面沿用单列|宽屏三列，窄屏固定操作区|十尺寸对话框边界检查|已验证|

曾有中途试跑出现过系统挂起期间的超时、沙箱子进程退出超时及文件锁冲突。逐字段脱敏测试首版也误用了嵌套变量夹具，已按执行器实际的扁平引用修正。保留失败日志，不将重复执行计入新增测试数量。

## 16 至 22 · 代码与接口

| 阶段 | 代码入口与变化 | 主要验证 |
|---|---|---|
|16|workflow_templates、workflow_tools、finance_tools、prediction_catalog、prediction_review 与 prediction-basis。新增有效预测查询、13 节点模板、结构化口径、可比历史、退回和拒绝|输入校验、图表与报告、权限恢复、过期及重复确认|
|17|tool_history、tool-activity、tools-center。扩展历史过滤与统计视图|名称、最近和次数排序，模式与身份切换|
|18|plugins/github、plugin-board、plugin-details。增加声明预检和确认，保留旧安装与删除入口|本地实际导出，模拟同源更新，停用后阻止执行|
|19|workflow_contracts、workflow_values、workflow_tool_fields、desktop-workbench。调整预览、替换、参数追踪与提交保护|单节点调试、历史快照、嵌套路径和旧图|
|20|workflow_agent 与 tool_history。写入实际策略和调用序号|多轮选择、用量预算、失效授权|
|21|mcp_server/openapi_mock、mcp_presets、store 和 openapi-mock.js。新增预览与指纹确认入口|本机固定 GET、真实 stdio、工作流和回环模拟模型|
|22|tool-trace、tool-activity 与工作流快照。显示版本、契约、重试、Agent 回执和静态下游连线|原任务只读，重跑需复查权限，旧契约保留|

## 23 · 体积与交互实测

同机 gstack /browse、1600×1000、同一测试脚本和空历史、独立回环夹具。首组三次基线目录为 `run-umhzh9yp`、`run-_580pdqr`、`run-8vq0ztdm`，位于 `.tmp/base/.tmp/workflow-browser`。增加口径表单后的首组三次为 `run-t907lq84`、`run-pj8bvlzd`、`run-un9yn4ds`，位于 `.tmp/workflow-browser`。原始读数在各自的 `metrics/result.json`。先前交替采样的中间版首屏中位数为 456 毫秒。后续在同机交替复测三组。下表合并两组数据，各取六次中位数。所有目录、原始值及分组中位数见 `.tmp/results/metrics-all.json`。

| 指标 | main | 本轮 |
|---|---:|---:|
|memory.js 字节，LF|3264232|2791865|
|style.css 字节，LF|330961|331479|
|首屏已解码脚本字节|3618313|3132054|
|首屏已解码样式字节|364294|361835|
|首屏资源数|44|46|
|首屏 API 数|16|16|
|加载完成毫秒，中位数|547|497|
|工具目录毫秒，中位数|167.5|177|
|历史读取毫秒，中位数|95.5|118|
|打开画布毫秒，中位数|72|69|
|节点配置毫秒，中位数|157|75.5|

脚本去掉三个内嵌图层，按主题读取资源。服务静态白名单必须与脚本同步升级。跨工作目录的换行差异会影响实际下载字节。资源数增加两个，工具目录和历史读取中位数分别增加 9.5 和 22.5 毫秒。后续三组的节点配置中位数也从 144 增至 185 毫秒。各项波动明显，期间有其他测试并行运行。数据只反映此组夹具，不能外推为稳定加速比。

## 24 · 浏览器记录

按 `scripts/run_workflow_browser.py` 注册名单去重，分批验证 65 个场景，每项最近一次结果均为通过。升级后重点重跑受影响的模板、插件、工具目录、调试、恢复、审批及历史。未声称每个场景都在同一个最终提交重跑。

- `run-md9egix9/viewports` 包含首页、普通分析、专业分析、工具目录、调用历史、画布、节点配置和设置。`run-pj8bvlzd/prediction-analysis` 包含模板、复盘口径、预测输入、报告审批和历史选择。另有副本画布、结果截图和任务回执 `c3abfbdeac384df5834ec178be70b221`。
- 每个状态检查 1366×768、1440×900、1600×1000、1920×1080、2560×1440、1280×800、1024×768、768×1024、390×844、375×812。共 130 张 PNG，独立核对像素尺寸、测量文件、可见性及页面横向溢出。可滚动内容仍需纵向滚动。
- `run-xoovml21` 有插件详情、声明版本、主题与窄屏检查。`run-_ij4hf_7` 有冷启动复跑、工具目录、模拟服务和参数调试。`run-un9yn4ds/tool-fields/trace.png` 展示逐字段历史。`run-y5im2c0w` 包含 31 个其余场景。工具目录另查深浅主题、方向键与 Escape 焦点返回。
- 仍需逐项补全其他详情弹窗在十种尺寸、各种浏览器缩放与主题组合下的手动检验。没有将横向宽度断言计为全面可用性验收。

## 25 · 执行器联合验收

`scripts/check_business_scenarios.py` 复用实际工作流、临时数据库及回环接口。`.tmp/scenarios-ion021cn` 内 8 个测试回执覆盖八类场景。共保存 115 条选定请求、17 个完成任务、397 条事件和 69 条 node_result。请求仅包括相关路径下非 GET 请求和错误响应等选定信息，不含完整网络流量。合成回执只用于功能验证。

| 场景 | 回执名 | 实际结果 |
|---|---|---|
|1 个股行情|01-market|合成日线、字段投影、图表和输出，工作区停用后阻止调用|
|2 多工具研究|02-research|模拟模型、日线桩、合成披露文件、知识引用、证据汇总、报告与模拟交付|
|3 完整预测|03-07-review|1 条可比归档、4 组输入配对、两幅图、同一分析标识及文件模拟邮件|
|4 故障恢复|04-recovery|主工具尝试两次，备用一次，人工补充后无重复调用|
|5 权限变更|05-06-permissions|实际 stdio 发现和复核、执行、撤权拒绝、恢复后成功|
|6 历史兼容|05-06-permissions|修改端点后旧契约被阻止，新修订重新绑定并执行，旧回执保留|
|7 服务恢复|03-07-review|重建隔离控制台后预览一致，撤权 403、恢复 202、重复确认冲突，模拟投递一份|
|8 隔离|08-modes、08-owners、08-workspaces|同一控制台不同身份和模式，以及两个同时运行的工作区，核对任务、触发器、模型、MCP、知识、报告、外来身份和历史可见性|

预测专项另一轮运行的原始请求、HTML、渲染选择和历史在 `.tmp/results/prediction-3-7`。浏览器、业务脚本与专项测试各自使用新夹具，任务 ID 不相同。现有共享配置按照工作区生效，个人身份、模式和当轮授权另行检查。未把工作区共享设置当成各用户独占配置。

## 自动化检查

- Python 3.11.15 分三组按测试文件分配，374、512、430 项合计 1316 项。已核对唯一测试标识与完整发现集合相同。1314 项通过，2 项因当前账户无创建符号链接的权限跳过。分组日志为 `.tmp/results/release311-0.log` 至 `release311-2.log`。
- Python 3.13.6 的一次完整发现运行包含当时的 1313 项，随后对新增用例与变更模块补跑 22、58、2 项。按测试名去重后覆盖现有全部 1316 项，1314 项通过、2 项跳过。详见 `py313.log`、`313typed.log`、`313changed.log`、`additions313.log` 和两版的 `.tmp/results/case-coverage.json`。
- 两项环境跳过涉及诊断工具访问工作区外数据库、归档和锁的符号链接保护。未删除或放宽测试。Windows 以外平台没有在本机重跑。
- Ruff、Python 编译、222 个受版本管理的 JS/CJS/MJS 文件语法检查、14 个 Node 测试脚本、控制台构建一致性、资源预算、Schema Catalog、Runtime Diagram、仓库规范、命名和 Git 空白检查均通过。详见 `.tmp/results/static-release.log`。
- 正式 wheel 0.6.0 在隔离 Python 3.11 环境离线构建安装并通过资源及运行检查，见 `.tmp/results/installed-release.log`。没有替换用户环境中的包。

## 复跑与交接

使用隔离克隆和未占用的夹具端口。以下命令不会启动 8767。

```powershell
uv sync --locked --all-extras --python 3.11
$B = "$HOME/.agents/skills/gstack/browse/dist/browse.exe"
.venv/Scripts/ruff check src/stock_predict_mailer src/mcp_server tests scripts
.venv/Scripts/python -m compileall -q src tests
.venv/Scripts/python -m unittest discover -s tests -v
.venv/Scripts/python scripts/build_console.py --check --check-budget --stats
.venv/Scripts/python scripts/build_schema_catalog.py --check
.venv/Scripts/python scripts/build_runtime_diagram.py --check
.venv/Scripts/python scripts/check_repo_hygiene.py --include-untracked
.venv/Scripts/python scripts/check_naming.py
.venv/Scripts/python scripts/check_installed_wheel.py --offline
.venv/Scripts/python scripts/check_business_scenarios.py
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B
git diff --check 4b825dc642cb6eb9a060e54bf8d69288fbee4904 HEAD
git diff --name-status cda289a HEAD
git log --reverse --oneline cda289a..HEAD
```

后续[工具中心增量验收](workbench-26.md)覆盖历史统计、大目录分页、调用数量摘要和单工具引用范围。[第 27 阶段](workbench-27.md)已做预测输入错误定位、工作流引用差异和多身份性能复测。[第 28 阶段](workbench-28.md)已验证日历导入、复盘口径摘要、授权范围内的契约指纹、定位及并发预测后的停服恢复。[第 29 阶段](workbench-29.md)已验证同名 MCP 工具重新绑定、撤销、保存与重跑。[第 30 阶段](workbench-30.md)已按身份与流程版本保存受限字段摘要，并在原工具重绑前展示顶层输入输出、类型及必填变化。[第 31 阶段](workbench-31.md)已验证任意两个保存版本的节点、连线、绑定和字段只读对比，包括跨页、反向查看、重试与过期响应处理。[第 32 阶段](workbench-32.md)已支持下游影响静态分析、条件提示和工具字段复核。[第 33 阶段](workbench-33.md)已验证只读路径切换、同名节点定位、条件入口与多路汇合。[第 34 阶段](workbench-34.md)已按身份和保存版本核对任务、节点状态、分类出口和工具参数读取证据。[第 35 阶段](workbench-35.md)已支持从专业模式调用详情和插件近期调用定位至保存版节点，并区分单次尝试与任务内节点状态。[第 36 阶段](workbench-36.md)已验证同节点重试、分流、Agent 调用顺序和记录缺口，并修复 Windows 恢复目录重命名偶发失败。下一步在历史运行中从异常出口定位到备用节点的实际调用。外部代码执行、真实 OpenAPI 写入、付费模型、正式投递、部署与发布均未开展。详见路线表。
