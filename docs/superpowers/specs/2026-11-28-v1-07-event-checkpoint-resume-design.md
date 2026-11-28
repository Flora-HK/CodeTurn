# RepairPilot V1-07 Event、Checkpoint 与 Resume 设计

> 状态：Draft，等待用户评审
> 日期：2026-11-28
> 阶段：V1-07 Event/Checkpoint/Resume
> 实施基线：`v1.06-context-compaction`

## 1. 目标

V1-07 将单 Run 的执行事实、Run 投影、Checkpoint、Artifact 元数据和执行租约持久化，
并支持进程中断后恢复同一未完成 Run：

```text
PostgreSQL
-> load Run + latest Checkpoint + later Events
-> validate resume state
-> acquire execution lease
-> attach existing Workspace
-> RUN_RESUMED
-> AgentLoop.resume
```

阶段完成后应能证明：

- Event 按 Run 连续追加，重复或乱序写入被数据库约束拒绝。
- Run、Checkpoint 和 Artifact 元数据可在新进程重新加载。
- 只有未完成 Run 能恢复，终态 Run 不能恢复。
- 恢复使用执行租约，避免两个执行者同时运行。
- 已完成并记录的工具调用不会重复执行。
- 未完成的 `TOOL_STARTED` 不会自动重试，恢复以稳定错误停止。
- Workspace 通过内部配置和 WorkspaceRef 重新附着，不向 API 或日志暴露宿主路径。
- 恢复产生显式 `RUN_RESUMED`，后续 Event 序号延续。

V1-07 不实现 Run API、CLI、认证、Idempotency-Key、审批恢复或 V1.5 控制面。

## 2. 架构决策

现有四个 Port 无法清晰表达 V1-07 的持久化和恢复责任。新增：

- `RunStore`：Run 投影读写与乐观版本。
- `LeaseStore`：执行租约获取、续租和释放。
- `ArtifactStore`：Artifact 内容与元数据读写。
- `WorkspaceRuntime`：Workspace 创建、销毁和恢复附着。

`WorkspaceRuntime` 取代原 `WorkspaceProvider` Port。底层 Local/Docker Workspace Adapter
仍可复用，但 Application 只依赖统一 Workspace 生命周期契约。

完整 Port 集合更新为：

```text
ModelProvider
SandboxProvider
WorkspaceRuntime
EventStore
RunStore
LeaseStore
ArtifactStore
```

Decision details 见 `docs/adr/0002-persistent-run-recovery.md`。

## 3. 非目标

- REST/CLI 创建、查询、取消或恢复接口。
- Idempotency-Key、HTTP 错误映射、认证和 SSE。
- WAITING_APPROVAL 的人工批准/拒绝及审批后恢复。
- 远程 Workspace、Kubernetes、多机调度和并发 Run 配额。
- 自动用新 Run 重试终态 Run。
- 向量检索、模型摘要和评测数据集。
- 数据保留、删除和归档策略。

## 4. Port 契约

### 4.1 RunStore

```python
class RunStore(Protocol):
    async def save(self, run: AgentRun, *, expected_version: int | None) -> None: ...
    async def get(self, run_id: UUID) -> AgentRun | None: ...
```

- 新建时 `expected_version=None`。
- 更新时版本必须匹配，否则 `RUN_VERSION_CONFLICT`。
- Run 复合字段以 JSONB 保存，状态/版本/序号使用独立列支持查询和锁。

### 4.2 LeaseStore

```python
class LeaseStore(Protocol):
    async def acquire(
        self, run_id: UUID, owner_id: UUID, *, now: datetime, ttl_seconds: int
    ) -> RunLease | None: ...
    async def renew(self, lease: RunLease, *, now: datetime, ttl_seconds: int) -> bool: ...
    async def release(self, lease: RunLease) -> None: ...
```

`RunLease` 是冻结领域对象，保存 Run ID、owner ID 和过期时间。owner ID 只用于执行
所有权比较，不写入日志。

### 4.3 WorkspaceRuntime

```python
class WorkspaceRuntime(Protocol):
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef: ...
    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef: ...
    async def destroy(self, workspace: WorkspaceRef) -> None: ...
```

`attach` 只接受 READY WorkspaceRef，验证内部临时根目录、Git 快照和 base commit，
然后恢复 Adapter 内部 Handle 映射。宿主路径不得进入 Domain、Port 返回值或日志。

