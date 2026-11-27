# V1-05 Workspace 与 Sandbox Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Do not dispatch subagents unless the user explicitly requests them.

**Goal:** 在现有 Tool Registry 后接入隔离临时 Workspace、路径安全和禁网 Docker Sandbox，并实现六个真实工具 Handler。

**Architecture:** Workspace Adapter 通过可信 `repo_ref` 映射创建 Git 临时快照；文件工具在快照内经过统一路径策略执行，测试命令由一次性 Docker 容器执行。Domain/Runtime 不依赖 Docker、Adapter 或宿主路径，Artifact 保持有界且只存于 Workspace 之外的临时目录。

**Tech Stack:** Python 3.14、Pydantic 2、uv、pytest、Git CLI、Docker CLI、Ruff、ty、Pyright、import-linter。

**Spec:** `docs/superpowers/specs/2026-11-27-v1-05-workspace-sandbox-design.md`

## Global Constraints

- 只使用 `E:\Projects\repairpilot\.venv` 与 `uv`，不调用全局 Python 或 pip。
- 不修改 `main`、不 push、不使用 `reset --hard`、`checkout --` 或 `--force`。
- Domain/Runtime 不得依赖 FastAPI、SQLAlchemy、Docker、httpx 或 Adapter。
- `repo_ref` 只解析可信构造参数中的映射，不接受模型提供的宿主路径。
- 原仓库不得被修改；所有 Workspace 位于独立临时目录。
- 所有工具路径相对 Workspace Root，拒绝绝对路径、Drive/UNC、父目录和符号链接逃逸。
- 命令始终使用参数数组，不经过 Shell；只允许 `pytest` 或 `python -m pytest` 前缀。
- Docker 默认 `--network none`、非 root、只读根文件系统，并限制 CPU、内存、PID、文件和时间。
- `apply_patch` 和 `run_tests` 生产默认 ASK；测试只能通过可信 `auto_enabled_tools` 放行。
- 不实现 Context Compaction、EventStore/Checkpoint 持久化、Run API、审批恢复、真实模型或评测。
- 每个任务先写失败测试、记录失败原因、最小实现、通过局部门禁后独立提交。

## File Structure

```text
src/repairpilot/domain/errors.py
src/repairpilot/runtime/tools/registry.py
src/repairpilot/runtime/loop.py

src/repairpilot/adapters/workspace/
├── __init__.py
├── handles.py
├── snapshot.py
├── paths.py
└── local_workspace.py

src/repairpilot/adapters/tools/
├── __init__.py
├── files.py
├── git.py
├── tests.py
└── wiring.py

src/repairpilot/adapters/sandbox/
├── __init__.py
├── policy.py
└── docker.py

src/repairpilot/adapters/artifacts/
├── __init__.py
└── local.py

docker/sandbox/
├── Dockerfile
└── .dockerignore
```

---

### Task 1: 保留工具稳定错误并统一执行超时

**Files:**
- Modify: `src/repairpilot/domain/errors.py`
- Modify: `src/repairpilot/runtime/tools/registry.py`
- Modify: `src/repairpilot/runtime/loop.py`
- Modify: `tests/unit/domain/test_errors.py`
- Modify: `tests/unit/runtime/tools/test_tool_registry.py`
- Modify: `tests/component/runtime/test_agent_loop_control_flow.py`
- Modify: `tests/contract/schemas/event.schema.json`（只通过生成器更新）

**Interfaces:**
- Produces: `ErrorCode.WORKSPACE_UNAVAILABLE`
- Produces: `ErrorCode.SANDBOX_UNAVAILABLE`
- Produces: `ErrorCode.TOOL_TIMEOUT`
- Produces: `WorkspaceUnavailable`、`SandboxUnavailable`、`ToolTimeout`，均为带稳定 `code` 的 `DomainError`。
- Produces: `ToolExecutionFailure(message: str, *, code: ErrorCode = ErrorCode.TOOL_EXECUTION_FAILED)`
- Produces: `ToolRegistry.execute()` 捕获 `DomainError` 时沿用其 `code`，并以注册项 `timeout_seconds` 限制 Handler。

**关键失败测试：**
- `test_stable_error_codes_include_workspace_and_sandbox`
- `test_registry_preserves_handler_domain_error_code`
- `test_registry_maps_handler_timeout_to_tool_timeout`
- `test_loop_records_original_tool_failure_code`

