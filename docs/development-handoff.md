# 工作台交接与验收 · 2026-12-14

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
$B = 'C:/Users/31459/.agents/skills/gstack/browse/dist/browse.exe'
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
