# V1-06 Context Compaction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Do not dispatch subagents unless the user explicitly requests them.

**Goal:** 在 Agent Loop 中加入确定性 Token 估算、结构化摘要、摘要 Artifact 和显式 Context Compaction Event。

**Architecture:** Runtime 增加纯数据契约、TokenEstimator、ContextCompactionPolicy、ContextCompactor；ContextBuilder 使用摘要与最近工具记录构造请求。Loop 负责预算判断、Event 顺序和注入式 SummaryWriter，Adapter 层只负责把摘要写入现有 Artifact Store。

**Tech Stack:** Python 3.14、Pydantic 2、uv、pytest、Ruff、ty、Pyright、import-linter。

**Spec:** `docs/superpowers/specs/2026-11-27-v1-06-context-compaction-design.md`

## Global Constraints

- 只使用 `E:\Projects\repairpilot\.venv` 与 `uv`，不调用全局 Python 或 pip。
- 不修改 `main`、不 push、不使用 `reset --hard`、`checkout --` 或 `--force`。
- 压缩完全确定，不调用 `ModelProvider`，不读取 `.env`、DeepSeek Key 或宿主密钥。
- Domain/Runtime 不依赖 FastAPI、SQLAlchemy、Docker、httpx 或 Adapter。
- 原始 Event、Observation 和 Artifact 不得被覆盖；压缩只追加新记录。
- 摘要只复制结构化白名单字段，不包含完整输出、Prompt、环境变量或宿主路径。
- 压缩触发或预算检查必须发生在 `MODEL_REQUESTED` 和 Provider 调用前。
- `apply_patch` 和 `run_tests` 仍默认 ASK；本阶段不修改权限语义。
- 不实现 Embedding、检索、模型摘要、EventStore/Checkpoint 持久化或 Run API。
- 每个任务执行“失败测试 -> 确认 RED -> 最小实现 -> GREEN -> 局部门禁 -> 提交”。

## File Structure

```text
src/repairpilot/runtime/
├── context_models.py       # 运行时压缩数据契约
├── token_estimator.py      # 确定性 Token 估算
├── context_policy.py       # 触发条件与配置
├── context_compactor.py    # 结构化摘要
├── context_builder.py      # 摘要 + 最近记录构造请求
└── loop.py                 # 压缩编排和 Event

src/repairpilot/adapters/artifacts/
└── summary.py              # LocalArtifactWriter -> SummaryWriter

tests/unit/runtime/
├── test_context_models.py
├── test_token_estimator.py
├── test_context_policy.py
├── test_context_compactor.py
└── test_context_builder.py

tests/component/runtime/
└── test_context_compaction_loop.py
```

---

### Task 1: 定义压缩运行时契约和稳定错误

**Files:**
- Create: `src/repairpilot/runtime/context_models.py`
- Create: `tests/unit/runtime/test_context_models.py`
- Modify: `src/repairpilot/domain/errors.py`
- Modify: `tests/unit/domain/test_errors.py`
- Modify: `tests/contract/schemas/event.schema.json`（只通过生成器更新）

**Interfaces:**
- Produces: `ContextToolRecord(tool_call_id: UUID, tool_name: str, arguments_digest: str, observation: Observation)`
- Produces: `ContextSummary(text: str, source_observation_count: int, estimated_input_tokens: int)`
- Produces: `CompactionDraft(summary: ContextSummary)`
- Produces: `CompactionResult(summary: ContextSummary, summary_artifact_id: UUID)`
- Produces: `SummaryWriter = Callable[[AgentRun, str], Awaitable[UUID]]`
- Produces: `ErrorCode.CONTEXT_COMPACTION_FAILED`

