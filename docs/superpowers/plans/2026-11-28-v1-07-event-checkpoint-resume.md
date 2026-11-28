# V1-07 Event、Checkpoint 与 Resume Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Do not dispatch subagents unless the user explicitly requests them.

**Goal:** 使用 PostgreSQL 持久化 Run、Event、Checkpoint、Artifact 元数据和执行租约，并恢复中断的单 Run。

**Architecture:** 新增 RunStore、LeaseStore、ArtifactStore 和 WorkspaceRuntime Port；EventStore 继续负责事件与 Checkpoint。Application Recovery Service 组合持久化、Workspace 重连、Event 重放和 AgentLoop.resume，Runtime 不直接依赖 PostgreSQL。

**Tech Stack:** Python 3.14、Pydantic 2、SQLModel、SQLAlchemy async、asyncpg、Alembic、PostgreSQL 18、uv、pytest。

**Spec:** `docs/superpowers/specs/2026-11-28-v1-07-event-checkpoint-resume-design.md`

## Global Constraints

- 只使用 `E:\Projects\repairpilot\.venv` 与 `uv`，不调用全局 Python 或 pip。
- 不修改 `main`、不 push、不使用 `reset --hard`、`checkout --` 或 `--force`。
- Domain/Runtime 不依赖 SQLModel、SQLAlchemy、asyncpg、Alembic 或 Adapter。
- 模型或 Sandbox 调用期间不得持有数据库写事务。
- PostgreSQL 连接串只从强类型配置读取，禁止写入日志、异常、Event 或文档。
- Event、Run、Checkpoint 和 Artifact 历史不得静默覆盖。
- 终态 Run、不完整 `TOOL_STARTED` 和租约冲突不得自动恢复为执行。
- 已完成工具不得重复执行；未确认完成的副作用工具不得自动重试。
- V1-07 不实现 Run API、CLI Run、认证、Idempotency-Key、SSE 或审批交互。
- 每个任务执行“失败测试 -> 确认 RED -> 最小实现 -> GREEN -> 局部门禁 -> 独立提交”。

## File Structure

```text
src/repairpilot/domain/
├── lease.py
└── errors.py

src/repairpilot/ports/
├── run_store.py
├── lease_store.py
├── artifact_store.py
└── workspace_runtime.py

src/repairpilot/adapters/database/
├── engine.py
├── tables.py
├── run_store.py
├── event_store.py
├── lease_store.py
└── artifact_store.py

src/repairpilot/adapters/workspace/
└── local_workspace.py

src/repairpilot/runtime/
├── loop_state.py
├── replay.py
└── loop.py

src/repairpilot/application/
└── recovery.py

migrations/
├── env.py
├── script.py.mako
└── versions/
```

---

### Task 1: 定义恢复 Port、RunLease 和稳定错误

**Files:**
- Create: `src/repairpilot/domain/lease.py`
- Create: `src/repairpilot/ports/run_store.py`
- Create: `src/repairpilot/ports/lease_store.py`
- Create: `src/repairpilot/ports/artifact_store.py`
- Create: `src/repairpilot/ports/workspace_runtime.py`
- Modify: `src/repairpilot/ports/__init__.py`
- Modify: `src/repairpilot/domain/errors.py`
- Create: `tests/unit/domain/test_lease.py`
- Create: `tests/contract/ports/test_persistence_ports.py`
- Modify: `tests/unit/domain/test_errors.py`
- Modify: `tests/contract/schemas/event.schema.json`（仅通过生成器更新）

**Interfaces:**
- Produces: `RunLease(run_id: UUID, owner_id: UUID, expires_at: UtcDateTime)`
- Produces: `RunStore.save(run, *, expected_version: int | None) -> None`
- Produces: `RunStore.get(run_id) -> AgentRun | None`
- Produces: `LeaseStore.acquire(run_id, owner_id, *, now, ttl_seconds) -> RunLease | None`
- Produces: `LeaseStore.renew(lease, *, now, ttl_seconds) -> bool`
- Produces: `LeaseStore.release(lease) -> None`
- Produces: `ArtifactStore.put/get/list`
- Produces: `WorkspaceRuntime.create/attach/destroy`
- Produces: `ErrorCode.RUN_VERSION_CONFLICT`
- Produces: `ErrorCode.RUN_LEASE_CONFLICT`
- Produces: `ErrorCode.RUN_NOT_RESUMABLE`
- Produces: `ErrorCode.DATABASE_UNAVAILABLE`

