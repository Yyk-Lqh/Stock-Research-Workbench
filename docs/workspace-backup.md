# 工作区加密备份与隔离恢复

`backup plan/create/verify/restore` 用于本机工作区的数据保护。实际 create/restore 都是显式动作；工具不会停止服务、切换密钥、执行采集、启动模型或发送邮件。

## 备份范围与一致性

包含 TOML 指定的应用工作区、指定/默认采集工作区的普通文件，以及当前 CLI TOML 的参考副本。应用和采集工作区必须相互分离；采集目录默认规则与现有 crawler 相同。引用到工作区以外的模型、预测输入、证书或其他配置不自动跟随，需要另外备份。

排除 `.runtime`、业务锁、日志、SHM、待发布临时文件、backups、.git、.venv、.uv-cache、__pycache__ 等。符号链接、重解析点、特殊文件、网络共享/设备路径、路径冲突和孤立 WAL 明确拒绝。WAL 纳入来源摘要，最终包只存合并后可独立打开的 SQLite，不恢复进程身份、旧 PID 租约或停止请求。

本批为**停止写入后的完整快照**，不是在线跨库事务。先停止所有来源写入者，包括旧版本服务、外部脚本及研究训练进程。预演检查登记组件、业务锁及指定控制台端口；已有阻断时延期深度数据库/密钥检查，解决后应重新预演。create 再取得组件/启动/业务互斥，按清单复制并比较前后 SHA 和文件集合。

不打开源 SQLite；只在用户私有临时克隆中合并 WAL、运行 SQLite backup/quick_check 和 schema 校验。因此不会在源库创建 SHM 或执行 recovery/checkpoint。来源已存在的未提交回滚日志需先单独处理。副本自洽和摘要稳定检查不能替代停止不遵守锁的外部写入者，也不构成跨文件在线原子快照承诺。

plan 不写来源或最终输出。create 会创建必要的互斥锁和空控制目录，但不修改来源业务内容。临时目录包含原始资料与开发密钥，正常完成/错误时清理；强制中止可能留有临时目录，应在受保护存储上操作并核对残留。

## 独立备份密钥

最终 `.spmbak` 是整体 Fernet 认证加密包，内含 manifest、文件摘要和数据。默认从 `STOCK_PREDICT_MAILER_BACKUP_KEY` 读取独立密钥，也可使用 `--key-env` 指定引用。工具不生成、打印或保存该值，不自动复用 MASTER_KEY。

首次建立备份系列时可生成新密钥并注入当前 PowerShell；随后应保存到工作区外的可靠秘密存储，已有包必须保留并使用原值，不能每次运行都重建：

```powershell
$env:STOCK_PREDICT_MAILER_BACKUP_KEY = (& .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())").Trim()
```

加密包包含开发库时，会携带原 `control-development.key` 并验证 vault_check；正式库需要当前外部 MASTER_KEY 验证，环境中的 MASTER_KEY **不写入包**。两个库都存在时两套配套要求都检查。缺标记、缺密钥或错误密钥会阻止创建/恢复，不猜测或生成替代密钥。备份密钥和正式主密钥均需分别保管，归档本身不能替代它们。

## 先预演，再创建

```powershell
# 先通过原方式或 runtime stop 显式停止相关写入者。
# 8767 若为未登记旧服务，工具不会接管或杀进程。
$snapshotPlan = & .\.venv\Scripts\stock-research-workbench.exe --config config/agent-example.toml backup plan --crawler-workspace 'D:\data\crawler' --port 8767 | ConvertFrom-Json
$snapshotPlan

# ready=true 后审阅来源、files、counts、vaults 和 plan_id。
New-Item -ItemType Directory -Path '.\backups' -Force | Out-Null
& .\.venv\Scripts\stock-research-workbench.exe --config config/agent-example.toml backup create --crawler-workspace 'D:\data\crawler' --port 8767 --output '.\backups\manual-20261115.spmbak' --expected-plan $snapshotPlan.plan_id
```

plan 的 files/bytes 是**原始来源清单**，可能包括 WAL；create 输出 files 是最终合并镜像的文件数，因此可能更少。plan_id 绑定来源路径、端口、配置及文件内容；修改任何来源后必须重新审阅。输出必须位于来源之外的已有目录，不能覆盖已有包。文件系统不支持安全的不可覆盖发布时会明确失败，不降级为覆盖写入。