### 4.4 ArtifactStore

```python
class ArtifactStore(Protocol):
    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef: ...
    async def get(self, artifact: ArtifactRef) -> bytes: ...
    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]: ...
```

内容保持在本地受控 Artifact 目录；PostgreSQL 保存 Artifact 元数据。文件写入成功后
再提交元数据，孤儿文件由后续清理任务处理。

### 4.5 EventStore

保持现有事件与 Checkpoint 方法，并强化实现约束：

- `(run_id, sequence)` 唯一。
- `expected_last_sequence` 使用数据库事务和唯一约束共同校验。
- Event 与 Checkpoint 只追加，不更新或删除。
- `save_checkpoint` 前必须验证对应 Event 已落盘、版本单调且 WorkspaceRef 一致。

## 5. PostgreSQL 数据模型

Alembic 管理以下表：

```text
agent_runs
agent_events
agent_checkpoints
agent_artifacts
```

### 5.1 agent_runs

- `id UUID PRIMARY KEY`
- `status TEXT NOT NULL`
- `version BIGINT NOT NULL`
- `last_event_sequence BIGINT NOT NULL`
- `spec JSONB NOT NULL`
- `budget JSONB NOT NULL`
- `budget_usage JSONB NOT NULL`
- `workspace_ref JSONB NOT NULL`
- `no_progress_streak INTEGER NOT NULL`
- `pending_approval JSONB NULL`
- `outcome JSONB NULL`
- `created_at`, `updated_at`, `completed_at`
- `lease_owner UUID NULL`
- `lease_expires_at TIMESTAMPTZ NULL`

Run 更新使用 `WHERE id=:id AND version=:expected_version`。

### 5.2 agent_events

- `event_id UUID UNIQUE`
- `run_id UUID NOT NULL REFERENCES agent_runs`
- `sequence BIGINT NOT NULL`
- `type TEXT NOT NULL`
- `schema_version TEXT NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL`
- `payload JSONB NOT NULL`
- `causation_id UUID NULL`
- `correlation_id UUID NULL`
- 主键/唯一约束：`(run_id, sequence)`

模型层验证 payload 判别联合；Adapter 不保存任意未知 Event 字典。

### 5.3 agent_checkpoints

保存 `Checkpoint` 全部字段，复合 Workspace 和测试状态使用 JSON/文本列：

- `checkpoint_id UUID PRIMARY KEY`
- `run_id UUID NOT NULL REFERENCES agent_runs`
- `version BIGINT NOT NULL`
- `last_event_sequence BIGINT NOT NULL`
- 其余字段与 `checkpoint-v1`
- 唯一约束：`(run_id, version)`

### 5.4 agent_artifacts

保存 `ArtifactRef` 元数据；`storage_ref` 不进入 API/日志。

## 6. Checkpoint 写入时机

Agent Loop 在以下安全检查点保存 Checkpoint：

1. `RUN_STARTED` 之后。
2. 每次工具 Observation 记录后。
3. 每次 Context Compaction 完成后。
4. 进入终态前保存最后一个可解释状态。

每份 Checkpoint 包含：

- 当前 `last_event_sequence`。
- 下一 Step。
- 已完成 Tool Call ID。
- READY WorkspaceRef。
- 当前 Context Summary Artifact ID。
- 最后测试状态。

Checkpoint 保存成功后追加 `CHECKPOINT_SAVED`。Checkpoint 版本与 Event 序号均由
可信 Runtime 生成，模型参数不能控制。

## 7. Run 投影与事件一致性

- Event Log 是执行事实来源。
- `agent_runs` 是可查询投影，保存最近安全检查点对应的 Run 快照。
- `EventStore.append` 与 `RunStore.save` 不是跨 Port 单事务；恢复时必须用事件重放
  校正 Run 投影。
- 数据库 Adapter 使用同一 SessionFactory，但模型/沙箱调用期间不持有写事务。
- 若 Run 快照落后于 Event，恢复以 Event/Checkpoint 为准并修正投影。

## 8. 恢复流程

`RunRecoveryService` 位于 Application：

```text
load run
-> reject terminal/missing/invalid run
-> load latest checkpoint
-> load events after checkpoint
-> validate workspace/schema/event sequence
-> detect unfinished tool
-> acquire lease
-> attach workspace
-> reconstruct LoopState
-> append RUN_RESUMED
-> AgentLoop.resume
```

