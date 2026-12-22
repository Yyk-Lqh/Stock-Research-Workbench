# 使用指引审计与验收

最新章节入口见[工作台使用指引](console-workbench.md#使用指引)。本页按时间保留各轮验证记录，最近一轮见[角色与专家联用](#2026-12-21-角色与专家联用)。

基线为 `codex/account-pages-full-width` 的 HEAD `3f62fdb` 加当时已有的工作区改动。通过左侧头像菜单打开使用指引。用独立临时工作区、合成资料、Mock 模型及 gstack 浏览器。没有修改实际工作区的资料、流程、账户或配置。

## 修改前审计

| 优先级 | 指引章节或入口 | 现有表现与复现步骤 | 用户影响 | 证据位置 | 优化方案 | 验收标准 |
| --- | --- | --- | --- | --- | --- | --- |
| P0 · 已确认缺陷 | 最近任务 | 专业模式点「查看最近任务」，最近记录若属于普通模式，按钮留在原页 | 进度与报告不可达 | 原指引和 `DesktopRecords.openDetail`，基线点击仍为 `#overview` | 查普通主任务，按钮明确切换为普通模式后打开 | 专业模式可通过指引打开普通记录，返回恢复原模式 |
| P1 · 已确认缺陷 | 就绪检查 | 无报告产物的历史任务可计为「已完成」步骤，失败态只有「暂未读取」 | 无法判断报告是否存在，恢复路径不明确 | `before-professional.png`、`before-config-error.png` | 分开模型、资料与任务产物。独立读取与反馈 | 成功、空、加载失败和无产物可区分，说明始终可读 |
| P1 · 已确认缺陷 | 专业快捷入口 | 「打开画布」实际打开流程目录 | 找不到所说的画布操作 | 基线入口落在 `#workflow-catalog` | 区分流程目录、当前画布、流程对话 | 三个入口的名称、目标和模式一致 |
| P1 · 内容缺口 | 快速上手与报告 | 示例填入资料并另开会话，原文没有完整发送、观察和回看步骤 | 初次使用容易停在示例准备或不知道如何从历史找结果 | `before-first.png`、`before-sample.png` | 按普通模式实际动作写入门流程 | 工作台与任务记录打开同一份报告 |
| P1 · 内容缺口 | 共用模块与问题排查 | 旧页只有四项混合步骤，模块缺少具体入口、条件、结果和恢复动作 | 查找具体问题时需要离开指引试找 | 基线页面、大厅、设置、知识库、专业文档和 API | 增加 10 个任务章节和按症状的排查章节 | 快捷入口可达，真实操作与文字一致 |
| P2 · 体验改进 | 目录、手机与返回 | 单页无章节定位，跨页返回失去上下文 | 窄屏长内容难找，回看操作需重新定位 | `before-narrow.png`、共享导航 | 桌面目录、手机选择、章节哈希和焦点 | 前进、后退和刷新均恢复对应章节，390 px 无横向溢出 |

## 分批实施

1. **分析与报告主路径**。保持现有示例准备、手动发送、任务及报告接口。普通模式就绪检查读本轮可选模型、普通工作台草稿和最新普通主任务。历史产物存在时才提示可查看报告。验证示例保留原会话草稿，普通记录和专业历史按模式读取。
2. **模块内容**。采用任务、入口、准备、步骤、完成标志和遇到问题的统一结构。加入专业本地回显流程，补齐邮件、知识库、工具、设置、记忆、个性化。复用原导航和表单。专业示例不依赖外部模型或数据。
3. **查阅体验**。保留 `#overview` 作为快速上手，其他章节使用 `#overview/<章节>`。返回和刷新恢复章节，键盘选择聚焦章节标题。使用项目现有样式变量和背景层。指南阅读独立于配置请求。

就绪检查的模型来自模式内选择、主 Agent 模型及默认模型，顺序与工作台一致。已启用且具有价格配置的外部模型可进入准备阶段，连接仍由「测试连接」确认。草稿检查显示是否有保留内容，输入合法性由分析工作台在发送时核验。最近任务使用现有任务记录接口按普通模式读取，排除子任务与单节点调试。配置和任务失败各自显示回执。指引沿用现有服务端接口和历史数据。

## 验收

### 从实际入口执行

- 从头像打开指引，按普通示例创建独立会话，确认原草稿保留。手动发送后查看真实任务进度，在工作台打开报告，从任务记录搜索同一任务并打开同一结果，返回保留筛选和焦点。
- 从专业章节打开目录，按文案建立「用户输入 → 输出」的变量流程。选择开始节点的 `message`，保存节点并校验，保存流程版本，重新打开后运行。以「本地流程验收」核对同步输出与按名称搜索的执行历史。
- 检查知识库、工具中心的 MCP 页签、模型服务、邮件与授权、个人资料、记忆管理、界面主题、地球仪、画布与流程对话落点。回退保持正在阅读的章节，前进重开目标。模型配置失败和任务失败用合成响应验证。真实的无报告历史夹具显示「已完成 · 当前无可读报告」。
- 窄屏用章节选择器打开常见问题，焦点进入标题。390 px 深色和「泳池漂流」背景均无水平溢出。刷新专业章节后地址和选中态恢复。地球仪切换旧金山后显示「已定位到旧金山。」。
- 从指引打开记忆管理。第一次有记忆的独立分析报告为简版，并出现召回事件。在页面关闭并保存后，新建会话的报告回到标准版，执行记录无长期召回。结果在 `.tmp/guide-qa/memory-disabled.json`。

### 命令与结果

| 项目 | 命令和结果 |
| --- | --- |
| 构建 | `python scripts/build_console.py` 和 `python scripts/build_console.py --check --check-budget` 通过 |
| 普通运行时 | `node --test tests/test_standard_console_runtime.cjs` 通过 |
| 后端回归 | PowerShell 设置 `PYTHONPATH=tests;src`，运行 `python -m unittest test_memory test_mode_isolation test_workflow -q`，最终 39 项通过。一轮触发器隔离遇到 Windows 回环连接中断，完整重跑通过 |
| 指引浏览器 | `python tests/browser_console_fixture.py --port 8965 --mock-delay 1` 启动。gstack 打开对应地址并运行 `eval tests/browser_usage_guide.js`，四段通过 |
| 相邻工作流 | `python scripts/run_workflow_browser.py --case mode-isolation --case input --case knowledge-multi`，三项通过 |
| 相邻设置 | 账号菜单、设置搜索定位、个人资料、前进后退及窄屏回归通过 |

截图和浏览器回执在 `.tmp/guide-qa`。前后首屏为 `before-first.png` 和 `after-start.png`，另有 `after-workflows.png`、`after-narrow-dark.png`、`after-narrow-background.png`、`after-config-error.png`。主路径回执为 `goal-browser.json`，后端为 `core-final.log`。工作流回归在 `.tmp/workflow-browser/run-2devc2om`，相邻设置在 `.tmp/account-pages-browser`。

## 剩余验证

模型、邮件与知识资料使用本地 Mock 或合成回执。真实模型凭据、SMTP 或远端 MCP 邮件验收、外部文档源和读屏器组合需独立环境复验。部分专业流程只返回文本或结构化数据，报告入口随实际产物提供。

## 2026-12-11 补充

- 从指引搜索可查看匹配章节中的一段内容。输入可使用中英文标点分隔词语，Escape 清空查询并保留焦点。查「模型已删除」可找到按症状排查中的实际恢复步骤。
- 就绪检查区分模型未选择、已删除、已停用和缺少配置，也识别只填写模型版本、置信度等内容的草稿。离开示例的发起章节后，较晚到达的会话创建回执不会改变当前页面或覆盖原草稿。
- 「最近普通任务」直接进入普通任务详情。浏览器后退一次即可回到指引并恢复原分析模式。知识库章节分别说明召回测试、汇总证据和经确认的模型回答。
- 从指引搜索打开章节，按浏览器后退可继续原搜索。从章节打开快捷入口后再返回，浏览器会恢复离开时的滚动位置与按钮焦点。

用 `python scripts/run_workflow_browser.py --case usage-guide --case usage-guide-narrow` 复跑桌面普通分析、专业流程、快捷入口、延迟响应，以及 390px 深色搜索和章节历史。用例在一次性工作区执行，报告使用本地 Mock。

## 2026-12-20 全模块更新

从 `1d7ccd9` 建立独立工作树。原指引的 12 个章节地址全部保留，现有 6 组共 32 章。打开「头像菜单 → 使用指引」可从合成示例开始，或搜索页面、操作、错误提示和节点标识。阅读指引不提交任务。

### 问题和修正

| 复现现象 | 原因和处理 | 复验方法 |
| --- | --- | --- |
| 本机 Ollama 提示缺密钥，外部主 Agent 被当成无模型 | 原就绪检查对不同服务使用相同的密钥条件。现在按本轮选择、主 Agent 和默认配置读取模型，并复用模型目录的分析可用性判断 | 切换本机、外部和 Mock 配置，检查就绪提示与按钮落点。配置读取失败时正文和最近任务仍可查看 |
| 找不到预测复盘、报告对比及部分专业节点 | 原页面把多个流程放在同一章，缺少入口和完成标志。现在分别说明分析前归档、到期观测、评估回执与历史表现，并为每类节点标记对应说明 | 逐个比对后端目录和前端节点库。查找 `market_breadth` 应定位到「市场涨跌分布」 |
| 查「导入预测」先看到错误排查，查「下载报告」无结果 | 原搜索只按章节文字匹配。现在优先识别具体步骤的别名和节点标识，展示匹配段落 | 试搜「导入预测」「下载报告」「观测 CSV」和「模型已删除」，检查摘要、定位与后退 |
| 切章保留了上一章的滚动位置，目录移走后键盘焦点不可见 | 切章时定位到正文开头，按「返回目录」时让当前项进入可见区域。浏览器后退仍使用离开时的阅读位置 | 在 320 像素窄屏切章，在桌面滚动目录后使用章末按钮，检查选中项、焦点和位置 |

### 验证范围

- 普通模式从快速上手创建独立示例会话，手动发送后分别从工作台和任务记录打开报告。专业模式按正文搭建、校验、保存并运行两节点回显流程，从记录核对结果。
- `usage-guide-catalog` 在 1366 × 768 逐一打开 32 章，按 32 个节点标识和 24 组查询检查摘要及定位，并逐个打开 57 个模块快捷入口。核对模式、实际页签或面板、后退与焦点恢复。工具中心 8 个页签和设置 8 个面板均有入口。
- `usage-guide-compact` 在 320 × 740 深色界面检查全部章节、检索、触控位置、标题焦点和横向溢出。原有桌面及 390 × 844 回归覆盖前进、后退、刷新和延迟响应。
- 在独立合成数据预览中额外检查 73 个搜索词，以及 1440、1024、768、760 和 390 像素宽度下的全部章节。各尺寸都能选中目标章节，正文无横向溢出。

### 复测

在仓库根目录、已安装项目依赖的 Python 环境中运行。浏览器脚本使用 gstack `/browse` 和一次性本机工作区。

```powershell
$env:PYTHONPATH = "src;tests"
python scripts/build_console.py --check --check-budget
python -m unittest test_usage_guide test_workflow_browser_runner test_model_directory test_mode_isolation test_control test_forecast_console test_memory test_workflow -q
$cases = Get-ChildItem -Path tests -Filter 'test_*.cjs' | Select-Object -ExpandProperty FullName
node --test $cases
python scripts/run_workflow_browser.py --case usage-guide --case usage-guide-narrow --case usage-guide-catalog --case usage-guide-compact
```

Python 3.11 和 3.13 各通过 157 项相关测试，Node 通过 26 项测试。控制台产物与源码一致，资源体积在现有预算内。工作台文档中的 32 个指引地址与页面目录一致。

浏览器分批执行的 40 个不同场景均通过，包含 4 个指引用例和 36 个关联模块用例。运行目录下的 `run.json` 记录结果，`summary.json` 记录各场景回执。

| 本次运行目录 | 场景数 | 内容 |
| --- | ---: | --- |
| `run-m8jatgjr` | 4 | 普通示例、专业回显、章节与搜索、跨页返回、窄屏和全部快捷入口 |
| `run-xerhykfx` | 10 | 专家准备、行情、分析前检查、预测导入、评估恢复、报告对比等 |
| `run-imlcthmf` | 11 | 流程目录与回放、模式隔离、工具、模型、知识检索等 |
| `run-83ztezx6` | 15 | 自选股、研究首页、报告中心、观测预览、插件、主题与专业节点等 |

本轮工作树的浏览器回执位于 `.tmp/workflow-browser/run-m8jatgjr/summary.json`。同目录的 `usage-guide-catalog/guide-start.png`、`usage-guide-catalog/market-node.png` 和 `usage-guide-compact/guide-observations.png` 分别记录快速上手、节点定位和窄屏观测步骤。临时截图和日志不纳入版本库，复测时脚本会输出新的路径。

变更分为就绪检查修复 `94fe2f1`、章节与节点检索 `1d4cfdb`、搜索别名与导入说明 `9f90dff`。本轮验证使用合成数据和本机模拟服务，未连接真实付费模型、外部邮件通道或用户私有资料，未替换正式服务。

## 2026-12-21 节点手册与画布跳转

### 在控制台复现

1. 在「使用指引 → 专业模式 → 节点使用手册」查找节点。直接地址是 `#overview/nodes`。原来的分类摘要仍可读，点节点名称进入详解。
2. 在画布选条件分支，点「设置」「上次运行」右侧的「节点说明」，核对地址为 `#overview/node-logic/branch`。先读输入和端口，再按示例验证 IF、ELIF 和 ELSE。点击「返回流程画布」或使用浏览器后退，确认仍在原节点且未应用的编辑仍保留。
3. 分别打开变量流程的 Agent 和预测流程的主分析。核对前者可选择上游变量，后者提供预测上下文说明。在系统分析流程的运行图中点三种复核卡，分别核查判断、引用与排除原因。
4. 打开「股票综合研究」。普通人工审核对应人工介入。确认邮件发送、填写收件邮箱和发送研究邮件均对应专用的交付步骤。只查看指引无需发送任何内容。

### 覆盖与修复

旧版详情面板按少数节点类型拼接站外地址，其他卡片缺少对应入口。现由指引目录提供标题和路径，按流程、入口配置、表单用途与运行角色选择站内页面。44 页包括 32 种执行节点、3 种自动入口、5 种同名节点用法、3 种复核角色和 1 页历史兼容说明。完整地址见[手册页矩阵](professional-node-matrix.md#从节点能力查操作说明)。

- 33 个章节地址和 44 个详情地址与文档逐项相符。桌面实点 58 个快捷入口。深色 320 像素视口也遍历全部文章、相邻页和搜索结果。精确查询节点标识优先展示用途和输入，查「节点说明」进入目录。测试还覆盖复制示例、拒绝剪贴板访问后的手动复制、关联页阅读位置、无效节点回到原分类。
- 在桌面和手机宽度分别从 41 种可编辑或旧版卡片场景打开说明，核对同一标签页、链接命中、焦点、草稿和选中节点。另在合成任务及刷新后的运行快照中核对 3 种复核角色。回放后事件数量未增加。
- 直接用节点执行逻辑验证手册中的两份合成表。营收样例的两家同业中位数为 9%，目标高出 3 个百分点。涨跌样例得到一涨一跌，移除第二条报价后变为部分覆盖且缺报 1 家。
- 流程对话中，输出可能先于终态操作出现。输入回归改为等待「在画布查看本次运行」可用，随后从完成记录打开输入说明并返回。复核回执在返回画布时重新渲染，测试读取新面板并核对原角色、证据和只读状态。

### 验收记录

在独立工作树分支 `codex/usage-guide-refresh` 上完成，基线为 `b2fb186`。功能提交 `deef760`，逐节点与回放测试 `fbc99f4`，专用邮件表单定位 `ea7d6c0`。沿用上一节 Python 和 Node 命令，Python 3.11、3.13 各通过 159 项，Node 通过 26 项。控制台构建产物与源文件一致，未调高资源预算。gstack `/browse` 分批核对 38 个不同场景，按每个场景最后一次执行统计均通过。

| 运行目录 | 核对内容 |
| --- | --- |
| `run-hhf0i2fz` | 16 个画布与节点场景，含两种主题各 10 种尺寸、草稿保护、旧卡迁移和数据节点 |
| `run-ro3gz63v` | 预测面板、复核回执与报告投递确认 |
| `run-rxs3psch` | 4 个使用指引场景，含目录、搜索、返回和窄屏 |
| `run-j_9gcj_g` | 知识、Agent、LLM、触发、模式隔离和回放等 11 个场景通过，输入场景遇到上述时序问题 |
| `run-2yqkre41` | 修正后输入、系统预测、桌面和手机说明往返均通过。系统预测合成回执含 1 次工具调用、2 张图、49 条事件，仅本机模拟交付 |
| `run-ok83sb1i` | 专用邮件表单、流程对话、桌面和手机逐卡往返、两种宽度目录共 6 个场景通过 |

本机 8979 预览另在 1440、1024、768、760 和 390 像素宽度核对 33 个章节与 44 页手册，逐页检查标题、焦点和横向溢出。复核记录位于 `.tmp/guide-verify-b92w3bjo/summary.json`。

本地运行记录在 `.tmp/workflow-browser/<运行目录>/summary.json`。截图示例包括 `node-help/help-database.png`、`usage-guide-catalog/node-directory.png` 和 `usage-guide-compact/manual-code.png`。使用本机模拟服务和合成资料，未向外部收件人投递，未部署正式服务。截图与运行数据留在临时目录，复跑后会产生新的运行目录。

```powershell
python scripts/run_workflow_browser.py --case usage-guide --case usage-guide-narrow --case usage-guide-catalog --case usage-guide-compact
python scripts/run_workflow_browser.py --case node-help --case node-help-compact --case input --case node-prediction --case stock-research
```

## 2026-12-21 模型参数与邮件回执

在隔离工作区用 gstack `/browse` 跑指引和节点说明。桌面与 320 像素深色视口遍历 35 章、44 页手册和 32 个节点标识。桌面逐一进入 64 个快捷入口，检查目标、模式和后退焦点。

- 从五类模型节点进入参数说明，核对模型来源、覆盖开关、同步范围和运行记录。搜索「共享模型配置」时，短摘要须保留「同一画布」这个条件。搜索「参数不生效」并按 Enter，页面应定位到保存与验证步骤。
- 两种邮件交付节点均可查发信设置与回执。搜索「收不到邮件」应定位到查收说明。分别打开普通与专业任务记录后返回，检查阅读位置和当前模式。
- 浏览器用例只用本机模拟服务和合成资料。复跑不需要配置真实邮箱或模型凭据。

```sh
python -m unittest discover -s tests -p "test_usage_guide.py" -v
python scripts/run_workflow_browser.py --case usage-guide --case usage-guide-narrow --case usage-guide-catalog --case usage-guide-compact
python scripts/run_workflow_browser.py --case node-help --case node-help-compact --case model-controls --case model-controls-compact --case model-controls-320
```

## 2026-12-21 角色与专家联用

普通模式新增「角色、专家与工具联用」一章。在 `#overview/collaboration` 可以按步骤把行情交给预测角色，把财报留给专家按需查询，再从报告核对各自引用的资料。

- 使用隔离工作区、合成预测、测试模型和本机只读工具验证分工与回执，不需要真实账户、模型密钥或邮件授权。
- 桌面和 320 像素深色页面均可遍历 36 章、44 页节点手册和 32 个节点标识。桌面逐项核对 69 个快捷入口及返回位置。
- 搜索「没有分工选项」「专家没有调用工具」或工具错误码可定位对应说明。按回车可直接到达匹配段落。
- 通过「配置角色授权」「核对模型能力」「打开 MCP 服务」「选择分析专家」分别进入对应面板，通过「回普通模式分析」返回普通模式。

复验命令

```bash
python -m unittest discover -s tests -p "test_usage_guide.py" -v
python scripts/run_workflow_browser.py --case usage-guide --case usage-guide-narrow --case usage-guide-catalog --case usage-guide-compact
python scripts/run_workflow_browser.py --case role-settings --case role-settings-compact --case role-collaboration --case finance-context-mcp
```
