# OpenAPI 测试服务与本机只读查询

## 使用入口

工具中心原有的「创建自定义工具」仍只保存浏览器接口摘要。需要在画布或 Agent 中调用时，使用「接入 OpenAPI 测试服务」。固定示例是默认选择，生成请求预览，不发送 HTTP 请求。本机 GET 只访问独立测试服务。两种模式都忽略规范中的服务器地址。

## 调用本机测试服务

启动隔离控制台前，在该进程的环境中显式设置 `STOCK_PREDICT_MAILER_OPENAPI_TEST_PORT`。只填写专用合成数据服务的端口号，允许 1024 至 65535，排除 8766 和 8767。端口许可覆盖该服务上规范可描述的 GET 路径，不能用于管理服务、私有 API 或生产端口。只连接 IPv4 回环地址，不读取代理配置，不跟随重定向。端口号无法证明监听者身份，测试结束请关闭测试实例并撤销许可。

选择「本机 GET · 内置行情规范」或「本机 GET · JSON 或 YAML 文件」。预览及保存都向下方接口额外提交 `{"local_get":true}`，预览返回 `port`。摘要覆盖端口与规范原始字节。变动后重新预览、保存、发现、复核与授权。服务保存时默认无工具授权，授权步骤同下。

只接受路径、查询和 X-Region 参数，响应须为 200、未压缩的 application/json，最多 128 KiB，超时 3 秒。按内联结构校验结果。本机 GET 可省略 example，返回 synthetic、source 和 data。测试脚本中同一 DEMO.SZ 参数的 HTTP 回执为 19.75，固定示例为 12.5。两者均为合成数据。

## 固定示例与授权

1. 选择内置合成行情示例，或者填写运行控制台的电脑上的 JSON、YAML 文件绝对路径。文件路径会作为 MCP 启动参数保存在工作区。请只使用不含真实凭据或私有数据的测试文件，预览后核对接口和必填项。
2. 保存并查看服务。在「测试与发现」中查看完整输入与返回结构，点击「编辑授权」，选中目标接口的「只读」权限，复核并保存。再到「主 Agent 授权」选择该工具。重复导入同一份文件会复用原配置，不会恢复之前撤销的权限。
3. 在专业工作流选择该服务的工具，内置示例名为 `demo_quote`。绑定格式为 `服务ID:demo_quote`。可提交下列工具参数，或按字段设置固定值和上游引用。

```json
{"symbol":"DEMO.SZ","days":3,"X-Region":"demo"}
```

本地示例的结构化回执如下。数值来自 [openapi_example.yaml](../src/mcp_server/openapi_example.yaml)，所有符合约束的参数都返回相同的示例。模拟结果不可用作真实行情。工作流如需提取数值，字段路径填 `["data","close"]`，并保留来源和模拟标记。默认不符合普通分析的 v1 资料契约。

```json
{
  "synthetic":true,
  "source":"本地 OpenAPI 固定示例，不代表真实查询结果",
  "request":{"method":"GET","path":"/quotes/DEMO.SZ?days=3","headers":{"X-Region":"demo"}},
  "data":{"symbol":"DEMO.SZ","close":12.5}
}
```

## 接口和限制

- `POST /api/mcp/presets/openapi-mock` 提交 `{}` 预览内置样本，或提交 `{"path":"D:/research/demo.yaml"}` 预览本机文件。返回 `operations` 和 `sha256`，不会创建服务。确认后在同一请求体中加入收到的 `sha256` 再次提交，返回 `profile` 和 `created`。随后复用 [MCP 发现、复核和授权](plugin-development.md)。
- 规范本身不写入配置库。服务使用当前环境的 Python 以隔离模式启动项目内的 `mcp_server.openapi_mock`，每次启动重新核对整个文件的 SHA-256。预览后文件变化会报 `CONFIG_CONFLICT`。保存后文件移动或变更，旧服务启动失败时会报 `MCP_UNAVAILABLE`。恢复原字节可继续使用旧服务。更新版本可重新导入、复核新服务，在工作流重新绑定，核查引用后再停用旧服务。
- 支持 UTF-8 OpenAPI 3.0.x 和 3.1.x 子集，文件上限 128 KiB，嵌套最多 24 层，1 至 20 个 GET 接口。每个接口须有唯一的英文 operationId。支持路径、查询、请求头参数，最多 40 个，不区分大小写排重，支持字符串、布尔值、整数和数字。路径参数必须标注必填。
- 每个接口须提供 `responses.200.content.application/json.schema`，固定示例还须提供 `example`。支持内联标量、对象、数组以及枚举、范围和长度约束。对象只接受已声明的字段。编译时校验示例，执行时由 MCP 校验请求和返回值。
- 不接受外部或内部引用、YAML 标签及锚点、重复字段、写方法、请求体、鉴权要求。导入时检查常见敏感字段，不能识别任意位置的私密信息。模拟服务配置拒绝凭据、资源和邮件权限。仍不支持外部第三方调用、凭据绑定和请求体。
- 调用历史沿用专业工作流与 Agent 的任务记录。单独调试 `/api/mcp/{id}/call` 只返回调试结果。历史记录按身份和模式隔离。

## 验收

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p "test_openapi_*.py" -v
.venv/Scripts/python.exe scripts/run_workflow_browser.py --case openapi-mock
```

固定示例和本机 GET 共 11 项专项自动化测试通过。包括 JSON 与 YAML 等价、无效契约和复杂输入拒绝、文件变更与摘要冲突、配置权限、工作流真实调用和撤权、回环模拟模型读取只读工具结果。测试使用临时配置与真实 stdio 子进程。浏览器脚本覆盖接口预览、服务详情、发现、授权、模拟请求和回执，截图与运行结果见本轮集成验收记录。