**关键失败测试：**
- `test_context_tool_record_preserves_call_identity`
- `test_context_summary_rejects_empty_or_oversize_text`
- `test_context_summary_rejects_negative_counts`
- `test_context_compaction_error_has_stable_code`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/runtime/test_context_models.py tests/unit/domain/test_errors.py -q`；确认失败原因是契约与错误码不存在。
- [x] 用冻结 `dataclass(slots=True)` 定义运行时对象，并在构造边界执行长度/非负校验；错误消息不得包含输入正文。
- [x] 重跑目标测试并运行 `uv run python -m tests.contract.update_schema_snapshots`，只接受预期 ErrorCode 变化。
- [x] 运行 `uv run ruff format --check .`、`uv run ruff check .`、`uv run ty check --python .venv --project . src`、`uv run pyright`。
- [x] 提交：`feat(context): 定义压缩运行时契约`

### Task 2: 实现保守的确定性 Token 估算

**Files:**
- Create: `src/repairpilot/runtime/token_estimator.py`
- Create: `tests/unit/runtime/test_token_estimator.py`

**Interfaces:**
- Produces: `TokenEstimator.estimate_text(text: str) -> int`
- Produces: `TokenEstimator.estimate_request(request: ModelRequest) -> int`
- 规则：ASCII 每 4 字符 1 Token 向上取整；非 ASCII 每字符 1 Token；每条 Message 加 4 Token 开销。

**关键失败测试：**
- `test_empty_text_estimates_zero_tokens`
- `test_ascii_text_rounds_up_conservatively`
- `test_non_ascii_text_counts_one_token_per_character`
- `test_mixed_text_combines_ascii_and_non_ascii_cost`
- `test_request_adds_message_structure_overhead`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/runtime/test_token_estimator.py -q`；确认失败原因是 Estimator 不存在。
- [x] 实现纯函数式估算，不引入 tokenizer 依赖，不读取 Provider 或网络。
- [x] 重跑目标测试及 `uv run ruff check .`、`uv run ty check --python .venv --project . src`。
- [x] 提交：`feat(context): 增加确定性 Token 估算`

### Task 3: 实现压缩触发策略

**Files:**
- Create: `src/repairpilot/runtime/context_policy.py`
- Create: `tests/unit/runtime/test_context_policy.py`
- Modify: `src/repairpilot/runtime/token_estimator.py`

**Interfaces:**
- Produces: `ContextCompactionConfig(trigger_ratio=0.8, observation_ratio=0.4, keep_recent_records=6, min_compactible_records=2, duplicate_streak_limit=3, max_summary_chars=8000)`
- Produces: `CompactionDecision(should_compact: bool, reason: str | None, compactible_record_count: int)`
- Produces: `ContextCompactionPolicy.decide(run, records, estimated_input_tokens, remaining_input_tokens) -> CompactionDecision`
- 稳定 reason：`input_budget`、`observation_budget`、`duplicate_logs`、`record_limit`。

