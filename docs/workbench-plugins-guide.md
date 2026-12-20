# 用本地样例验证插件、MCP 和 OpenAPI

维护行情工具时，先用合成输入跑通一次升级与回退。你可以检查旧参数有没有失效、旧授权有没有被误用，以及撤权后还能否核对历史。这份指南沿用仓库里的导出清单、价格计算工具和 OpenAPI 规范。

## 先跑一遍完整流程

在已按锁文件安装项目的开发副本根目录打开 PowerShell。使用 Python 3.11 或以上版本。OpenAPI 适配器会启动隔离模式的子进程，解释器需要能直接导入本项目。缺少依赖时按[开发环境说明](plugin-development.md)准备环境。

```powershell
$python = (Resolve-Path -LiteralPath .venv/Scripts/python.exe).Path
& $python -I -c "from mcp_server import openapi_mock; from stock_predict_mailer import __version__; print(__version__)"
if ($LASTEXITCODE) { throw "请检查项目是否已安装到这个虚拟环境" }
& $python tests/test_workbench_plugin_lifecycle.py
if ($LASTEXITCODE) { throw "工具生命周期演练失败" }
```

[演练脚本](../tests/test_workbench_plugin_lifecycle.py)创建临时工作区和随机端口的本机控制台，使用真实的 MCP 标准输入输出协议。它只修改临时副本中的 YAML 和授权设置，退出后回收临时工作区。运行时无需启动个人控制台、提供模型密钥或配置真实行情。

通过后，测试输出 `OK`，标准输出另有可保存的 JSON 回执。按顺序检查以下内容。

| 回执字段 | 预期值 | 说明 |
| --- | --- | --- |
| `tool` | `demo_quote` | 三个流程版本沿用同一工具名。 |
| `history_after_revocation` | 三条记录都带有 `synthetic: true` | `data.close` 依次为 12.5、13.75、12.5。只有第二条带有 `data.sample`，值为 `v2`。 |
| `first_binding_calls` | 2 | 第一版和回退版共用原绑定，第二版使用新绑定。 |
| `other_user_status` | 404 | 另一身份无法查看该次工作流历史。 |

需要留存回执时，在开发副本中把脚本标准输出重定向到一个新的文件。不要把配置目录、身份密钥、发现令牌或请求头附到报告里。

## 同一条工作流怎样切换版本

样例来自[内置 OpenAPI 规范](../src/mcp_server/openapi_example.yaml)。例子中 `demo_quote` 的输入如下。

```json
{"symbol":"DEMO.SZ","days":3,"X-Region":"demo"}
```

`symbol` 是必填路径参数，`days` 是整数查询参数，`X-Region` 是请求头。固定示例会给出 `GET /quotes/DEMO.SZ?days=3` 对应的请求说明和合成结果。它不会按规范里的服务器地址发起外部查询。

| 步骤 | 在工具中心和画布中的操作 | 核对点 |
| --- | --- | --- |
| 1. 开发和预览 | 将样例复制到本机临时目录，保留一份未经改动的原始文件。预览副本。 | 检查路径、必填字段、`input_types` 和 `output_paths`。例如 `data.close` 应为数值。预览不会创建服务。 |
| 2. 安装 | 确认同一文件的预览摘要并导入。 | 新建服务的 `allowed_tools` 为空。文件或目标变化后，旧摘要会触发 `CONFIG_CONFLICT`。 |
| 3. 授权和复核 | 在“测试与发现”核对工具输入、输出、用途。只为 `demo_quote` 选择 `read`，用本次发现记录完成复核。随后在主 Agent 中选择 `服务ID:demo_quote`。 | 在本例中，完成发现并配置只读、尚未复核时，直接调试仍会返回 `PERMISSION_DENIED`。 |
| 4. 调用 | 流程依次连接开始、工具、输出。证券代码取自 `start.message`，其余两个参数填固定值。输出节点取 `quote.value`。 | 提交 `DEMO.SZ`，检查 `synthetic` 和 `data.close`。保留这次的版本和任务回执。 |
| 5. 变更 | 从主 Agent 移除原绑定，清空该工具的服务授权。只改临时副本，把 `days` 上限从 5 改为 4，增加字符串字段 `data.sample`，把示例改为 13.75 和 `v2`。 | 原文件摘要失效。重新预览、导入，获得新服务 ID。旧版本的发现令牌不能用于新服务。 |
| 6. 重新复核 | 按第 3 步核对新契约，重新选择工具并将同一工作流保存为新版本。 | `days=5` 会返回 `INVALID_TOOL_DATA`。用 3 再运行，得到第二条回执。 |
| 7. 回退 | 移除新版主 Agent 绑定和工具授权。用备份恢复原路径下的原始字节，再次预览和导入，重新发现、复核、授权并保存工作流。 | 同一解释器、路径、模式和文件内容复用原配置，`created=false`。原配置此前已撤权，导入后仍无权限。完成复核后再次运行，得到 12.5。 |
| 8. 撤权与审计 | 清除恢复版的主 Agent 绑定和服务只读授权，再查看三个流程版本。 | 两个服务均拒绝直接调用，原身份仍能读取原回执。切换身份或从专业模式切至普通模式后，不能混入之前的调用记录。 |

**回退配置时保留原始字节。** 重新序列化 YAML 或添加空行也可能改变摘要。独立维护两个文件时保留各自的路径、摘要和服务 ID。每次上线先确认实际绑定，别只看工具名称。

## 替换成自己的工具

