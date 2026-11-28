# V1-07 Event、Checkpoint 与 Resume 阶段报告

> 完成日期：2026-11-28
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 阶段设计：`docs/superpowers/specs/2026-11-28-v1-07-event-checkpoint-resume-design.md`
> 实施计划：`docs/superpowers/plans/2026-11-28-v1-07-event-checkpoint-resume.md`
> 完成标记：`v1.07-event-checkpoint-resume`

## 1. 阶段结果

V1-07 已建立 PostgreSQL 持久化、执行租约、Workspace 重连和单 Run 恢复闭环：

```text
PostgreSQL
-> Run + latest Checkpoint + Events
-> Lease
-> Workspace attach
-> RUN_RESUMED
-> Event replay
-> AgentLoop.resume
```

本阶段交付：

- `RunStore`、`LeaseStore`、`ArtifactStore`、`WorkspaceRuntime` 新 Port。
- PostgreSQL 表、约束和 Alembic 初始迁移。
- Run 乐观版本、Event 连续序号、Checkpoint 单调版本。
- 原子执行租约获取、续租和释放。
- Artifact 文件内容与 PostgreSQL 元数据往返及完整性校验。
- Local Workspace 的 `attach` 恢复和 base commit 校验。
- AgentLoop 安全点 Checkpoint 和 `CHECKPOINT_SAVED`。
- EventReplay、LoopState 重建、`AgentLoop.resume`。
- RunRecoveryService 的恢复编排、心跳续租、失败停机和释放。
- 真实 PostgreSQL + Workspace 中断恢复测试。

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `a30dc60` | 持久化 Port、RunLease 与错误码 |
| `5bc6d7f` | PostgreSQL 配置、表结构和初始迁移 |
| `9f5473a` | PostgreSQL RunStore 与 EventStore |
| `1b24049` | LeaseStore、ArtifactStore 和 Workspace attach |
| `4300d65` | AgentLoop 安全点 Checkpoint |
| `173ba4c` | Event replay、LoopState 和 AgentLoop.resume |
| `010811b` | RunRecoveryService 与心跳续租 |
| `40b3f7d` | 真实 PostgreSQL/Workspace 恢复集成 |

## 3. 数据结构

### 3.1 PostgreSQL 表

```text
agent_runs
agent_events
agent_checkpoints
agent_artifacts
```

迁移版本：`7f19e2361c16`

- Event 唯一约束：`(run_id, sequence)`
- Checkpoint 唯一约束：`(run_id, version)`
- Run 更新使用乐观版本条件。
- Event/Artifact 正文或元数据只追加。

### 3.2 新 Port

```text
RunStore
LeaseStore
ArtifactStore
WorkspaceRuntime
EventStore（保留并强化）
```

`WorkspaceRuntime` 取代原 `WorkspaceProvider`，统一 create/attach/destroy。

## 4. 本地开发说明

### 4.1 启动数据库

```powershell
Set-Location E:\Projects\repairpilot
docker compose up -d postgres
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run alembic upgrade head
```

### 4.2 执行数据库测试

```powershell
uv run pytest tests/integration/database -q -m integration
```

### 4.3 迁移管理

```powershell
uv run alembic current
uv run alembic check
uv run alembic downgrade base
uv run alembic upgrade head
```

### 4.4 恢复装配

恢复需要共享一致的 ID Factory 和 Store SessionFactory。CheckpointWriter 先保存
Checkpoint，再按当前 Run 版本条件更新 Run 投影：

```python
checkpoint_writer = build_checkpoint_writer(
    event_store=event_store,
    run_store=run_store,
)
```

RunRecoveryService 的顺序固定为：

```text
validate run/checkpoint/events
-> acquire lease
-> attach workspace
-> load summary artifact
-> replay events
-> append RUN_RESUMED
-> AgentLoop.resume
-> save final run
-> release lease
```

## 5. 恢复与副作用语义

- 已记录的 Tool Observation 会加入 `completed_tool_call_ids`。
- Checkpoint 之后的 Event 用于补齐 context records 和完成 ID。
- 只有 `TOOL_STARTED`、没有 terminal Observation 时恢复失败，不自动重试。
- 终态 Run 或 WAITING_APPROVAL 不恢复。
- 租约续租失败会取消当前恢复执行并以 `RUN_LEASE_CONFLICT` 停止。
- Event Log 是事实来源；Run 快照允许短暂落后并在恢复时校正。

## 6. 实际验证

| 命令 | 实际结果 |
|---|---|
| `docker compose up -d postgres` | 成功 |
| `uv run alembic upgrade head` | 成功 |
| `uv run alembic check` | No new upgrade operations detected |
| `uv run pytest tests/integration/database -q -m integration` | 通过 |
| `uv run pytest tests/integration -q -m integration` | `16 passed` |
| `uv run pytest tests/unit tests/contract tests/component -q` | `251 passed, 1 skipped` |
| Ruff / format | 通过 |
| ty | 通过 |
| Pyright | `0 errors, 0 warnings, 0 informations` |
| import-linter | 5 个契约全部 KEPT |
| `git diff --check` | 通过 |

集成测试实际验证了：

1. 首轮工具调用完成并保存 Checkpoint。
2. Provider 在下一次调用前中断。
3. 新 Store/Workspace Runtime 加载 RUNNING Run。
4. 获取租约并重新附着 Workspace。
5. 追加 `RUN_RESUMED`。
6. 已完成工具 Handler 未再次调用。
7. 后续 Event 序号连续，Run 完成。

## 7. 已知限制

- 工具副作用提交后、Observation Event 落库前崩溃时，无法证明操作已完成；V1-07
  选择拒绝不完整工具，不自动重试。
- Artifact 文件与数据库元数据不是同一事务，崩溃可能产生孤儿文件。
- Run 快照可能短暂落后于 Event，恢复时以 Event/Checkpoint 校正。
- Workspace 重连要求同一本地 Workspace Root 和未清理的临时目录。
- Run API、CLI Run、认证、Idempotency-Key 和审批恢复属于后续阶段。

## 8. 源码阅读顺序

1. `src/repairpilot/ports/run_store.py`
2. `src/repairpilot/ports/lease_store.py`
3. `src/repairpilot/ports/artifact_store.py`
4. `src/repairpilot/ports/workspace_runtime.py`
5. `src/repairpilot/adapters/database/tables.py`
6. `src/repairpilot/adapters/database/run_store.py`
7. `src/repairpilot/adapters/database/event_store.py`
8. `src/repairpilot/adapters/database/lease_store.py`
9. `src/repairpilot/adapters/database/artifact_store.py`
10. `src/repairpilot/runtime/loop_state.py`
11. `src/repairpilot/runtime/replay.py`
12. `src/repairpilot/runtime/loop.py`
13. `src/repairpilot/application/recovery.py`
14. `tests/integration/database/test_recovery_integration.py`

## 9. 手动失败实验

在恢复时移除 `next_checkpoint_version=checkpoint.version + 1`：

```powershell
uv run pytest tests/integration/database/test_recovery_integration.py -q -m integration
```

预期 Checkpoint 唯一约束失败；恢复版本传递后应通过。

在 EventReplay 中忽略未完成 `TOOL_STARTED`：

```powershell
uv run pytest tests/unit/runtime/test_replay.py -q
```

预期不完整工具测试失败；恢复阻断逻辑后应通过。