**关键失败测试：**
- `test_no_compaction_below_all_thresholds`
- `test_input_budget_ratio_triggers_compaction`
- `test_observation_budget_ratio_triggers_compaction`
- `test_three_identical_observations_trigger_compaction`
- `test_record_limit_triggers_only_when_old_records_exist`
- `test_invalid_config_is_rejected`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/runtime/test_context_policy.py -q`；确认失败原因是 Policy 和 Config 不存在。
- [x] 实现冻结配置、四个独立触发分支和 `compactible_record_count=max(len(records)-keep_recent, 0)`。
- [x] 重跑目标测试；确认重复判断使用 status、summary 和 structured_data，不使用易变时间字段。
- [x] 提交：`feat(context): 增加压缩触发策略`

### Task 4: 生成确定性结构化摘要

**Files:**
- Create: `src/repairpilot/runtime/context_compactor.py`
- Create: `tests/unit/runtime/test_context_compactor.py`
- Modify: `src/repairpilot/adapters/tools/tests.py`
- Modify: `tests/unit/adapters/tools/test_tests.py`

**Interfaces:**
- Produces: `ContextCompactor(config: ContextCompactionConfig)`
- Produces: `ContextCompactor.compact(run, records, previous_summary=None) -> CompactionDraft`
- 摘要正文是 JSON 对象，键排序稳定；最大长度为 `max_summary_chars`。
- `ContextSummary.estimated_input_tokens` 使用 `TokenEstimator.estimate_text()`。

**关键失败测试：**
- `test_summary_is_deterministic_for_same_inputs`
- `test_summary_keeps_task_test_command_status_and_budget`
- `test_summary_keeps_last_test_result_and_artifact_ids`
- `test_run_tests_summary_keeps_bounded_failure_excerpt`
- `test_run_tests_failure_excerpt_redacts_common_secret_assignments`
- `test_summary_keeps_changed_paths_patch_hash_and_errors`
- `test_summary_keeps_tool_call_id_name_and_digest_correspondence`
- `test_summary_does_not_copy_unlisted_structured_fields`
- `test_summary_does_not_include_secret_environment_or_absolute_paths`
- `test_summary_merges_previous_summary_without_exceeding_limit`

**TDD 步骤：**
- [x] 先写真实 `Observation` Fixture，覆盖成功读取、Patch、失败测试、DENY 和敏感未声明字段；运行目标测试确认 RED。
- [x] 让 `WorkspaceTestHandlers` 在现有 `summary` 字段中保留受控长度且脱敏的最后失败/断言摘录，不新增公开 Schema 字段。
- [x] 实现显式字段白名单和稳定 JSON 摘要；禁止 `model_dump()` 整对象透传。
- [x] 实现长度缩减顺序：超长自由文本 -> 上一版摘要 -> 旧工具映射；不得截断成非法 JSON。
- [x] 重跑目标测试及 `uv run ty check --python .venv --project . src`、`uv run pyright`。
- [x] 提交：`feat(context): 生成确定性结构化摘要`

### Task 5: 让 ContextBuilder 使用摘要和工具记录

**Files:**
- Modify: `src/repairpilot/runtime/context_builder.py`
- Modify: `src/repairpilot/runtime/loop.py`
- Modify: `tests/unit/runtime/test_context_builder.py`
- Modify: `tests/component/runtime/test_agent_loop_success.py`

**Interfaces:**
- Produces: `ContextBuilder.build(run, summary, records, *, remaining_output_tokens) -> ModelRequest`
- Loop 同时维护 `observations`（完成验证）和 `records`（上下文）；此任务先迁移记录与 Builder 调用，不启用压缩。
- 消息顺序：System Action -> 任务/仓库/测试命令 -> Summary（如有）-> 最近记录。
- 最近记录按产生顺序，路径和工具名保持无歧义。

**关键失败测试：**
- `test_context_contains_summary_before_recent_records`
- `test_recent_records_keep_call_id_and_tool_name`
- `test_context_without_summary_preserves_existing_task_behavior`
- `test_context_output_respects_character_and_record_limits`
- `test_context_rejects_non_positive_output_budget`
- `test_loop_keeps_completion_observations_and_context_records_separate`

**TDD 步骤：**
- [x] 修改现有测试形成新失败契约，运行 `uv run pytest tests/unit/runtime/test_context_builder.py -q`。
- [x] 最小修改 Builder；不得读取 Artifact 正文，只使用 `ContextSummary.text`。
- [x] 重跑目标测试及全部 Unit/Component，修复现有调用方兼容性。
- [x] 提交：`feat(context): 使用摘要与工具记录构建上下文`

### Task 6: 将摘要写入现有 Artifact Store

**Files:**
- Create: `src/repairpilot/adapters/artifacts/summary.py`
- Create: `tests/unit/adapters/artifacts/test_summary.py`
- Modify: `src/repairpilot/adapters/artifacts/__init__.py`

**Interfaces:**
- Produces: `build_summary_writer(artifacts: LocalArtifactWriter) -> SummaryWriter`
- Writer 写入 `ArtifactKind.SUMMARY`、`application/json` 和真实 `run.id`。
- 返回 `ArtifactRef.artifact_id`，不返回 `storage_ref`。

**关键失败测试：**
- `test_summary_writer_uses_run_and_workspace_ids`
- `test_summary_writer_stores_json_as_summary_artifact`
- `test_summary_writer_returns_artifact_id_not_storage_path`
- `test_summary_writer_propagates_artifact_failure`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/adapters/artifacts/test_summary.py -q`；确认 Writer 不存在。
- [x] 实现 async 闭包适配器，复用现有 `LocalArtifactWriter.write()`，不读取 `.env`。
- [x] 重跑目标 Artifact 测试及 `uv run lint-imports`。
- [x] 提交：`feat(context): 接入摘要 Artifact 写入`

### Task 7: 在 Agent Loop 中编排压缩、Event 和预算

**Files:**
- Modify: `src/repairpilot/runtime/loop.py`
- Modify: `src/repairpilot/domain/errors.py`
- Create: `tests/component/runtime/test_context_compaction_loop.py`
- Modify: `tests/component/runtime/test_agent_loop_success.py`
- Modify: `tests/component/runtime/test_agent_loop_control_flow.py`

**Interfaces:**
- Consumes: `TokenEstimator`、`ContextCompactionPolicy`、`ContextCompactor`、`SummaryWriter`
- Produces: `AgentLoop(..., summary_writer: SummaryWriter | None = None, compaction_policy=None, compactor=None)`
- Loop 同时维护 `observations`（完成验证）与 `records/summary`（上下文）。
- 未触发压缩时保持现有 Provider 调用次数和 Event 子序列。

**关键失败测试：**
- `test_large_context_compacts_before_model_request`
- `test_compaction_events_are_ordered_and_contiguous`
- `test_compacted_request_contains_summary_and_recent_records_only`
- `test_denied_and_successful_tool_records_keep_call_identity`
- `test_summary_writer_failure_fails_with_context_compaction_failed`
- `test_compaction_without_writer_fails_before_provider_call`
- `test_context_over_budget_after_compaction_fails_before_provider_call`
- `test_below_threshold_context_does_not_emit_compaction_events`

