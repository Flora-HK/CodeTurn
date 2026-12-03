# CodeTurn 当前进度

> 最后更新：2026-12-03
> 当前分支：`task/codex/2026-12-03-t02-model-reliability`
> T02 基线 commit：`40ffab7`
> 当前状态：Session Runtime 与 LLM Provider 可靠性层本地验证通过

## T01 基线复现

- 新增 `scripts/reproduce.ps1`，支持 `Check`、`Dependencies`、`Smoke` 和 `Baseline`。
- 一键准备 Python/Web 依赖、PostgreSQL、Sandbox 镜像和数据库迁移。
- 新增一条完整 API → Session → Turn → Tool Loop → Event/SSE 集成测试。
- 建立 `docs/evidence/`，固化 commit、环境、命令、通过数和已知阻塞。
- README 与进度文档已修正为：一个 Turn 支持多 Step Model–Tool Loop。

## T02 LLM 调用可靠性

- HTTP 429、5xx、超时、连接错误和非法模型响应使用有界指数退避。
- 认证、普通 4xx 和未知异常立即失败；重试与 Fallback 不重放 Tool。
- 重试耗尽后可使用确定性 Fallback，或配置为返回稳定 `MODEL_ERROR`。
- 记录请求/尝试/失败分类、重试、Fallback、Token、成本和 P50/P95 延迟快照。
- 已完成 9 类失败注入和 Turn 内重试纵向回归。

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
- `TurnRunner` 在 `max_steps` 和预算内循环多个 Model–Tool Step。

## 当前限制

- 单操作员和本机部署。
- MCP、Skill 管理和 Repository 向量检索只有 Port 契约。
- 真实模型评测需单独配置和显式运行，不进入普通 CI。
- Windows 当前用户无法创建符号链接，相关安全测试在支持符号链接的环境执行。
- 模型可靠性指标当前保存在进程内，持久化与 Prometheus/OpenTelemetry 属于 T03。

## 当前验证

- 当前证据：[T01 baseline](evidence/codeturn-t01-baseline_2026-12-03.md)。
- 当前证据：[T02 model reliability](evidence/codeturn-t02-model-reliability_2026-12-03.md)。
- Unit + Contract + Component：`77 passed, 1 skipped`。
- PostgreSQL + Docker + API + Workspace Integration：`22 passed`。
- Web Vitest：`30 passed`。
- Playwright 桌面 + 移动：`19 passed, 3 skipped`。
- Ruff、ty、Pyright、import-linter、Alembic check、前端 lint/test/build：通过。
