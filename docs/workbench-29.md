# 第 29 阶段 · 原 MCP 工具重新绑定

2026-12-14 · `codex/workbench-1214` · 基线 `f721003` · [上阶段](workbench-28.md)

## 操作和校验

在工具中心对变更后的服务完成「测试与发现」和只读工具复核。进入专业画布，打开旧版流程，执行流程校验。若显示「契约失配」，在工具依赖中点「重新绑定」。逐项核对当前指纹、参数来源、输入输出和下游引用，再点「应用并重新校验」。保留原工具、参数与连线。草稿可撤销、重做，只有显式保存才产生新版本。要改用另一工具仍点「替换工具」。

工作区发现缓存只保留当前字段，旧版图只锁定指纹，无法从指纹推导旧字段。界面明确提示该限制。整对象参数、模型生成参数和未声明结构仍需运行时校验。旧图没有有效指纹、工具停用、未复核、缺少本轮选择或只读权限时，不会通过这条路径写入新指纹。内置行情不走 MCP 重新绑定流程。

| 编号 | 所属模块 | 问题描述 | 复现步骤 | 影响范围 | 根因 | 修复方案 | 验收标准 | 当前状态 |
|---|---|---|---|---|---|---|---|---|
|29.1|工具契约|发现新版后无法原地修复旧版|打开已锁定旧指纹的工具|专业流程|界面排除原工具，预检要求两个不同工具|显式重新绑定，校验旧指纹与当前已复核定义|仅失配时允许，拒绝缺少复核、未改变、停用与错误输出类型|通过|
|29.2|画布|复核后契约仍可能再变|检查完成后模拟变更，再确认|草稿完整性|首次预览可能过期|重读目录并复验完整草稿、指纹和依赖修订值|取消或竞争失败不写入，成功可撤销且不会自行保存|通过|
|29.3|小屏|复核说明下方的按钮需要滚动|将预览切换至手机视口|触控操作|长说明与校验信息共享弹窗|聚焦复核区，保留弹窗滚动|1366×768、390×844 下滚动后按钮中心可命中|浏览器模拟通过|

## 实现与接口

- `3bb9af8` 调整 `control/workflow_contracts.py`，补充 `tests/test_workflow_contracts.py` 和 `tests/test_workflow_tool_contract.py`。`POST /api/workflows/tools/replacement` 沿用 `graph`、`node`、`before`、`after`。原工具重绑要求额外的 `rebind: true` 且前后工具完全相同。普通替换仍要求不同工具。预览只读取本地定义，返回 `current_contract`、`revision`、字段、引用、警告及阻断问题。预览不会发现服务、执行工具或保存图。
- `fd829b2` 更新 `web/workflow-links.js`、`modules/workflow-binding-preview.js`、`modules/desktop-workbench.js`、生成的 `memory.js`、`tests/test_workflow_binding_preview.cjs`、`tests/browser_plugin_details.js` 及 `scripts/run_workflow_browser.py`。确认时复查工具目录、修订值和完整指纹。仅修改选中节点的对应契约，后端保存和运行仍独立检查。

## 验收

- Python 3.11 和 3.13 分别通过 45 项定向测试。补强输出类型检查后，两版各复跑其中 20 项工具契约用例并通过。包含本地 stdio 服务配置变更、重新发现与复核、预览、保存新版本、历史版本保持不变及新任务执行。
- gstack `/browse` 的 `run-9tcpcn8a` 通过 Agent、参数表单、插件详情和资源观测。补强后 `run-j1o5kae9` 复跑插件详情与资源观测。浏览器用合成旧指纹草稿验证取消、过期响应、重新校验、显式保存和运行。最终任务 `e3aa879e9ec04f2aa97ccc4e07c2d8d1` 完成。桌面与移动截图见独立克隆 `.tmp/验收证据-29.md`。
- `.tmp/scenarios-v004g65l` 内 8 组业务演练通过，记录 116 次请求、17 个完成任务及 397 条事件。与上阶段相比，新增请求来自 stdio 场景中的重新绑定预检。
- Ruff、Python 编译、227 个脚本语法检查、16 个 Node 测试脚本、资源预算、数据库目录、运行图、命名、仓库卫生和 0.6.0 离线安装包验证通过。未执行全仓 Python 测试。
- 资源观测仍为 47 个资源、16 次 API 请求，脚本 3151428 字节，增加 1230 字节，样式 363494 字节不变。单次加载 300 毫秒，工具目录 40 毫秒，历史 50 毫秒，画布 29 毫秒。仅供本机复测对照。

## 复现和下一步

```powershell
.venv/Scripts/python -m unittest discover -s tests -p test_workflow_contracts.py -v
.venv/Scripts/python -m unittest discover -s tests -p test_workflow_tool_contract.py -v
node tests/test_workflow_binding_preview.cjs
.venv/Scripts/python scripts/run_workflow_browser.py --browse $B --case plugin-details --case agent --case tool-fields --case metrics
.venv/Scripts/python scripts/check_business_scenarios.py
```

下一步在用户明确保存新版本时，为已复核的工具保留有界、脱敏的字段摘要，供后续对照必填字段和类型差异。旧版本继续显示指纹和资料缺失提示。先验证身份隔离、字段脱敏、版本兼容和存储增长。真实外部服务、真机触摸、正式投递、部署和远程发布均未执行。