**TDD 步骤：**
- [x] 先写 Component 测试；Provider 使用 Scripted Mock，SummaryWriter 使用固定 ID Fake；运行目标测试确认 RED。
- [x] 在每次请求前构造候选 Context、估算剩余输入预算、执行 Policy/Compactor/Writer，再追加 Event。
- [x] `CONTEXT_COMPACTION_STARTED` 必须在摘要生成/写入前；仅在写入成功和请求重建后追加 COMPACTED。
- [x] 压缩或预算错误使用稳定失败路径，保证不追加 `MODEL_REQUESTED`。
- [x] 运行目标 Component 及 `uv run pytest tests/unit tests/contract tests/component -q`。
- [x] 提交：`feat(context): 接入显式上下文压缩循环`

### Task 8: 验证恢复信息与完整回归

**Files:**
- Modify: `tests/component/runtime/test_context_compaction_loop.py`
- Create: `tests/component/runtime/test_context_recovery.py`
- Modify: `README.md`

**Interfaces:**
- 使用压缩摘要重建的 `ModelRequest` 必须包含任务、测试命令、最后测试状态、修改文件、错误、下一步和最近 Tool Call 映射。
- 现有 Docker Integration 继续证明 Workspace/Sandbox 行为无回归。

**关键失败测试：**
- `test_compacted_context_keeps_recovery_requirements`
- `test_compacted_context_keeps_last_failed_assertion_summary`
- `test_compacted_context_keeps_modified_paths_and_patch_hash`
- `test_compacted_context_keeps_unresolved_error_and_next_hint`
- `test_compaction_does_not_add_model_calls_or_read_provider_secrets`
- `test_existing_tool_registry_and_docker_integration_still_pass`

**TDD 步骤：**
- [x] 先写恢复信息 Component 测试，运行并确认摘要缺少至少一个恢复字段时失败。
- [x] 修正 Compactor 白名单或 Builder 顺序，使摘要重建能直接回答“当前目标、最后证据、下一步”。
- [x] 运行 `uv run pytest tests/component/runtime/test_context_recovery.py tests/component/runtime/test_context_compaction_loop.py -q`。
- [x] 运行 `uv run pytest tests/integration -q -m integration`，确认 V1-05 Docker 闭环无回归。
- [x] 提交：`test(context): 验证压缩恢复信息与回归`

### Task 9: 更新阶段文档、运行完整门禁并打标签

**Files:**
- Create: `docs/stages/v1-06-context-compaction.md`
- Modify: `README.md`
- Modify: `docs/README.md`
- Modify: `docs/engineering/progress.md`
- Modify: `docs/engineering/roadmap.md`
- Modify: `docs/engineering/agent-protocol.md`
- Modify: `docs/engineering/testing-and-evaluation.md`
- Modify: `docs/superpowers/specs/2026-11-27-v1-06-context-compaction-design.md`

**关键收口内容：**
- 记录 9 个任务提交、实际测试数量、压缩触发证据和摘要样例（不得包含敏感信息）。
- 记录字符级估算限制、摘要事实边界和未实现持久化能力。
- 删除“当前没有 Context Compaction”等过期描述。

**完整验证：**
```powershell
uv sync --all-groups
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
- [ ] 先用 `rg` 检查 README、roadmap、progress 和工程协议中的过期能力描述。
- [ ] 更新文档并写阶段开发报告；不得包含 `.env`、API Key、完整环境变量或完整 Prompt。
- [ ] 运行完整门禁；失败时先修复并重跑，不以局部结果代替完整门禁。
- [ ] 提交：`docs(v1-06): 完成 Context Compaction 阶段收口`
- [ ] 全部门禁通过后创建轻量标签 `v1.06-context-compaction` 并停止，不进入 V1-07。

## Task Dependency Order

`1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9`

Task 6 只负责 Adapter 接线；Task 7 才修改 Loop。Task 8 不得用 Mock 替代现有真实
Docker Integration 回归。任何摘要语义、Event 字段或 Port 变化必须停止并更新设计。

## Plan Self-Review

- Spec coverage：代码结构、Token 估算、四类触发、摘要白名单、Artifact、Event、
  预算和恢复测试均有任务对应。
- Scope：没有加入模型摘要、检索、持久化、Run API 或 V1.5 功能。
- Type consistency：统一使用 `ContextToolRecord`、`ContextSummary`、
  `CompactionDraft`、`CompactionResult`、`SummaryWriter` 和
  `ContextCompactionPolicy`。
- Security：所有测试与文档均禁止读取 `.env` 或复制 Provider 密钥。