**关键失败测试：**
- `test_run_lease_requires_aware_expiry`
- `test_run_lease_is_frozen`
- `test_persistence_port_fakes_conform_to_protocols`
- `test_persistence_error_codes_are_stable`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/domain/test_lease.py tests/contract/ports/test_persistence_ports.py tests/unit/domain/test_errors.py -q`；确认失败原因是 Port、RunLease 或 ErrorCode 不存在。
- [x] 用冻结 Pydantic DomainModel 定义 RunLease；Port 只依赖 Domain 类型。
- [x] 更新 `ports/__init__.py` 导出；保留旧 WorkspaceProvider 到 Task 4 完成迁移。
- [x] 重跑目标测试及 `uv run python -m tests.contract.update_schema_snapshots`，只接受预期 ErrorCode 变化。
- [x] 运行 Ruff、ty、Pyright、import-linter；提交：`feat(persistence): 定义恢复 Port 与租约契约`

### Task 2: 建立 PostgreSQL 配置、表结构与 Alembic 迁移

**Files:**
- Create: `compose.yaml`
- Create: `alembic.ini`
- Create: `migrations/env.py`
- Create: `migrations/script.py.mako`
- Create: `migrations/versions/0001_initial_persistence.py`
- Create: `src/repairpilot/adapters/database/__init__.py`
- Create: `src/repairpilot/adapters/database/engine.py`
- Create: `src/repairpilot/adapters/database/tables.py`
- Create: `tests/integration/database/__init__.py`
- Create: `tests/integration/database/conftest.py`
- Create: `tests/integration/database/test_migrations.py`
- Create: `tests/unit/adapters/database/test_tables.py`
- Modify: `src/repairpilot/config/settings.py`
- Modify: `tests/unit/config/test_settings.py`
- Modify: `pyproject.toml`、`uv.lock`

**Interfaces:**
- Produces: `Settings.database_url: SecretStr | None`
- Produces: `create_database_engine(settings) -> AsyncEngine`
- Produces: SQLModel 表 `AgentRunRow`、`AgentEventRow`、`AgentCheckpointRow`、`AgentArtifactRow`
- 表约束与设计第 5 节一致，包括 `(run_id, sequence)` 和 `(run_id, version)`。

**关键失败测试：**
- `test_database_url_is_secret_and_optional`
- `test_metadata_contains_expected_tables`
- `test_event_sequence_has_unique_constraint`
- `test_checkpoint_version_has_unique_constraint`
- `test_initial_migration_upgrades_and_downgrades`

**TDD 步骤：**
- [x] 通过 `uv add "sqlmodel" "sqlalchemy[asyncio]" "asyncpg" "alembic"` 安装项目依赖，更新 lock；不安装到全局。
- [x] 启动 `docker compose up -d postgres`，先运行迁移测试确认目标表不存在而失败。
- [x] 实现 Settings、Engine、SQLModel 表和首个 Alembic migration；使用 JSONB 保存设计中的复合字段。
- [x] 运行 `uv run alembic upgrade head`、目标 DB 测试和 `uv run alembic downgrade base`，再 upgrade 验证可重复。
- [x] 运行 Ruff、ty、Pyright、import-linter；提交：`feat(db): 建立 PostgreSQL 持久化骨架`

### Task 3: 实现 PostgreSQL RunStore 与 EventStore

**Files:**
- Create: `src/repairpilot/adapters/database/run_store.py`
- Create: `src/repairpilot/adapters/database/event_store.py`
- Create: `tests/integration/database/test_run_store.py`
- Create: `tests/integration/database/test_event_store.py`
- Modify: `tests/integration/database/conftest.py`

**Interfaces:**
- Consumes: `RunStore`、`EventStore`、SQLModel rows、AsyncSession factory
- Produces: `PostgresRunStore(session_factory)`
- Produces: `PostgresEventStore(session_factory)`
- Event 读取使用 `TypeAdapter(AgentEvent)` 从强类型 payload 重建判别联合。

**关键失败测试：**
- `test_run_round_trip_preserves_all_projection_fields`
- `test_run_update_uses_optimistic_version`
- `test_create_conflicts_on_existing_run_id`
- `test_event_round_trip_preserves_typed_payload`
- `test_event_append_rejects_stale_expected_sequence`
- `test_event_append_rejects_duplicate_sequence`
- `test_checkpoint_save_requires_committed_event`
- `test_checkpoint_versions_are_monotonic`

**TDD 步骤：**
- [x] 使用隔离 schema 和真实 PostgreSQL 写测试；先确认 Store 类不存在。
- [x] 实现 Run 序列化/反序列化和乐观更新；不得用 ORM Row 泄漏到 Domain。
- [x] 实现 Event append/read 和 Checkpoint 验证；数据库唯一约束与业务校验同时生效。
- [x] 测试事务回滚后无部分 Event/Checkpoint。
- [x] 运行目标 DB 测试、Ruff、ty、Pyright；提交：`feat(db): 实现 Run 与 Event 持久化`

### Task 4: 实现租约、Artifact 持久化与 Workspace 重连

**Files:**
- Create: `src/repairpilot/adapters/database/lease_store.py`
- Create: `src/repairpilot/adapters/database/artifact_store.py`
- Modify: `src/repairpilot/adapters/workspace/local_workspace.py`
- Delete: `src/repairpilot/ports/workspace.py`
- Modify: `src/repairpilot/ports/__init__.py`
- Modify: `src/repairpilot/adapters/artifacts/local.py`
- Create: `tests/integration/database/test_lease_store.py`
- Create: `tests/integration/database/test_artifact_store.py`
- Modify: `tests/unit/adapters/workspace/test_local_workspace.py`
- Modify: `tests/contract/ports/test_protocol_conformance.py`

**Interfaces:**
- Produces: `PostgresLeaseStore.acquire/renew/release`
- Produces: `PostgresArtifactStore.put/get/list`
- Produces: `LocalWorkspaceRuntime.create/attach/destroy`
- `attach` 根据 `workspace_id` 恢复内部 Handle，并验证 READY、目录和 Git Commit。

**关键失败测试：**
- `test_lease_acquire_is_atomic_for_one_owner`
- `test_expired_lease_can_be_taken_but_live_lease_cannot`
- `test_lease_renew_requires_owner`
- `test_artifact_content_and_metadata_round_trip`
- `test_artifact_hash_mismatch_is_rejected`
- `test_workspace_attach_restores_read_and_patch_state`
- `test_workspace_attach_rejects_missing_or_wrong_commit`

**TDD 步骤：**
- [x] 先写真实 DB Lease/Artifact 和临时 Workspace attach 测试，确认 RED。
- [x] 实现 SQL 条件更新租约，避免 select-then-update 竞争。
- [x] 实现文件写入 + 元数据提交与读取校验；迁移 WorkspaceProvider 调用到 WorkspaceRuntime。
- [x] 运行目标测试、现有 Workspace/Docker Integration、Ruff、ty、Pyright、import-linter。
- [x] 提交：`feat(storage): 实现租约、Artifact 与 Workspace 重连`

### Task 5: 在 AgentLoop 安全检查点持久化

**Files:**
- Create: `src/repairpilot/runtime/loop_state.py`
- Modify: `src/repairpilot/runtime/loop.py`
- Create: `tests/component/runtime/test_checkpoint_persistence.py`
- Modify: `tests/component/runtime/test_agent_loop_success.py`

**Interfaces:**
- Produces: `LoopCheckpointState(observations, records, summary_artifact_id, completed_tool_call_ids, last_test_status)`
- Produces: `CheckpointWriter = Callable[[AgentRun, Checkpoint], Awaitable[None]]`
- `AgentLoop(..., checkpoint_writer: CheckpointWriter | None = None, next_checkpoint_version: int = 1)`
- 未注入 Writer 时保持 V1-06 行为；注入后按设计安全点写 Checkpoint 和 `CHECKPOINT_SAVED`。

**关键失败测试：**
- `test_checkpoint_saved_after_run_started`
- `test_checkpoint_saved_after_tool_observation`
- `test_checkpoint_saved_after_context_compaction`
- `test_checkpoint_contains_completed_tool_ids_and_summary_artifact`
- `test_checkpoint_event_sequence_is_contiguous`
- `test_without_checkpoint_writer_events_remain_unchanged`

**TDD 步骤：**
- [x] 使用固定 Clock/ID/Writer 先写 Component 测试，确认 RED。
- [x] 提取 LoopState 维护逻辑，避免 observations、records、completed IDs 和 summary artifact 漂移。
- [x] 实现安全点 Checkpoint 构造；Writer 成功后追加 `CHECKPOINT_SAVED`，失败进入稳定错误。
- [x] 检查 Checkpoint 的 `next_step`、version、last_event_sequence 和时间边界。
- [x] 运行全部 Unit/Component；提交：`feat(checkpoint): 在安全点持久化执行状态`

### Task 6: 事件重放、LoopState 重建与 AgentLoop.resume

**Files:**
- Create: `src/repairpilot/runtime/replay.py`
- Modify: `src/repairpilot/runtime/loop_state.py`
- Modify: `src/repairpilot/runtime/event_journal.py`
- Modify: `src/repairpilot/runtime/loop.py`
- Create: `tests/unit/runtime/test_replay.py`
- Modify: `tests/unit/runtime/test_event_journal.py`
- Create: `tests/component/runtime/test_agent_loop_resume.py`

**Interfaces:**
- Produces: `EventReplay.reconstruct(checkpoint, events, context_summary) -> LoopState`
- Produces: `EventJournal(..., start_sequence: int = 0)`
- Produces: `AgentLoop.resume(run, state) -> AgentRun`
- `resume` 要求 Run=RUNNING、Workspace=READY，不重复 RUN_CREATED/RUN_STARTED。

**关键失败测试：**
- `test_replay_keeps_observations_records_and_completed_tool_ids`
- `test_replay_maps_tool_name_to_observation_records`
- `test_replay_rejects_tool_started_without_terminal_event`
- `test_event_journal_continues_from_existing_sequence`
- `test_agent_loop_resume_starts_at_next_step`
- `test_resume_does_not_repeat_completed_handler`
- `test_resume_terminal_run_is_rejected`

**TDD 步骤：**
- [ ] 先用持久化形态的 Event Fixture 写 Replay/Resume 测试，确认 RED。
- [ ] 实现严格事件扫描；未完成 `TOOL_STARTED` 抛 `CHECKPOINT_INVALID`，不尝试重试。
- [ ] 修改 EventJournal 起始序号；实现 `resume` 主循环入口，共享原 Loop 执行逻辑。
- [ ] 验证 RUN_RESUMED 后第一个新 Event 序号为 previous+1。
- [ ] 运行 Unit/Component；提交：`feat(resume): 从持久化事件重建并继续 Run`

### Task 7: 实现 Application RunRecoveryService 与租约心跳

**Files:**
- Create: `src/repairpilot/application/recovery.py`
- Create: `tests/component/application/test_recovery_service.py`
- Modify: `src/repairpilot/runtime/event_journal.py`

**Interfaces:**
- Produces: `RunRecoveryService(run_store, event_store, lease_store, workspace_runtime, artifact_store, loop_factory, clock, id_factory)`
- Produces: `RunRecoveryService.resume(run_id, owner_id, *, lease_ttl_seconds=60) -> AgentRun`
- 使用 async lease heartbeat 在 TTL/3 周期续租，结束或取消时释放。

**关键失败测试：**
- `test_terminal_run_is_rejected_without_lease`
- `test_lease_conflict_prevents_workspace_and_provider_calls`
- `test_missing_checkpoint_returns_not_resumable`
- `test_recovery_attaches_workspace_and_appends_run_resumed`
- `test_heartbeat_renews_lease_while_loop_runs`
- `test_recovery_releases_lease_on_success_and_failure`
- `test_database_error_mapping_hides_connection_details`

**TDD 步骤：**
- [ ] 用真实 Domain 对象和内存 Fake Stores 写恢复编排失败测试。
- [ ] 实现可取消 LeaseKeeper，确保续租失败时停止执行，不继续无租约运行。
- [ ] 恢复顺序固定为 validate -> acquire -> attach -> replay -> RUN_RESUMED -> loop -> release。
- [ ] 只使用 ArtifactStore 读取 Summary，不向日志输出内容。
- [ ] 运行 Component 及架构门禁；提交：`feat(recovery): 编排租约与持续 Run 恢复`

### Task 8: PostgreSQL 与 Workspace 真实恢复集成

**Files:**
- Create: `tests/integration/database/test_recovery_integration.py`
- Modify: `tests/integration/database/conftest.py`
- Modify: `.github/workflows/ci.yml`
- Modify: `compose.yaml`
- Modify: `README.md`

**Interfaces:**
- 使用真实 PostgreSQL、真实 Local Workspace 和新 Store/新 Session 实例验证跨请求恢复语义。
- CI 增加 postgres service、迁移和 Database Integration 门禁。

**关键失败测试：**
- `test_interrupted_run_resumes_from_latest_checkpoint`
- `test_completed_tool_side_effect_is_not_repeated_after_restart`
- `test_partial_workspace_changes_survive_reconnect`
- `test_resume_appends_contiguous_events_on_new_store_instance`
- `test_two_recovery_attempts_allow_only_one_owner`
- `test_terminal_run_cannot_resume`

**TDD 步骤：**
- [ ] 构造“第一轮工具已完成，模型下一次调用前中断”的持久化 Fixture；确认当前恢复测试 RED。
- [ ] 用新 Engine/Store/Loop 实例完成恢复，断言 Handler 未重复调用、Patch 仍在、Event 连续。
- [ ] 运行 PostgreSQL Integration、现有 Docker Integration、迁移 up/down。
- [ ] CI 使用独立 PostgreSQL service；README 加入本地 Compose、迁移和恢复测试命令。
- [ ] 提交：`test(recovery): 验证 PostgreSQL 与 Workspace 跨进程恢复`

### Task 9: 更新阶段文档、完整门禁并打标签

**Files:**
- Create: `docs/stages/v1-07-event-checkpoint-resume.md`
- Modify: `README.md`
- Modify: `docs/README.md`
- Modify: `docs/engineering/progress.md`
- Modify: `docs/engineering/roadmap.md`
- Modify: `docs/engineering/architecture.md`
- Modify: `docs/engineering/agent-protocol.md`
- Modify: `docs/engineering/testing-and-evaluation.md`
- Modify: `docs/versions/v1/domain-model.md`
- Modify: `docs/adr/0002-persistent-run-recovery.md`
- Modify: `docs/superpowers/specs/2026-11-28-v1-07-event-checkpoint-resume-design.md`

**关键收口内容：**
- 记录 PostgreSQL 表、Alembic revision、Lease、Checkpoint 和 Resume 的实际结果。
- 记录不完整工具不重试、Event/投影最终一致和本地 Workspace 限制。
- 不输出数据库 URL、SQL 内容、Workspace 路径或 Artifact 正文。

**完整验证：**
```powershell
docker compose up -d postgres
uv sync --all-groups
uv run alembic upgrade head
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
git diff --check
```

**TDD 步骤：**
- [ ] 先用 `rg` 检查“没有数据库/恢复”等过期描述。
- [ ] 更新文档与阶段报告；所有强结论附实际测试和迁移证据。
- [ ] 执行完整门禁；任何失败先修复并重跑。
- [ ] 提交：`docs(v1-07): 完成 Event Checkpoint Resume 阶段收口`
- [ ] 创建轻量标签 `v1.07-event-checkpoint-resume` 并停止，不进入 V1-08。

## Task Dependency Order

`1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9`

Task 2 依赖 Task 1 的 Port 契约；Task 3/4 可以按同顺序实施，但共享同一迁移和
SessionFactory。Task 5 只增加 Checkpoint 写入，Task 6 才增加 Resume。Task 7 不得
把数据库类型泄漏进 Runtime。Task 8 必须使用真实 PostgreSQL，不以 SQLite/Fake 代替。

## Plan Self-Review

- Spec coverage：七个 Port、PostgreSQL 四表、迁移、租约、Workspace attach、Checkpoint、
  Event 重放、RunResumed、不完整工具拒绝和跨进程恢复均有任务。
- Scope：没有加入 API、CLI、认证、Idempotency-Key、审批交互或远程 Workspace。
- Type consistency：统一使用 `RunLease`、`RunStore`、`LeaseStore`、`ArtifactStore`、
  `WorkspaceRuntime`、`LoopState`、`CheckpointWriter` 和 `RunRecoveryService`。
- Security：数据库 URL 使用 SecretStr；路径、SQL、租约 owner 和 Artifact 正文均禁止
  进入日志。
