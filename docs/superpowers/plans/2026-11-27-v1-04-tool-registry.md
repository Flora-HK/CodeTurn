# RepairPilot V1-04 Tool Registry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立白名单 Tool Registry、六个窄 Schema、可信权限决策和 AgentLoop 预检集成。

**Architecture:** Registry 先解析并校验 Action 参数，再依据注册元数据和可信 AUTO 配置产生权限决策。只有 ALLOW 才执行注入 Handler；ASK 进入等待审批；未知、非法和 DENY 返回失败 Observation。真实 I/O 留给 V1-05。

**Tech Stack:** Python 3.14、Pydantic 2、pytest、Ruff、ty、Pyright、import-linter、uv。

**Spec:** `docs/superpowers/specs/2026-11-27-v1-04-tool-registry-design.md`

## Global Constraints

- 只实现 V1-04，不实现文件、Patch、Git、进程、Docker、数据库或审批恢复。
- Domain/Runtime 不访问网络、宿主文件系统或真实时间/随机数。
- 所有工具参数和结果模型冻结、禁止额外字段并声明边界。
- 未注册、非法参数和未授权操作不得进入 Handler。
- 模型参数不能提升权限；AUTO 只能来自可信配置。
- ASK 不自动批准，DENY/错误返回可恢复 Observation。
- 每个任务执行 TDD：失败测试、确认失败、最小实现、通过、提交。
- 不复制第三方代码，不启动子代理，不修改 `main`，不 push。

## Task 1: Domain 权限与工具错误契约

**Files**

- Modify: `src/repairpilot/domain/enums.py`
- Modify: `src/repairpilot/domain/errors.py`
- Modify: `tests/unit/domain/test_errors.py`
- Modify: `tests/contract/schemas/event.schema.json`

**Interfaces**

- Produces: `ToolPermissionMode`
- Produces: `ToolRiskLevel`
- Produces: `ErrorCode.TOOL_NOT_FOUND`
- Produces: `ErrorCode.TOOL_ARGUMENT_INVALID`
- Produces: `ErrorCode.TOOL_DENIED`

- [ ] Add tests for enum values and new ErrorCode values.
- [ ] Run the focused tests and confirm the new symbols are missing.
- [ ] Add the enums and error codes.
- [ ] Regenerate the Event Schema snapshot.
- [ ] Run focused tests, Ruff, ty, and Pyright.
- [ ] Commit: `feat(tools): 增加工具权限与错误契约`.

## Task 2: 六个工具参数与结果 Schema

**Files**

- Create: `src/repairpilot/runtime/tools/__init__.py`
- Create: `src/repairpilot/runtime/tools/schemas.py`
- Create: `tests/unit/runtime/tools/test_tool_schemas.py`

**Interfaces**

- Produces: `ToolResultBase`
- Produces: `ListFilesArguments`, `ListFilesResult`
- Produces: `SearchCodeArguments`, `SearchCodeResult`
- Produces: `ReadFileArguments`, `ReadFileResult`
- Produces: `ApplyPatchArguments`, `ApplyPatchResult`
- Produces: `RunTestsArguments`, `RunTestsResult`
- Produces: `GitDiffArguments`, `GitDiffResult`

**Required behavior**

- All models inherit `DomainModel` and reject extra fields.
- `read_file` prevents reversed ranges and ranges over 500 lines.
- `run_tests` has no free-form command field.
- `apply_patch` accepts only `unified_diff`.
- All result models expose summary, truncation, duration and progress.

- [ ] Add tests for valid inputs, extra fields, numeric/string limits and tool-specific constraints.
- [ ] Run the tests and confirm the schema module is missing.
- [ ] Implement the six argument/result pairs.
- [ ] Run focused tests, Ruff, ty, and Pyright.
- [ ] Commit: `feat(tools): 定义六个工具参数与结果 Schema`.

## Task 3: Tool Catalog 与 Policy

**Files**

- Create: `src/repairpilot/runtime/tools/catalog.py`
- Create: `src/repairpilot/runtime/tools/policy.py`
- Create: `tests/unit/runtime/tools/test_tool_catalog.py`
- Create: `tests/unit/runtime/tools/test_tool_policy.py`

**Interfaces**

- Produces: `ToolDefinition`
- Produces: `DEFAULT_TOOL_DEFINITIONS`
- Produces: `ToolPolicyConfig`
- Produces: `ToolPolicy.decide(definition, config) -> PolicyDecision`

**Required behavior**

- Catalog contains exactly the six specified tools with registered argument/result types.
- Read tools default ALLOW; patch/test default ASK; unknown defaults DENY.
- Trusted AUTO can elevate ASK only for names in `auto_enabled_tools`.
- DENY cannot be elevated.

- [ ] Add catalog metadata and policy decision tests.
- [ ] Run the tests and confirm catalog/policy modules are missing.
- [ ] Implement definitions, default catalog, policy configuration and decisions.
- [ ] Verify output/timeout/artifact/side-effect metadata exactly.
- [ ] Run focused tests, Ruff, ty, and Pyright.
- [ ] Commit: `feat(tools): 增加工具目录与可信权限决策`.

## Task 4: Tool Registry 预检与执行

**Files**

- Create: `src/repairpilot/runtime/tools/registry.py`
- Test: `tests/unit/runtime/tools/test_tool_registry.py`

