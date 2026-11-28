# ADR-0002：使用专用持久化 Port 支持 Run 恢复

> 状态：Proposed
> 日期：2026-11-28

## Context

V1-07 需要持久化 Run、Event、Checkpoint、Artifact 元数据和执行租约，并在新进程中
重新附着 Workspace。原四个 Port 只覆盖 Model、Sandbox、Workspace 和 EventStore，
无法清晰承载 Run 投影、租约和 Artifact 持久化。

## Decision

新增 `RunStore`、`LeaseStore`、`ArtifactStore` 和统一 `WorkspaceRuntime` Port。
`WorkspaceRuntime` 取代原 `WorkspaceProvider`，同时负责 create、attach 和 destroy。

PostgreSQL 作为 V1 持久化存储，使用 SQLAlchemy/SQLModel 与 Alembic。Event Log 仍是
执行事实来源，Run 表是可校正投影；模型或沙箱调用期间不持有数据库写事务。

恢复由 Application Service 编排，Runtime 只接收校验后的 Run 与重建 LoopState。

## Consequences

- Port 数量增加，但每个 Port 的持久化或恢复责任更清晰。
- Application 需要组合多个 Store，并处理 Event 与 Run 投影的最终一致性。
- Recovery 测试必须覆盖新 Session、新进程语义、租约和 Workspace attach。
- API、CLI 和审批交互仍留在后续阶段，不通过新增 Port 扩张当前范围。