**TDD 步骤：**
- [x] 先写上述测试并运行 `uv run pytest tests/unit/domain/test_errors.py tests/unit/runtime/tools/test_tool_registry.py tests/component/runtime/test_agent_loop_control_flow.py -q`；确认失败原因是缺少枚举、错误透传或超时映射。
- [x] 最小修改错误模型、Registry 和 Loop；不得吞掉稳定错误码或暴露异常正文。
- [x] 重新运行目标测试并运行 `uv run python -m tests.contract.update_schema_snapshots`；确认只出现预期 ErrorCode 快照变化。
- [x] 运行 `uv run ruff format --check .`、`uv run ruff check .`、`uv run ty check --python .venv --project . src`、`uv run pyright`、`uv run pytest tests/unit tests/contract tests/component -q`。
- [x] 提交：`fix(tools): 保留工具稳定失败码并统一超时`

### Task 2: 创建可信来源的临时 Workspace 快照

**Files:**
- Create: `src/repairpilot/adapters/workspace/__init__.py`
- Create: `src/repairpilot/adapters/workspace/handles.py`
- Create: `src/repairpilot/adapters/workspace/snapshot.py`
- Create: `src/repairpilot/adapters/workspace/local_workspace.py`
- Create: `tests/unit/adapters/workspace/__init__.py`
- Create: `tests/unit/adapters/workspace/test_local_workspace.py`
- Modify: `src/repairpilot/domain/errors.py`

**Interfaces:**
- Produces: `WorkspaceHandle(workspace_id: UUID, repo_root: Path, artifacts_root: Path)`
- Produces: `WorkspaceHandleStore.get(workspace_id: UUID) -> WorkspaceHandle`
- Produces: `LocalWorkspaceProvider(*, sources: Mapping[str, Path], workspace_root: Path, handles: WorkspaceHandleStore, clock: Callable[[], datetime], id_factory: Callable[[], UUID])`
- Produces: `LocalWorkspaceProvider.create(spec: WorkspaceSpec) -> WorkspaceRef`
- Produces: `LocalWorkspaceProvider.destroy(workspace: WorkspaceRef) -> None`
- Produces: `clone_snapshot(source: Path, destination: Path, base_commit: str | None) -> str`

**关键失败测试：**
- `test_create_copies_registered_source_without_changing_original`
- `test_unknown_repo_ref_is_rejected_without_creating_directory`
- `test_base_commit_controls_snapshot_and_is_reported`
- `test_snapshot_has_no_origin_or_host_git_config`
- `test_destroy_removes_repo_and_artifact_directories`
- `test_failed_create_removes_partial_workspace`

**TDD 步骤：**
- [x] 使用 `tmp_path` 创建真实 Git Fixture；先写测试并运行 `uv run pytest tests/unit/adapters/workspace/test_local_workspace.py -q`。
- [x] 确认失败原因是 Provider、句柄或快照不存在；测试不得访问网络。
- [x] 实现来源白名单、临时目录、Git 克隆/固定 Commit、远程清理、READY 返回和销毁清理。
- [x] 重跑目标测试及 `uv run ty check --python .venv --project . src`、`uv run pyright`。
- [x] 提交：`feat(workspace): 创建可信来源的临时仓库快照`

### Task 3: 建立统一 Workspace 路径与允许范围防护

**Files:**
- Create: `src/repairpilot/adapters/workspace/paths.py`
- Create: `tests/unit/adapters/workspace/test_paths.py`
- Modify: `src/repairpilot/adapters/workspace/__init__.py`

**Interfaces:**
- Produces: `WorkspacePathGuard(root: Path, allowed_paths: tuple[str, ...] = ())`
- Produces: `WorkspacePathGuard.resolve_file(path: str) -> Path`
- Produces: `WorkspacePathGuard.resolve_directory(path: str) -> Path`
- Produces: `WorkspacePathGuard.resolve_for_write(path: str) -> Path`
- Produces: `WorkspacePathGuard.validate_glob(pattern: str) -> str`
- Produces: `WorkspacePathGuard.relative(path: Path) -> str`
- 所有方法越界时抛出 `WorkspaceEscape`，错误与日志不得包含解析后的宿主绝对路径。