**Interfaces**

- Consumes: Task 2 schemas and Task 3 catalog/policy
- Produces: `PreparedToolCall`
- Produces: `ToolRegistryConfig`
- Produces: `ToolRegistry.prepare(action, run) -> PreparedToolCall`
- Produces: `ToolRegistry.execute(prepared, run) -> ToolExecutionResult`

**Required behavior**

- `prepare()` validates name, arguments, digest and policy; it never calls Handler.
- Unknown names and invalid arguments return DENY plus stable error code.
- `execute()` rejects non-ALLOW preparation.
- Handler output must match the registered result model.
- Handler exceptions and invalid results map to `TOOL_EXECUTION_FAILED`.
- Result JSON cannot exceed registered `max_output_bytes`.

- [ ] Add failing tests for prepare, ASK, DENY, unknown tool, invalid arguments, result validation and output limit.
- [ ] Run tests and confirm Registry is missing.
- [ ] Implement Registry and test Handler adapters.
- [ ] Run focused tests, Ruff, ty, Pyright and import-linter.
- [ ] Commit: `feat(tools): 增加白名单 Registry 预检与执行`.

## Task 5: AgentLoop 接入 Tool Registry

**Files**

- Modify: `src/repairpilot/runtime/tooling.py`
- Modify: `src/repairpilot/runtime/loop.py`
- Modify: `tests/component/runtime/test_agent_loop_success.py`
- Modify: `tests/component/runtime/test_agent_loop_control_flow.py`
- Create: `tests/component/runtime/test_tool_registry_integration.py`

**Interfaces**

- Consumes: `ToolRegistry`
- Produces: Loop behavior for ALLOW, ASK, DENY, unknown and invalid tool calls
- Replaces: raw `ToolExecutor` injection

**Required behavior**

- ALLOW: POLICY_DECIDED, TOOL_STARTED, Handler, result and Observation.
- ASK: WAITING_APPROVAL and APPROVAL_REQUESTED; Handler not called.
- DENY/error: failed Observation, no TOOL_STARTED, Loop can continue.
- Existing finish, budget, no-progress and model-error behavior remains green.
- No raw exception text enters Events.

- [ ] Write failing integration tests for all five policy paths.
- [ ] Run tests and confirm Loop still expects the old executor.
- [ ] Migrate Loop to Registry and update test helpers.
- [ ] Run all Runtime/Component tests and static gates.
- [ ] Commit: `feat(runtime): 接入 Tool Registry 权限预检`.

## Task 6: Tool Schema 快照与 Component 矩阵

**Files**

- Modify: `tests/contract/schema_adapters.py`
- Create: `tests/contract/schemas/tool.schema.json`
- Modify: `tests/contract/schemas/event.schema.json`
- Create: `tests/contract/test_tool_schema_snapshots.py`
- Extend: `tests/component/runtime/test_tool_registry_integration.py`

**Interfaces**

- Consumes: six tool schemas, default catalog and Event schemas
- Produces: aggregate Tool Schema/catalog snapshot

**Required behavior**

- Snapshot covers all six tools and both argument/result models.
- Snapshot locks names, permissions, risk, timeout, output limit, Artifact and side-effect flags.
- Event ErrorCode snapshot contains the three new codes.
- Component matrix covers read ALLOW, ASK, trusted AUTO, DENY, unknown, invalid and Handler failure.

- [ ] Add snapshot and matrix tests.
- [ ] Run and confirm the new snapshot is missing.
- [ ] Add snapshot adapter and regenerate snapshots.
- [ ] Verify no secrets, host paths or implementation addresses enter snapshots.
- [ ] Run Unit, Contract and Component tests plus static gates.
- [ ] Commit: `test(tools): 锁定工具协议与权限矩阵`.

## Task 7: 全量门禁、CI 与阶段收口

**Files**

- Modify: `.github/workflows/ci.yml` if test paths change
- Modify: `README.md`
- Modify: `docs/engineering/progress.md`
- Create: `docs/stages/v1-04-tool-registry.md`

**Gate**

```powershell
uv sync --all-groups
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract tests/component -q
git diff --check
```

- [ ] Run the gate and record the real test count.
- [ ] Update README with V1-04 capabilities and explicit non-goals.
- [ ] Update progress and mark V1-05 as waiting for user confirmation.
- [ ] Write stage report with final tag, files, evidence, limits, deviations, reading order, five questions and one manual failure experiment.
- [ ] Re-run the final gate on the final tree.
- [ ] Commit: `docs(v1-04): 完成 Tool Registry 阶段收口`.
- [ ] Tag: `git tag v1.04-tool-registry`.
- [ ] Stop; do not start V1-05.

## Acceptance

- [ ] Six tools have strict frozen argument/result models.
- [ ] Catalog metadata and default permissions are contract-tested.
- [ ] Registry never executes unknown, invalid or denied calls.
- [ ] ASK enters WAITING_APPROVAL without Handler execution.
- [ ] DENY/errors become recoverable Observations.
- [ ] ALLOW preserves policy/tool/observation Event order.
- [ ] Tool and Event Schema snapshots current.
- [ ] Unit, Contract, Component and static gates pass.
- [ ] Worktree clean and `v1.04-tool-registry` points to final commit.