| 希望实现的功能 | 从哪里开始 | 独立验证 |
| --- | --- | --- |
| 用现有收盘序列计算指标 | [价格工具](../examples/price_tools.py)和[开发教程](plugin-development.md) | `test_price_tool_example` 通过真实子进程校验 5 个合成点的最大回撤为 25%，五点均值为 103。 |
| 映射 HTTP 接口字段 | [OpenAPI 本机查询教程](openapi-1214.md)和[字段测试](../tests/test_openapi_mapping.py) | `test_openapi_get` 启动临时回环服务，校验目标和撤权。固定示例与本机 GET 都标记为合成数据。 |
| 对已获授权的快照更换导出格式 | [声明式导出教程](plugin-development.md)和[版本测试](../tests/test_plugin_versions.py) | `test_plugin_versions` 实际写出 JSON 和带 BOM 的 CSV，检查停用、回退、重新启用和卸载。 |

### MCP 工具

在自有副本中沿用 `examples/price_tools.py` 的类型声明、参数检查和 `@app.tool` 用法。只有确实无写入的函数才声明只读。服务使用标准输出传输协议消息，诊断信息应避免包含输入、凭据和私有路径。仅在可信开发机启动审查过的程序，`stdio` 子进程拥有本机账户权限。

发现后，服务端只读授权、契约复核、主 Agent 授权和个人安装各自生效。工具调试成功后，还要用目标身份和工作流实际运行。普通模式按个人安装和当轮选择确定可用范围。旧服务缺少发现记录时，兼容路径仍会校验允许列表和现场输入结构，维护时应补做发现与复核。

服务端用途、参数或输出变化时，已发现工具的旧复核可能失效。出现 `TOOL_CONTRACT_CHANGED` 或 `TOOL_NOT_FOUND` 时，先检查最新服务定义。显式绑定的旧工作流可能还锁定旧契约，因此要在新版本重新选择工具。读取期间撤权时，控制台会在发出请求前和接收结果后复查权限。已经交给外部服务的内容无法靠后续撤权收回。

### OpenAPI 映射

预览的返回路径最多展示 64 项、深度不超过 8 层。数组用 `[0]` 表示同类元素的结构，例如 `data[0].close`。预览用于选字段，实际调用继续按完整规范验证。检查必填字段、枚举、取值范围和路径参数。合法整数 `3.0` 序列化为 `3`，布尔值 `false` 应保留。无效或非有限数值应在请求发出前被拒绝。

本机 GET 模式需要显式许可本机测试端口。只使用专用测试服务和无敏感内容的请求。适配器不会把任意规范地址自动变成可访问目标。需要接入有凭据的服务时，先确认对应接入方式和授权边界，本例不处理凭据。

### 声明式导出

本地清单使用 `kind=exporter`、`api_version=1` 与支持的格式。先预览再确认，检查版本和输出差异。停用后再回退，插件仍为停用状态。核对格式和影响范围后再显式启用。卸载会移除当前与备份声明。

`test_export_integrity` 额外覆盖 CLI 的快照归属、授权、输出文件保护和发布前复核。即便目录显示导出插件已启用，缺少对应快照授权时也不能导出。若文件或授权在生成过程中变化，应先保留现有输出并重新核对。

## 对接控制 API

沿用[控制 API 会话约定](control-api.md)。示例只在临时工作区设置主 Agent 的工具清单。维护已有工作区时，读取最新配置，只替换目标绑定，保留其他已授权工具。

| 入口 | 关键输入或返回 |
| --- | --- |
| `POST /api/plugins/declarations/preview` 和 `POST /api/plugins/declarations/apply` | 本地清单使用 `action=local`，`manifest` 为 JSON 字符串。确认请求带上最新预览的 `expected`，状态变化后重新预览。 |
| `POST /api/mcp/presets/openapi-mock` | 先传 `path`，再用相同请求加返回的 `sha256` 确认。 |
| `POST /api/mcp/{id}/test`、`PUT /api/mcp/{id}`、`POST /api/mcp/{id}/tool-review` | 发现后保存允许列表和 `effects`，用 `tools` 与同一次发现的 `discovery_token` 复核。 |
| `GET /api/settings` 与 `PUT /api/settings` | 修改 `agents.main.tools` 中的目标绑定。 |
| `POST /api/mcp/{id}/call` | 传 `tool` 和 `arguments` 做直接调试。 |
| `GET /api/memory/tools/{binding}/history` | 将绑定编码为一个路径段。专业模式需传 `X-Analysis-Mode: professional` 和当前身份。按返回的任务编号核对步骤、状态和可用的耗时字段。 |
| `GET /api/workflows/definitions/{id}/runs/{task}` | 核对原工作流版本、请求说明和合成结果。 |

## 运行关联回归

在上面的 PowerShell 会话中执行。测试仅使用临时工作区、文件、合成输入、标准输入输出子进程和本机回环服务。

```powershell
$previousPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = (Resolve-Path -LiteralPath tests).Path
    $cases = @(
        "test_plugin_versions", "test_export_integrity", "test_price_tool_example",
        "test_workbench_plugin_lifecycle", "test_tool_authorization", "test_workflow_tool_contract",
        "test_openapi_mapping", "test_openapi_mock", "test_openapi_get", "test_tool_history_integrity"
    )
    & $python -m unittest -v @cases
    if ($LASTEXITCODE) { throw "关联回归未通过" }
}
finally {
    $env:PYTHONPATH = $previousPath
}
```
