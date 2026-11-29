# CodeTurn 当前进度

> 最后更新：2026-11-29
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 当前状态：CodeTurn V1.5 Session Runtime 可运行

## 已实现

- Session、Turn、Message、Event、Checkpoint、Artifact 持久模型。
- CHAT 与 PROJECT Session。
- Session 级 Event sequence、REST、SSE、断线续传。
- 单活动 Turn、FIFO 队列、Turn 租约和启动恢复。
- 持久隔离 Git Workspace 与跨 Turn attach。
- 只读分析、Patch、Docker Pytest、Diff、Tool Trace。
- 持久审批、拒绝、取消和批准后单次执行。
- Session 摘要与 Turn 证据双层压缩。
- Session 工作台、审批卡、Budget、Artifact、Changes、Tests、Trace、Compaction。
- MCP、Skill、Repository Search Port 契约。
- 20 个现有 Python 修复任务迁移到新 Session/Turn 评测链。

## 架构事实

- `domain` 不依赖 FastAPI、数据库、Docker、httpx 或模型 SDK。
- `runtime` 只依赖 Domain 和 Ports。
- Event 是执行事实源；Message、Turn、Tool Trace 是投影。
- 模型和 Sandbox 调用期间不持有数据库写事务。
- 来源仓库不修改；Workspace 使用隔离 Git Snapshot。

## 当前限制

- 单操作员和本机部署。
- 一个 Turn 一次只执行一个 Tool。
- MCP、Skill 管理和 Repository 向量检索只有 Port 契约。
- 真实模型评测需单独配置和显式运行，不进入普通 CI。
- Windows 当前用户无法创建符号链接，相关安全测试在支持符号链接的环境执行。

## 当前验证

- Unit + Contract + Component：`43 passed, 1 skipped`。
- PostgreSQL + Docker + API + Workspace Integration：`17 passed`。
- Web Vitest：`9 passed`。
- Playwright 桌面 + 移动：`6 passed`。
- Mock Evaluation：`60/60 COMPLETED`。
- Ruff、格式检查、ty、Pyright、import-linter、Alembic check、前端 build：通过。