**关键失败测试：**
- `test_relative_path_resolves_inside_root`
- `test_absolute_drive_unc_parent_and_nul_paths_are_rejected`
- `test_symlink_escape_is_rejected`
- `test_hidden_and_sensitive_paths_are_denied`
- `test_allowed_paths_limit_reads_and_writes`
- `test_glob_cannot_escape_or_target_hidden_metadata`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/adapters/workspace/test_paths.py -q`；确认当前失败原因是防护类型不存在。符号链接测试在无权限的 Windows 环境允许明确 skip。
- [x] 实现相对路径规范化、真实路径包含检查、父目录检查、允许子树、隐藏/敏感拒绝和 Glob 校验。
- [x] 重跑目标测试；额外运行 `uv run lint-imports`。
- [x] 提交：`feat(workspace): 增加路径穿越与符号链接防护`

### Task 4: 实现有界只读文件工具

**Files:**
- Create: `src/repairpilot/adapters/tools/__init__.py`
- Create: `src/repairpilot/adapters/tools/files.py`
- Create: `tests/unit/adapters/tools/__init__.py`
- Create: `tests/unit/adapters/tools/test_files.py`

**Interfaces:**
- Produces: `WorkspaceReadHandlers(handles: WorkspaceHandleStore)`
- Produces: `WorkspaceReadHandlers.list_files(arguments: DomainModel, run: AgentRun) -> ListFilesResult`
- Produces: `WorkspaceReadHandlers.search_code(arguments: DomainModel, run: AgentRun) -> SearchCodeResult`
- Produces: `WorkspaceReadHandlers.read_file(arguments: DomainModel, run: AgentRun) -> ReadFileResult`
- 结果路径始终是 POSIX 风格 Workspace 相对路径，枚举和搜索结果排序稳定。

**关键失败测试：**
- `test_list_files_is_sorted_and_respects_entry_limit`
- `test_list_files_hides_dot_entries_and_git_by_default`
- `test_search_code_returns_relative_paths_and_line_numbers`
- `test_search_code_skips_binary_hidden_and_oversized_files`
- `test_read_file_returns_requested_lines_and_truncation_flag`
- `test_file_handlers_reject_escape_before_opening`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/adapters/tools/test_files.py -q`；确认失败原因是 Handler 不存在。
- [x] 用 `WorkspacePathGuard`、UTF-8 解码、文件大小和结果上限实现三个只读 Handler。
- [x] 重跑目标测试及 `uv run ruff check .`、`uv run ty check --python .venv --project . src`。
- [x] 提交：`feat(tools): 实现有界 Workspace 文件读取与搜索`

### Task 5: 实现 Patch 与 Git Diff

**Files:**
- Create: `src/repairpilot/adapters/tools/git.py`
- Create: `tests/unit/adapters/tools/test_git.py`

**Interfaces:**
- Produces: `WorkspaceGitHandlers(handles: WorkspaceHandleStore)`
- Produces: `WorkspaceGitHandlers.apply_patch(arguments: DomainModel, run: AgentRun) -> ApplyPatchResult`
- Produces: `WorkspaceGitHandlers.git_diff(arguments: DomainModel, run: AgentRun) -> GitDiffResult`
- Git 子进程使用参数数组、清理后的环境、固定超时和 `cwd=repo_root`。

**关键失败测试：**
- `test_patch_headers_reject_escape_before_git_apply`
- `test_failed_patch_check_does_not_modify_workspace`
- `test_apply_patch_changes_file_inside_workspace`
- `test_git_diff_returns_only_selected_workspace_paths`
- `test_git_diff_includes_bounded_untracked_file`
- `test_git_tools_do_not_read_global_or_system_git_config`

**TDD 步骤：**
- [x] 先写测试并运行 `uv run pytest tests/unit/adapters/tools/test_git.py -q`；确认失败原因是 Git Handler 不存在。
- [x] 实现 Diff 路径头预检、`git apply --check` 后再应用、固定 Git Diff 命令和未跟踪文件有界输出。
- [x] 重跑目标测试；若 Git 路径解析改变公共 Schema，同步生成快照并审查差异。
- [x] 提交：`feat(tools): 实现安全 Patch 与 Git Diff`

### Task 6: 实现有界 Artifact 存储

**Files:**
- Create: `src/repairpilot/adapters/artifacts/__init__.py`
- Create: `src/repairpilot/adapters/artifacts/local.py`
- Create: `tests/unit/adapters/artifacts/__init__.py`
- Create: `tests/unit/adapters/artifacts/test_local.py`