### 8.1 LoopState

```python
@dataclass(frozen=True, slots=True)
class LoopState:
    observations: tuple[Observation, ...]
    records: tuple[ContextToolRecord, ...]
    context_summary: ContextSummary | None
    completed_tool_call_ids: frozenset[UUID]
    last_test_status: TestStatus
```

`AgentLoop.resume(run, state)` 不重复 `RUN_CREATED/RUN_STARTED`，只继续下一轮。

### 8.2 未完整工具

- 已出现 `TOOL_FINISHED`/`TOOL_FAILED` + `OBSERVATION_RECORDED`：
  加入已完成集合，不重复执行。
- 只有 `TOOL_STARTED`，没有终止事件：恢复失败，错误码 `CHECKPOINT_INVALID`。
- 只有 `POLICY_DECIDED(DENY)` + Observation：已完成且无副作用。
- 已请求审批：V1-07 不自动恢复，返回不可恢复结果。

### 8.3 RUN_RESUMED

续租成功后追加：

```json
{
  "checkpoint_id": "...",
  "previous_sequence": 17
}
```

后续 Event 序号从 `previous_sequence + 1` 开始。

## 9. 稳定错误

新增：

| ErrorCode | 场景 |
|---|---|
| `RUN_VERSION_CONFLICT` | Run 乐观版本冲突 |
| `RUN_LEASE_CONFLICT` | 租约已被其他 owner 持有 |
| `RUN_NOT_RESUMABLE` | 终态、缺失 Run 或审批等待不可恢复 |
| `DATABASE_UNAVAILABLE` | PostgreSQL 连接或事务不可用 |

现有错误继续使用：

- `EVENT_SEQUENCE_CONFLICT`
- `CHECKPOINT_INVALID`
- `WORKSPACE_UNAVAILABLE`

错误与日志不得包含数据库 URL、完整 SQL、Workspace 路径或 Artifact 正文。

## 10. 测试策略

Unit：

- RunStore 的创建、读取、乐观版本和终态快照。
- EventStore 连续序号、重复序号和 Event 类型校验。
- Checkpoint 单调版本、事件边界和 Workspace 一致性。
- Lease 获取、续租、过期接管、owner 冲突和释放。
- Workspace `attach` 路径、base commit 和缺失目录。
- Artifact 元数据与内容校验。

Contract：

- 新 Port Protocol conformance。
- Checkpoint/Event/Artifact 数据库往返与 Schema 版本。
- Alembic migration up/down。

Component：

- Loop Checkpoint 写入与 `CHECKPOINT_SAVED`。
- 从 RUNNING Run + Checkpoint + 后续 Event 重建 LoopState。
- 已完成 Tool Call 不再次传入 Handler。
- 不完整 Tool Call 恢复失败。
- `RUN_RESUMED` 后 Event 序号连续。
- 租约冲突时不执行 Provider/Handler。

Integration：

- 真实 PostgreSQL 保存 Run/Event/Checkpoint/Artifact。
- 新 Session/新 Store 实例重新读取并恢复。
- 真实 Workspace attach 后读取和 Patch 结果仍在。
- 并发恢复只有一个 owner 获得租约。

## 11. 验收

- PostgreSQL 表、约束和 Alembic migration 可重复建立。
- Event 追加和 Checkpoint 保存具备并发与一致性保护。
- Run、Event、Checkpoint 和 Artifact 元数据在新进程可重新读取。
- 未完成 Run 能恢复并继续产生连续 Event。
- 终态 Run、不完整 Tool Call 和租约冲突均稳定失败。
- 已完成工具副作用不重复执行。
- 现有 Unit/Contract/Component/Docker Integration 全部无回归。
- 新 PostgreSQL Integration、Ruff、ty、Pyright、import-linter 和 diff check 全部通过。

## 12. 已知风险

- 进程在工具副作用完成后、结果 Event 落库前崩溃时，无法证明副作用是否发生；
  V1-07 选择不自动重试不完整工具，未来可增加 Tool Call 幂等/对账。
- 文件 Artifact 与数据库元数据不是同一事务；孤儿文件通过后续清理处理。
- 字符/模型调用期间的短事务边界减少锁持有，但 Run 快照可能短暂落后于 Event。
- Workspace 恢复依赖同一本地 Workspace Root 和未清理的快照目录；跨主机恢复不在 V1。