成功返回 archive、archive_sha256、plan_id、文件数量和 vault 配套要求。包在完整写入、同步并加密后才发布，失败不留下可被当作完整包的输出。预演输出含本机文件路径和摘要，应按本地元数据保管；不会输出正文、解密配置或密钥值。

## 校验与隔离恢复

verify/restore 不要求原 TOML 仍存在，也不构造 Store/Worker；只需要安装的命令、归档、备份密钥，以及归档要求的正式主密钥。

```powershell
& .\.venv\Scripts\stock-research-workbench.exe backup verify --archive '.\backups\manual-20261115.spmbak'

# 父目录必须已存在，target 本身必须从未存在；不能复用空目录。
& .\.venv\Scripts\stock-research-workbench.exe backup restore --archive '.\backups\manual-20261115.spmbak' --target '.\data\restore-check-20261115'
```

先认证解密，再检查清单、版本/平台、大小上限、ZIP 普通文件类型、重复/越界/Windows 特殊路径、文件 SHA、数据库结构及密钥配套。恢复在目标旁的私有暂存目录完成，以不可覆盖的目录发布；目标即使在发布前被其他操作创建，也不会被替换。已有源目录、目标及原始加密包保持不变。

Windows 最后一步重命名暂存目录时，遇到访问拒绝或共享、锁定冲突（系统错误 5、32、33）会在目标仍不存在时最多重试 5 次，计划等待合计 770 毫秒。目标出现或重试耗尽时返回 `BACKUP_PUBLISH`，保留已有目标。

成功后包含：

- `app/`、`crawler/`：恢复的数据副本。
- `reference/original-agent.toml`：原配置参考，可能仍含原绝对路径，**不要直接当作恢复配置运行**。
- `restored-agent.toml`：指向新 app 的安全配置，使用明确的 Mock/file，不连接原 SMTP 或预测服务。
- `restore-receipt.json`：归档 SHA、版本、vault 要求、隔离数量、原文件/恢复后文件摘要；数据库因隔离处理变化会保留两份摘要。

可以只读检查新副本：

```powershell
& .\.venv\Scripts\stock-research-workbench.exe --config '.\data\restore-check-20261115\restored-agent.toml' doctor --crawler-workspace '.\data\restore-check-20261115\crawler' --skip-port-check
```

根据 receipt/verify 的 vaults 选择开发或正式模式；当前进程 MASTER_KEY 会影响以后启动控制台时选择哪个库。恢复不会自动设置环境变量，也不会把原配置的外部路径改指向新数据。需要真实输入/SMTP 时，应另建经过核对的配置。

## 恢复后的任务默认暂停