**Interfaces:**
- Produces: `StoredArtifact(ref: ArtifactRef, truncated: bool)`
- Produces: `LocalArtifactWriter(*, handles: WorkspaceHandleStore, id_factory: Callable[[], UUID], clock: Callable[[], datetime], max_bytes: int = 4_194_304)`
- Produces: `LocalArtifactWriter.write(workspace_id: UUID, run_id: UUID, kind: ArtifactKind, media_type: str, content: bytes) -> StoredArtifact`
- 内容只写入 `WorkspaceHandle.artifacts_root`，不进入仓库快照。

**关键失败测试：**
- `test_artifact_stores_hashed_content_outside_workspace`
- `test_artifact_oversize_is_truncated_and_marked`
- `test_artifact_ids_and_storage_refs_do_not_expose_workspace_root`

**TDD 步骤：**
- [x] 先写 Artifact 测试并运行 `uv run pytest tests/unit/adapters/artifacts -q`；确认失败原因是 Writer 不存在。
- [x] 实现有界写入、SHA-256、稳定临时存储引用、截断标记和 Workspace 生命周期清理。
- [x] 重跑目标测试及 `uv run ty check --python .venv --project . src`、`uv run pyright`。
- [x] 提交：`feat(artifacts): 增加有界 Workspace 输出存储`

### Task 7: 建立命令白名单、禁网 Docker Sandbox 与 run_tests

**Files:**
- Create: `src/repairpilot/adapters/sandbox/__init__.py`
- Create: `src/repairpilot/adapters/sandbox/policy.py`
- Create: `src/repairpilot/adapters/sandbox/docker.py`
- Create: `src/repairpilot/adapters/tools/tests.py`
- Create: `docker/sandbox/Dockerfile`
- Create: `docker/sandbox/.dockerignore`
- Create: `tests/unit/adapters/sandbox/__init__.py`
- Create: `tests/unit/adapters/sandbox/test_policy.py`
- Create: `tests/unit/adapters/sandbox/test_docker.py`
- Create: `tests/unit/adapters/tools/test_tests.py`
- Modify: `src/repairpilot/domain/errors.py`

**Interfaces:**
- Produces: `TestCommandPolicy(prefixes: frozenset[tuple[str, ...]] = DEFAULT_TEST_PREFIXES)`
- Produces: `TestCommandPolicy.resolve(run: AgentRun, targets: tuple[str, ...]) -> tuple[str, ...]`
- Produces: `SandboxLimits(cpu: float, memory_bytes: int, pids: int, max_file_bytes: int, max_open_files: int)`
- Produces: `DockerSandboxProvider(*, handles: WorkspaceHandleStore, artifacts: LocalArtifactWriter, image: str, limits: SandboxLimits, process_runner: ProcessRunner | None = None)`
- Produces: `DockerSandboxProvider.execute(workspace, run_id, command, *, timeout_seconds, max_output_bytes) -> CommandResult`，完整输出写入 Artifact。
- Produces: `WorkspaceTestHandlers(*, sandbox: SandboxProvider, policy: TestCommandPolicy)`
- Produces: `WorkspaceTestHandlers.run_tests(arguments: DomainModel, run: AgentRun) -> RunTestsResult`
- Dockerfile 固定 Python 3.14 基础镜像并预装 pytest 与 git。

**关键失败测试：**
- `test_command_must_match_run_spec_and_allowed_prefix`
- `test_targets_reject_flags_absolute_paths_parent_segments_and_backslashes`
- `test_docker_arguments_disable_network_and_harden_container`
- `test_docker_arguments_mount_only_workspace_and_limited_tmpfs`
- `test_missing_docker_maps_to_sandbox_unavailable`
- `test_timeout_maps_to_tool_timeout_and_removes_container`
- `test_run_tests_uses_policy_command_and_returns_exit_code`
- `test_run_tests_parses_passed_and_failed_counts_from_bounded_summary`
- `test_run_tests_returns_stdout_and_stderr_artifact_ids`
- `test_run_tests_does_not_write_complete_output_into_structured_data`

**TDD 步骤：**
- [x] 先写命令策略、Docker 参数、Fake Runner 和 Handler 测试，运行 `uv run pytest tests/unit/adapters/sandbox tests/unit/adapters/tools/test_tests.py -q`。
- [x] 确认失败原因是策略、Provider 或 Handler 不存在；超时与 Docker 缺失必须分别映射 `TOOL_TIMEOUT`、`SANDBOX_UNAVAILABLE`。
- [x] 实现白名单命令、容器硬参数、有界输出、Artifact 回填、超时终止、容器清理和 Pytest 摘要解析。
- [x] 构建镜像并运行 `docker image inspect repairpilot-sandbox:py314-v1 --format "{{.Id}}"` 记录实际镜像 ID。
- [x] 提交：`feat(sandbox): 实现禁网测试执行与日志产物`

