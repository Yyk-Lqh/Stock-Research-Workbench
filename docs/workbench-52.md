# 52 · 发布准备与已知限制

2026-12-15 · codex/workbench-phase37 · 基线 9be3259 · f6fbd7a、033deab、f57cc61 · [测试与交接](development-handoff.md) · [性能范围](workbench-50.md)

最新进展见[资料时点、预测与引用复核](workbench-46-cutoff.md)。20 组业务演练通过。下文保留上一轮实现与当时的限制。

续验见[插件升级、人工确认恢复和回退](workbench-42-compatibility.md)。本轮 19 组业务演练、6 个浏览器场景和离线安装通过，以下保留此前验收范围。

[角色限额的双版本专项回归与离线安装](workbench-43-role-limits.md)在本页首轮验证后执行，统计单列。

## 本轮范围

存储源文件变动导致目录指纹过期。Windows 沙箱限制测试子进程退出并导致一次本机连接超时。

重新生成 schema_catalog.json，建表 SQL 未变。隔离重测子进程与连接。更新双语 README、CHANGELOG、使用手册、API、插件说明、交接和路线。无发布 API 改动。

## 本机验证

Python 3.11.15 与 3.13.6 全量初跑及分批复测见交接。两版各通过 320 项合并回归，新增自选股用例后各复测 20 项通过。升级和旧流程浏览器回归通过。0.6.0 wheel 在新环境离线安装通过。

浏览器回执和截图位于 `.tmp/workflow-browser/run-ub_0haka/migration/`，可查看 result.json 和 passed.png。本阶段没有单独的手机截图，通用界面移动端覆盖见[第 49 阶段](workbench-49.md)。 使用交接中的环境，在独立目录执行 `& $p scripts/run_workflow_browser.py --browse $B --case migration` 可复测相关界面。

## 合并前复核

1. 仅在独立克隆比较 `git log --oneline origin/main..HEAD` 和 `git diff --stat origin/main`。先只读刷新上游状态，检查新增合并与数据库兼容风险。
2. 复核授权和隐私、依赖锁、默认配置、已知限制、未完成入口及离线安装。外部数据源和真实投递单列，不能用模拟结果替代。
3. 在有符号链接权限的 Windows 环境重跑两个解释器的全量测试及全部浏览器场景，检查失败、跳过和警告。备份只使用独立合成库。
4. 审核完变更和证据后再申请远端写入授权。当前无推送、无合并、无部署、无版本号变更。

## 限制和下一步

[追加验证](workbench-43-role-tools.md)已完成双版本全量回归。尚未达到正式发布条件。待全量审计、全部浏览器路径及符号链接权限环境复测。合并、发布、部署和生产验证需要另行授权。