- 新/旧邮件 pending/retry/sending 变为 uncertain，保留原 EML、ID、attempts 与绑定；已有 completed/submitted/simulated 历史不重发。新 Core 另记 restored_quarantine 审计。
- 采集 queued/running/cancelling 变为 interrupted（有取消请求则 cancelled），保留参数、检查点与尝试次数，清除旧 owner。
- 研究 training_jobs 的 queued/preparing/training/cancelling 同样暂停，清除旧 PID/心跳；成功模型记录保留。
- 知识 pending/processing 变为 failed，并标记 RESTORED_REVIEW_REQUIRED，原解析与索引资料保留。
- 如存在知识库 workers 进度表，其行改为 stopped 并清空 current，保留计数；恢复的旧心跳不作为仍在线证据。
- 未完成分析变为 failed；旧 MCP 未决回执变为 uncertain；旧运行记录不作为仍在运行的证据。
- 恢复副本会将定时任务的 `next_at` 清空，关闭 Webhook 和 GitHub 订阅，清除 GitHub 的验证时间。两个控制台数据库都执行隔离，并复查没有仍处于活动状态的记录。处理数量分别计入回执的 `workflow_schedules`、`workflow_webhooks` 和 `workflow_integrations`。
- 触发记录、去重凭证、已保存的预测评价、任务归属和加密凭据会随副本保留。先核对原实例投递和运行历史、入口地址、权限、工具版本与密钥。若新旧副本会同时使用，先分离或轮换凭据，再逐个验证和启用所需入口。恢复工具不会代为轮换密钥或恢复订阅。
- 手工评价与[日线回执](forecast-evaluation.md#评价回执兼容性)按原始字节保存。Windows 本机盘符下，预演和备份可读取因归档标识过长而需要扩展路径的文件。恢复时仍要保证最终副本能通过普通路径读取。若要回退到不识别新回执的程序，请保留当前副本，另用升级前备份。
- 正在等待人工审批的任务在副本中标为 `RESTORED_REVIEW_REQUIRED`，重启不会自动批准、重跑或补发。人工复查后再决定是否创建新任务。

只有人工核对后才按原接口 retry/resume/重新提交或确认邮件结果。恢复旧备份时，原工作区可能已经完成了备份时尚未完成的动作；因此不能仅凭旧 pending 状态重新发送。启动恢复副本也不会自动领取这些已隔离任务。本工具本身不启动任何服务。

## 上限和错误处理

本批最多 10000 文件、单文件 64 MiB、总数据 128 MiB；规范化和恢复后文件也受限。控制台任务额外限制为 10000 行、单行 JSON 1 MiB、合计 16 MiB。超限明确停止，不把截断结果当作完整备份。采用完整内存加密，不支持流式、增量或自动跨版本/跨平台迁移。

plan ready=true 和成功操作退出 0；阻断/错误退出 2。常见 code：BACKUP_BLOCKED、BACKUP_PLAN_CHANGED、BACKUP_SOURCE_CHANGED、BACKUP_KEY、BACKUP_VAULT_KEY、BACKUP_AUTH、BACKUP_FORMAT、BACKUP_INTEGRITY、BACKUP_VERSION、BACKUP_LIMIT、BACKUP_EXISTS、BACKUP_TARGET、BACKUP_PUBLISH。底层存储故障沿用 LOCAL_IO；不包含原异常文本或密钥值。

BACKUP_AUTH 表示备份密钥不匹配或包受损；BACKUP_VAULT_KEY 表示内部数据库缺少正确的配套密钥。两者不同，不应删除旧 key 或重新生成替代值。发布/恢复失败后应保留原包、检查错误并重新预演，不手工搬移暂存文件冒充完整恢复。

实现范围与验收结果见[备份阶段计划](workspace-backup-plan.md)。本批只在临时合成资料上实际演练，真实工作区仅预演，没有实际生成备份、恢复或修改服务。

## 第二轮恢复检查

当前检查接受未标记的旧库（`application_id` 和 `user_version` 同为 0），或应用标识与库版本均匹配当前程序的数据库。结构和任务标识仍须校验。遇到以下错误时应保留原包和原工作区。

`b1593c2` 在写入首字节或加锁前核对锁文件类型、链接数和已打开文件的身份。只读检查不会创建锁。应用、知识库或采集目录的锁是共享硬链接、符号链接、重解析点或无法安全读取时，探测结果为 `unknown`，预演以 `BACKUP_WRITER_BUSY` 阻止继续。先确认写入进程、文件权限和目录状态，保留现场并重新预演。不要删除锁或修改链接目标来绕过检查。

在 Windows 上，如果系统短时占用的是备份流程中的私有 SQLite 快照，`18f4607` 会在替换失败后重新核对两端的文件标识、大小、类型和时间戳，最多重试 5 次。只有 Windows 错误 5、32 或 33 进入这条路径。文件变化或持续拒绝访问会中止该次快照。此处理不用于替换源库或已有的恢复目录。

| 错误 | 处理方式 |
| --- | --- |
| `BACKUP_SOURCE` | 检查来源目录读取权限和文件状态。扫描失败会中止整次预演，避免遗漏子目录。 |
| `BACKUP_VERSION` | 核对程序、平台与数据库版本。部分标记、外部应用或未来版本需用匹配的程序核验。 |
| `BACKUP_SCHEMA` | 核对必需的表和列，包括已有的触发入口表。 |
| `BACKUP_DATABASE` | 先查看阻断信息。若提示无法替换隔离快照，核对临时目录的占用和访问权限，释放占用后重新预演。如果提示结构或完整性失败，保留现场，检查源库和备份版本。不要删除 WAL、清空数据或拿暂存文件替换源库。恢复中有任务仍活动时不会生成可用副本。 |
| `BACKUP_TARGET` | 使用与来源分离、尚不存在的较短目标路径。Windows 暂存目录支持长路径，但副本须能通过普通路径读取。 |

本轮只使用临时合成数据。可在独立克隆配置 `PYTHONPATH=src;tests` 后运行 `python -m unittest -v test_workspace_backup test_workspace_backup_recovery test_migration_preflight`。详见[第 51 阶段验证记录](workbench-51.md)。