### Task 8: 组装真实 Handler 并验证 Registry 闭环

**Files:**
- Create: `src/repairpilot/adapters/tools/wiring.py`
- Create: `tests/component/tools/test_real_tools.py`
- Create: `tests/integration/__init__.py`
- Create: `tests/integration/workspace/__init__.py`
- Create: `tests/integration/workspace/test_workspace_sandbox.py`
- Modify: `.github/workflows/ci.yml`
- Modify: `README.md`

**Interfaces:**
- Produces: `build_real_tool_handlers(*, handles, read_tools, git_tools, test_tools) -> dict[str, ToolHandler]`
- 映射必须包含六个已知名称，不注册动态名称。
- 测试通过 `ToolRegistry(auto_enabled_tools=frozenset({"apply_patch", "run_tests"}))` 明确放行副作用。

**关键失败测试：**
- `test_real_read_handler_is_allowed_through_registry`
- `test_real_patch_and_tests_remain_ask_by_default`
- `test_trusted_auto_runs_patch_then_tests_then_diff`
- `test_original_fixture_repository_is_unchanged`
- `test_workspace_destroy_cleans_repository_and_artifacts`
- `test_docker_test_failure_is_observable_without_completing_run`

**TDD 步骤：**
- [x] 先写 Component 与 Docker Integration 测试；运行目标测试并确认失败原因是真实 Handler 尚未接入，而不是 Fixture 或 Docker 环境错误。
- [x] 实现可信 Handler 映射；不得新增动态加载、任意注册或绕过 Policy 的快捷路径。
- [x] 运行 `uv run pytest tests/component/tools tests/integration/workspace -q`；Docker 测试必须实际执行，不以 Fake 替代集成验收。
- [x] CI 增加 Docker 镜像构建和 Integration 测试步骤；本地记录 Docker、镜像 ID 和测试结果。
- [x] 提交：`test(v1-05): 验证真实工具与 Docker 沙箱闭环`

### Task 9: 更新阶段文档、运行完整门禁并打标签

**Files:**
- Create: `docs/stages/v1-05-workspace-sandbox.md`
- Modify: `README.md`
- Modify: `docs/README.md`
- Modify: `docs/engineering/progress.md`
- Modify: `docs/engineering/roadmap.md`
- Modify: `docs/engineering/tools-and-sandbox.md`
- Modify: `docs/engineering/testing-and-evaluation.md`

**关键验收内容：**
- 记录 9 个任务的提交、实际修改文件、测试数量和 Docker 镜像 ID。
- 记录与计划的局部实现差异、已知风险和未实现能力。
- 删除“不具备真实工具”等已完成状态描述，但不得宣称 V1 或生产可用。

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
- [ ] 先用 `rg` 检查 README、progress、roadmap 和工程文档中的过期能力描述。
- [ ] 更新文档并写阶段报告；所有通过声明必须附实际命令结果。
- [ ] 运行完整门禁；任何失败先修复并重新执行，不以局部通过代替完整门禁。
- [ ] 提交：`docs(v1-05): 完成 Workspace 与 Sandbox 阶段收口`
- [ ] 仅在全部门禁通过后创建轻量标签 `v1.05-workspace-sandbox` 并停止，不进入 V1-06。

## Task Dependency Order

`1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9`

Task 5 和 Artifact Writer 在 Docker Sandbox 前完成；Task 8 不得用 Fake Sandbox 替代真实 Docker Integration
验收。任何设计级变化必须停止实现、更新设计并请用户决定。

## Plan Self-Review

- Spec coverage：来源映射、临时快照、路径安全、六工具、命令白名单、Docker 隔离、Artifact、
  错误码和阶段收口均有对应任务。
- Scope：未加入审批恢复、持久化、Run API、真实模型或评测。
- Type consistency：统一使用 `WorkspaceHandleStore`、`WorkspacePathGuard`、
  `TestCommandPolicy`、`LocalArtifactWriter` 和 `RunTestsResult`。
- Deferred work：仅在阶段报告记录依赖安装、非 Pytest Runner 和跨进程恢复为后续能力。
