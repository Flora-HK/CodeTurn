# CodeTurn Session Runtime V1.5 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 RepairPilot V1.5 一次性 Run 控制台替换为以 Session、Turn、Step、ModelDecision、Tool 和 Observation 为核心的 CodeTurn 可交互 Coding Agent Runtime，并交付可投屏演示的本地 Web 工作台。

**Architecture:** 采用模块化单体和轻量六边形边界。Domain 定义 Session/Turn 状态与不变量；Runtime 只通过 Port 驱动模型、工具、Context 和 Checkpoint；Application 负责短事务、排队、恢复和控制请求；Adapters 实现 PostgreSQL、Git Workspace、Docker Sandbox、Artifact 和 Provider。Event 是唯一执行事实源，Message、Turn、Tool Trace 和 Web 视图均由 Event 生成或投影。

**Tech Stack:** Python 3.14、Pydantic 2、FastAPI、SQLModel/SQLAlchemy Async、PostgreSQL 18、Alembic、Docker、React 19、TanStack Query/Router、Vitest、Playwright、Ruff、ty、Pyright、import-linter、pytest。

**Spec:** `docs/superpowers/specs/2026-11-29-interactive-coding-agent-runtime-design.md`

## Global Constraints

- 当前工作树有 43 项既有改动，包括大量文档修改、删除和未跟踪目标设计。不得 reset、checkout --、clean、覆盖已有文档或把无关改动混入提交。
- 目标包名为 `codeturn`；产品、CLI、配置前缀、API 和 Web 不再以 RepairPilot Run 为公开中心。
- 领域路径固定为 `Session → Turn → Step → ModelDecision / Tool / Observation`，不创建 Session 包装旧 Run 的第二层产品模型。
- 一个 Session 同时只有一个活动 Turn；后续消息进入 `QUEUED`。终态 Turn 不可恢复，重试创建新 Turn。
- Project Session 必须绑定一个仓库和持久 Workspace；CHAT Session 不得创建 Workspace。
- Workspace 跟随 Session，Sandbox 跟随 Tool Call；来源仓库始终只读，隔离仓库移除 origin。
- Domain 不得导入 FastAPI、SQLModel、SQLAlchemy、Docker、httpx 或模型 SDK。
- Runtime 不得直接访问数据库、宿主机文件系统或具体 Provider。
- 模型、Docker 和远程 MCP 调用期间不得持有数据库写事务。
- 未注册工具、非法参数、越权 Capability 和路径逃逸默认拒绝。
- Event 只追加；Session 级 sequence 单调递增；Message、Turn、Tool Trace 是可重建投影。
- Message 只包含 `USER` 和 `ASSISTANT`；Tool、Observation、错误和压缩节点不作为聊天消息。
- 原始 Message、Event、Observation 和 Artifact 不因压缩删除。
- 首版不实现 MCP Server、Skill 市场、向量数据库、多 Agent、任意 Shell 或自动提交用户仓库。
- 不引入 LangChain 或 LangGraph 作为 Runtime。
- 不复制参考仓库的大型框架。直接复用第三方代码前固定 commit、核对许可证并更新 `THIRD_PARTY_NOTICES.md`；概念借鉴在架构文档注明来源。
- 高风险状态机、Event、Checkpoint、Context Compaction、权限、Workspace 副作用和恢复逻辑先写失败测试；普通 API、Adapter、React 和样式允许实现与测试同一变更完成。

## Current State And Protected Worktree

- 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`。
- HEAD：`6a08190 [root] ui: 将运行控制台改为中文优先`。
- 当前源码仍以 `AgentRun`、`RunService`、`AgentLoop` 和 Run 级 Event sequence 为中心。
- 当前 `LocalWorkspaceProvider` 已能从 Commit 克隆隔离快照并移除 origin，但 Workspace 在 Run 终态被销毁。
- 当前 Event、Checkpoint、租约、幂等、Artifact、Tool Registry、Docker Sandbox、OpenAI-compatible Provider 和只读工具已有可用实现。
- 当前只读 Web 控制台按 Run 列表、Run 时间线和 Artifact 组织，不具备消息输入、审批、取消或压缩节点交互。
- 旧 Run 测试作为迁移证据和行为参考；新代码不保持旧 Run API、DTO 或数据库兼容。

## File Structure

### Domain

- `src/codeturn/domain/base.py`：版本值、UTC 时间、受限 JSON 和领域基类。
- `src/codeturn/domain/enums.py`：Session/Turn/Step/Event/Capability/Tool/Artifact/Workspace 状态。
- `src/codeturn/domain/session.py`：Session 聚合、模式约束、仓库/Workspace 绑定和归档状态机。
- `src/codeturn/domain/turn.py`：Turn 状态机、预算投影、审批、取消、结果和版本。
- `src/codeturn/domain/message.py`：用户与助手持久消息。
- `src/codeturn/domain/decision.py`：`RESPOND`、`CALL_TOOL` 严格决策协议。
- `src/codeturn/domain/context.py`：Session 摘要 Schema、Turn evidence 和恢复信息。
- `src/codeturn/domain/event.py`：Session/Turn/Step 关联的追加式 Event 契约。
- `src/codeturn/domain/checkpoint.py`：Turn 检查点、事件范围、Workspace Commit 和恢复校验。
- `src/codeturn/domain/tooling.py`：Capability、Tool 定义、Observation、副作用和幂等语义。
- `src/codeturn/domain/workspace.py`：Session Workspace 生命周期与 repository/base/result commit。
- `src/codeturn/domain/artifacts.py`：Session/Turn/Tool 关联的 Artifact 元数据。
- `src/codeturn/domain/errors.py`、`budgets.py`：稳定错误码和有界预算。

### Ports

- `src/codeturn/ports/session_store.py`
- `src/codeturn/ports/turn_store.py`
- `src/codeturn/ports/message_store.py`
- `src/codeturn/ports/event_store.py`
- `src/codeturn/ports/checkpoint_store.py`
- `src/codeturn/ports/lease_store.py`
- `src/codeturn/ports/idempotency_store.py`
- `src/codeturn/ports/artifact_store.py`
- `src/codeturn/ports/model_provider.py`
- `src/codeturn/ports/context_summarizer.py`
- `src/codeturn/ports/workspace_runtime.py`
- `src/codeturn/ports/sandbox.py`
- `src/codeturn/ports/tool_provider.py`
- `src/codeturn/ports/repository_search.py`
- `src/codeturn/ports/skill_source.py`

### Runtime

- `src/codeturn/runtime/turn_runner.py`：有界 Step Loop、决策、Policy、Tool、Observation 和停止语义。
- `src/codeturn/runtime/context_pipeline.py`：Session memory、近期消息、Turn evidence 和 Repository context 的优先级与重建。
- `src/codeturn/runtime/evidence_compactor.py`：当前 Turn 工具日志和测试输出压缩。
- `src/codeturn/runtime/session_compactor.py`：确定性事实提取与语义摘要合并。
- `src/codeturn/runtime/tool_runtime.py`：Tool Registry、Schema、Capability、审批和幂等编排。
- `src/codeturn/runtime/stop_policy.py`、`token_estimator.py`、`cancellation.py`：预算和协作停止。

### Application

- `src/codeturn/application/session_service.py`：创建、列表、详情、发消息、归档、取消、审批和查询。
- `src/codeturn/application/event_projection.py`：Event 到 Session、Message、Turn、Tool Trace 的同事务投影。
- `src/codeturn/application/turn_scheduler.py`：每 Session 单活动 Turn、FIFO 队列和进程内 Task 托管。
- `src/codeturn/application/recovery_service.py`：启动恢复、租约、Checkpoint 重放和不确定 Tool Call 处理。
- `src/codeturn/application/idempotency.py`、`errors.py`：控制请求幂等和应用错误。

### Adapters, API, Web

- `src/codeturn/adapters/database/`：SQLModel 表、存储、事务投影、迁移和引擎。
- `src/codeturn/adapters/workspace/`：Session Workspace 创建、附着、Commit 快照、路径守卫。
- `src/codeturn/adapters/sandbox/`：复用 Docker 隔离，改为 Tool Call 和 Session 范围。
- `src/codeturn/adapters/model/`：OpenAI-compatible 决策与摘要 Adapter、确定性 Mock。
- `src/codeturn/adapters/tools/`：文件、搜索、Patch、测试和 Diff Handler。
- `src/codeturn/adapters/artifacts/`：本地内容存储与脱敏摘要。
- `src/codeturn/composition.py`：唯一装配入口。
- `src/codeturn/api/`：Session REST、SSE、错误和公开投影。
- `src/codeturn/cli/`：启动、doctor、Session 调试和评测入口。
- `web/src/features/sessions/`：Session 工作台、消息流、Trace、Diff、Tests、Approval、Compaction、Budget。

### Tests

- `tests/unit/domain/test_session_turn.py`
- `tests/unit/domain/test_session_events.py`
- `tests/unit/runtime/test_turn_runner.py`
- `tests/unit/runtime/test_context_pipeline.py`
- `tests/component/application/test_chat_turn.py`
- `tests/component/application/test_project_turns.py`
- `tests/component/application/test_approval_turn.py`
- `tests/component/application/test_turn_queue.py`
- `tests/component/runtime/test_context_compaction.py`
- `tests/contract/test_decision_schema.py`
- `tests/contract/test_event_schema.py`
- `tests/contract/test_session_api.py`
- `tests/contract/test_sse_projection.py`
- `tests/integration/database/test_session_persistence.py`
- `tests/integration/database/test_session_recovery.py`
- `tests/integration/workspace/test_session_workspace.py`
- `tests/integration/workspace/test_session_sandbox.py`
- `tests/integration/api/test_session_flow.py`
- `tests/integration/api/test_session_sse.py`
- `web/tests/session-chat.test.tsx`
- `web/tests/session-evidence.test.tsx`
- `web/tests/e2e/session-workbench.spec.ts`

## Target Contracts

### Domain Interfaces

- `AgentSession.create_chat(...)` 产生 `CHAT` Session，`repository_ref` 和 `workspace_ref` 为空。
- `AgentSession.create_project(...)` 必须同时提供规范化的 `repository_ref`、`base_commit` 和 `workspace_ref`。
- `AgentSession.archive()` 仅允许 `ACTIVE → ARCHIVED`；归档保留 Workspace、Message、Event 和 Artifact。
- `Turn` 仅允许 `QUEUED → RUNNING → WAITING_APPROVAL → RUNNING` 以及规范中的终态分支。
- `Turn` 终态为 `COMPLETED / FAILED / CANCELLED`；终态不可恢复或再次启动。
- `ModelDecision` 只有 `RESPOND(content)` 与 `CALL_TOOL(tool_name, arguments, reason)`；审批由 Runtime Policy 产生。
- `Step` 不作为数据库可变实体；稳定 `step_id` 通过 Event、Decision、Tool 和 Observation 关联。
- `Event` 包含 `session_id`、可选 `turn_id`、可选 `step_id`、Session 级 `sequence` 和 `schema_version`。
- `Checkpoint` 包含 Turn、Event sequence、next step、已完成 Tool Call、Workspace commit、context artifact 和 pending approval。

### Application Interfaces

- `SessionService.create_session(command, idempotency_key)` 返回 Session 投影和可选创建中的首个 Turn。
- `SessionService.send_message(session_id, command, idempotency_key)` 在同一短事务中写用户 Message、创建 `QUEUED` Turn、推进 Session sequence。
- `SessionService.decide_approval(session_id, turn_id, approval_id, command, idempotency_key)` 持久化决定并调度恢复。
- `SessionService.cancel_turn(session_id, turn_id, command, idempotency_key)` 先写控制事实，再设置协作取消信号。
- `SessionService.archive_session(session_id, command, idempotency_key)` 改变 Session 状态，不销毁 Workspace。
- `SessionService.get_session/list_sessions/list_events/list_artifacts/read_artifact` 只返回公开投影。
- `TurnScheduler.ensure_session(session_id)` 在无活动 Turn 时按创建顺序启动一个 `QUEUED` Turn。
- `RecoveryService.recover_startup()` 扫描可获得租约的 `RUNNING / WAITING_APPROVAL / QUEUED` Turn，重建可安全恢复者。

### Public API Mapping

- `POST /api/v1/sessions` 接收 `mode`、`title`，Project Session 另接收相对 `repository_path`、可选 `base_commit`、`allowed_paths`、`test_command`、`budget` 和 `provider_profile`；CHAT Session 拒绝仓库与 Workspace 字段。
- `GET /api/v1/sessions` 支持 `status`、`mode`、`limit` 和 cursor，返回 Session 摘要、Workspace 状态和活动 Turn 状态。
- `GET /api/v1/sessions/{session_id}` 返回 Session/Turn 当前投影；聊天历史通过持久 Event 分页读取，不在 Session 详情中复制无限消息历史。
- `POST /api/v1/sessions/{session_id}/messages` 接收 `content` 和 `expected_session_version`，返回 `202`、用户 Message 和 `QUEUED` Turn；内容不得进入日志或 URL。
- `POST /api/v1/sessions/{session_id}/archive` 接收 `expected_session_version`，不提供隐式删除或 Workspace 清理。
- `POST /api/v1/sessions/{session_id}/unarchive` 接收 `expected_session_version` 和幂等键，将 `ARCHIVED` Session 恢复为 `ACTIVE`，继续使用原 Workspace 和 Event 历史。
- `POST /api/v1/sessions/{session_id}/turns/{turn_id}/cancel` 接收 `expected_turn_version` 和 `reason`，返回最新 Turn 投影。
- `POST /api/v1/sessions/{session_id}/approvals/{approval_id}` 接收 `approval_id` 对应 Turn 的预期版本、`APPROVE|DENY` 和原因。
- `GET /api/v1/sessions/{session_id}/events` 以 `after_sequence` 和 `limit` 分页返回同一公开 Event 投影。
- `GET /api/v1/sessions/{session_id}/events/stream` 使用同一投影和 Session sequence 续传；某个 Turn 终态时连接保持，Session 归档或客户端断开时关闭。
- Artifact 列表与下载始终使用 `/api/v1/sessions/{session_id}/artifacts` 范围，不在公开字段暴露宿主绝对路径或内部 storage ref。
- 所有写请求使用 `Idempotency-Key`；版本冲突、审批不匹配和归档状态冲突返回稳定错误码。

### Persistence Atomicity

- `EventAppender.append(event, expected_sequence, projection_change)` 在单一 PostgreSQL 事务中追加 Event、更新 Session sequence 和对应 Message/Turn/Tool Trace 投影。
- Session 行锁保证“一个活动 Turn”和队列顺序；Turn 乐观版本保证控制请求不覆盖新状态。
- 租约字段位于 Turn；无租约或租约过期时，其他执行者才可恢复。
- Artifact 内容文件与元数据是短事务加补偿清理边界；孤儿文件由启动清理任务识别，不影响事实源。
- 旧 `agent_*` 表改名到 `legacy_repairpilot_*`，新 Runtime 不读取；新表使用 Session/Turn schema。升级和降级均由同一迁移完整还原。

## Slice 1: Session-First Chat Vertical Loop

**User-visible outcome:** 用户能创建 CHAT Session、连续发送两轮消息、收到 Mock Agent 回复、刷新后仍看到完整对话；Session 列表和 SSE 使用新 Session API。

**Risk and Test-First scope:** Session/Turn 状态机、Session 级 Event sequence、Message 投影和 Event 事实源属于高风险，先写失败测试。React、API DTO 和普通 Adapter 在同一切片补测试。

**Files:**

- Create: `src/codeturn/domain/{base,enums,errors,budgets,session,turn,message,decision,event}.py`
- Create: `src/codeturn/ports/{session_store,turn_store,message_store,event_store,lease_store,idempotency_store,model_provider}.py`
- Create: `src/codeturn/application/{session_service,event_projection,turn_scheduler,idempotency,errors}.py`
- Create: `src/codeturn/runtime/{turn_runner,context_pipeline,stop_policy,token_estimator,cancellation}.py`
- Create: `src/codeturn/adapters/database/{tables,session_store,turn_store,message_store,event_store,lease_store,idempotency_store,engine}.py`
- Create: `src/codeturn/adapters/model/{mock,openai_compatible}.py`
- Create: `src/codeturn/api/{app,schemas,projections,streaming,errors,auth,middleware}.py`
- Create: `src/codeturn/api/routes/{sessions,health}.py`
- Create: `src/codeturn/composition.py`
- Create: `migrations/versions/20261129_01_session_core.py`
- Create: `tests/unit/domain/test_session_turn.py`
- Create: `tests/unit/domain/test_session_events.py`
- Create: `tests/component/application/test_chat_turn.py`
- Create: `tests/contract/test_decision_schema.py`
- Create: `tests/contract/test_event_schema.py`
- Create: `tests/contract/test_session_api.py`
- Create: `tests/integration/database/test_session_persistence.py`
- Create: `tests/integration/api/test_session_flow.py`
- Create: `web/src/features/sessions/SessionPage.tsx`
- Create: `web/src/features/sessions/SessionList.tsx`
- Create: `web/src/features/sessions/ChatStream.tsx`
- Create: `web/src/features/sessions/useSessionEventStream.ts`
- Create: `web/tests/session-chat.test.tsx`
- Modify: `pyproject.toml`
- Modify: `src/codeturn/config/settings.py`
- Modify: `src/codeturn/cli/main.py`
- Modify: `web/src/router.tsx`
- Modify: `web/src/app/AppShell.tsx`
- Modify: `web/src/api/client.ts`
- Modify: `web/src/api/types.ts`
- Delete: `src/repairpilot/domain/run.py` and Run 中心领域模块
- Delete: Run 中心 Application/API/Web 测试与路由，测试历史由 Git 保留

**Interfaces:**

- Consumes: 目标设计第 5、6、11、12、13、14、15 节；现有 Provider HTTP 映射和 Event sequence 冲突机制。
- Produces: Session/Turn/Message/Event 领域契约；`SessionService` 基础用例；Session REST/SSE；可替换 `ModelProvider.decide()`。

- [x] **Step 1: 固化失败测试**
  添加并运行 `test_turn_legal_and_terminal_transitions`、`test_chat_session_rejects_workspace`、`test_project_session_requires_repository_and_workspace`、`test_event_sequence_is_session_scoped`、`test_user_and_assistant_messages_project_from_events`、`test_chat_turn_calls_mock_provider_and_persists_messages`。
  运行：`.\.venv\Scripts\python.exe -m pytest tests/unit/domain/test_session_turn.py tests/unit/domain/test_session_events.py tests/component/application/test_chat_turn.py -q`
  Expected: FAIL，因为 `codeturn` 领域和 Session Service 尚不存在。

- [x] **Step 2: 实现新领域与持久事实**
  实现 Session/Turn 状态机、`RESPOND`/`CALL_TOOL` 决策、Session Event、Message、Turn 投影和 `EventAppender` 原子写入。删除旧 Run 公开语义，不建立 Run 兼容层。

- [x] **Step 3: 实现最小 TurnRunner 与 Mock 对话**
  按 Context → Provider → Decision → RESPOND 执行 CHAT Turn；追加 `MODEL_REQUESTED`、`MODEL_RESPONDED`、`DECISION_RECORDED`、`ASSISTANT_MESSAGE_RECORDED` 和 `TURN_COMPLETED`。模型调用期间不持有数据库事务。

- [x] **Step 4: 接通 Session API、SSE 与最小 Web**
  实现创建/列表/详情/发消息/Event SSE；Web 提供新建 CHAT、Session 列表、对话流和断线后按 sequence 重连。

- [x] **Step 5: 执行 PostgreSQL 与前端验收**
  在真实 PostgreSQL 中验证两个连续 Turn、刷新后 Message/Turn/Event 一致；Vitest 验证发送消息和流式回复；Playwright 验证刷新后历史仍在。

- [x] **Step 6: 运行切片门禁并提交**
  Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/domain tests/unit/runtime tests/component/application tests/contract tests/integration/database/test_session_persistence.py tests/integration/api/test_session_flow.py -q`
  Run: `.\.venv\Scripts\ruff.exe check src tests && .\.venv\Scripts\ty.exe check src\codeturn && .\.venv\Scripts\lint-imports.exe`
  Run: `pnpm --dir web test && pnpm --dir web lint && pnpm --dir web build`
  Commit: `[root] feat: 建立Session核心对话闭环`

## Slice 2: Project Session And Repository Analysis

**User-visible outcome:** 用户创建绑定本地 Git 仓库的 Project Session，Agent 使用 `list_files`、`search_code`、`read_file` 回答仓库结构问题；用户继续追问时复用同一 Workspace 和会话上下文。

**Risk and Test-First scope:** Workspace 创建、跨 Turn 复用、路径逃逸和来源仓库保护先写失败测试。只读 Tool 与 UI 可在同一切片补测试。

**Files:**

- Modify: `src/codeturn/domain/{session,workspace,event,tooling}.py`
- Create: `src/codeturn/domain/repository.py`
- Create: `src/codeturn/ports/{workspace_runtime,sandbox,artifact_store,tool_provider}.py`
- Create: `src/codeturn/adapters/workspace/{local_workspace,handles,paths,snapshot}.py`
- Create: `src/codeturn/adapters/tools/{files,git,wiring}.py`
- Create: `src/codeturn/adapters/artifacts/local.py`
- Create: `src/codeturn/runtime/tool_runtime.py`
- Create: `src/codeturn/api/routes/artifacts.py`
- Create: `tests/component/application/test_project_turns.py`
- Create: `tests/component/runtime/test_repository_tools.py`
- Create: `tests/integration/workspace/test_session_workspace.py`
- Create: `tests/integration/api/test_project_session.py`
- Create: `web/src/features/sessions/ToolTrace.tsx`
- Create: `web/src/features/sessions/SessionChanges.tsx`
- Create: `web/tests/session-evidence.test.tsx`
- Modify: `src/codeturn/application/{session_service,event_projection}.py`
- Modify: `src/codeturn/composition.py`
- Modify: `web/src/features/sessions/SessionPage.tsx`
- Modify: `web/src/api/client.ts`

**Interfaces:**

- Consumes: Slice 1 的 Session/Turn/Event/SSE；当前 `LocalWorkspaceProvider`、`WorkspacePathGuard` 和只读文件 Handler 的机制。
- Produces: `WorkspaceRuntime.create/attach/destroy`；Project Session 创建；只读 Tool Provider；ToolStarted/ToolFinished/Observation Event 与 Tool Trace 投影。

- [x] **Step 1: 写 Workspace 和权限失败测试**
  添加 `test_project_session_creates_snapshot_and_removes_origin`、`test_second_turn_reuses_same_workspace`、`test_project_session_cannot_switch_repository`、`test_absolute_unc_ads_and_symlink_paths_are_rejected`、`test_source_repository_remains_unchanged`。
  Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/adapters/workspace tests/integration/workspace/test_session_workspace.py -q`
  Expected: FAIL，因为 Workspace 仍是 Run 生命周期且 Tool Runtime 仍接收 `AgentRun`。

- [x] **Step 2: 迁移 Workspace 到 Session**
  创建 Snapshot 后持久化 Session Workspace Ref；第二个 Turn 只 attach，不重建；Session 归档不销毁；来源仓库通过 Commit 和工作树哈希验证完全不变。

- [x] **Step 3: 迁移只读工具到 Turn/Step 范围**
  将 Tool Handler 输入改为 Session execution scope、Tool Call ID 和 Turn constraints；保留严格 Schema 与路径守卫。`read_file`、`search_code`、`list_files` 只读允许，`git_diff` 作为 REVIEW 证据。

- [x] **Step 4: 完成多 Step 分析对话**
  Mock 场景依次调用 `list_files`、`search_code`、`read_file`、`git_diff`，最后 `RESPOND`。下一 Turn 使用同一 Workspace，并能引用上一轮 Observation 摘要。

- [x] **Step 5: 接通 Tool Trace 和 Diff UI**
  中间流显示工具卡片；右侧 Changes/Trace 显示参数摘要、状态、耗时和 Artifact；刷新后由 Event 重建。

- [x] **Step 6: 运行真实 Workspace、API 和前端边界**
  用临时 Git 仓库验证 origin 移除、跨 Turn commit 一致、原仓库不变；运行 Python/Contract/Component、PostgreSQL Session API、Vitest 和 Playwright 分析场景。

- [x] **Step 7: 运行切片门禁并提交**
  Run: `.\.venv\Scripts\ruff.exe check src tests && .\.venv\Scripts\ty.exe check src\codeturn && .\.venv\Scripts\pyright.exe --pythonpath .\.venv\Scripts\python.exe src\codeturn && .\.venv\Scripts\lint-imports.exe`
  Commit: `[root] feat: 支持仓库会话与工具分析`

## Slice 3: Editing, Tests, Approval And Cancellation

**User-visible outcome:** 用户在 Project Session 中定位测试失败，模型请求 Patch；Web 显示审批卡。批准后在同一 Workspace 应用 Patch、运行 Docker 测试并展示 Diff/测试证据；拒绝或停止后 Turn 安全结束。

**Risk and Test-First scope:** Turn 审批状态、Capability/Policy、副作用幂等、路径校验、Workspace commit 和取消先写失败测试。

**Files:**

- Modify: `src/codeturn/domain/{turn,tooling,workspace,checkpoint,event}.py`
- Modify: `src/codeturn/runtime/{turn_runner,tool_runtime}.py`
- Create: `src/codeturn/adapters/tools/tests.py`
- Create: `src/codeturn/adapters/sandbox/{docker,policy}.py`
- Create: `src/codeturn/application/approval.py`
- Create: `tests/unit/runtime/test_tool_policy.py`
- Create: `tests/component/application/test_approval_turn.py`
- Create: `tests/component/application/test_turn_cancellation.py`
- Create: `tests/integration/workspace/test_session_sandbox.py`
- Create: `tests/integration/api/test_approval_flow.py`
- Create: `web/src/features/sessions/ApprovalCard.tsx`
- Create: `web/src/features/sessions/ChangesPanel.tsx`
- Create: `web/src/features/sessions/TestsPanel.tsx`
- Modify: `src/codeturn/api/routes/sessions.py`
- Modify: `src/codeturn/application/{session_service,event_projection,turn_scheduler}.py`
- Modify: `web/src/features/sessions/{SessionPage,ChatStream}.tsx`

**Interfaces:**

- Consumes: Slice 2 的 Session Workspace、Tool Runtime、Session Event 和 Tool Trace。
- Produces: Project Session 默认 `EDIT` Capability；Policy `ALLOW/ASK/DENY`；持久审批与取消；Turn result commit；Patch/Diff/Test Artifact。

- [x] **Step 1: 写审批、权限与副作用测试**
  添加 `test_unknown_tool_and_invalid_arguments_are_denied`、`test_patch_requires_approval`、`test_denied_tool_never_executes`、`test_approved_tool_executes_once_with_original_arguments`、`test_path_escape_patch_is_denied`、`test_cancel_waiting_turn_is_terminal`、`test_turn_commits_only_workspace_changes`。
  Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/runtime/test_tool_policy.py tests/component/application/test_approval_turn.py tests/component/application/test_turn_cancellation.py -q`
  Expected: FAIL，因为 Turn 尚无审批/取消和 Workspace commit 语义。

- [x] **Step 2: 实现 Capability 与 Tool Runtime**
  CHAT 无工具；Project Session 默认 EDIT，但 Tool 自身仍按只读、ASK、DENY 决策。模型不能请求审批或提升 Capability，未知工具和非法参数形成拒绝 Observation。

- [x] **Step 3: 实现审批暂停与恢复**
  `RUNNING → WAITING_APPROVAL` 前持久化 Policy、Approval Request 和 Checkpoint；批准/拒绝追加 Event 后 `WAITING_APPROVAL → RUNNING`。批准复用原 Tool Call ID，拒绝生成 DENIED Observation。

- [x] **Step 4: 实现 Patch、Diff、Docker 测试和结果 Commit**
  Patch Artifact 与 Git Diff 进入公开 Artifact；测试在 Tool Call 级 Docker Sandbox 中执行；Turn 完成时只提交隔离 Workspace，并记录 `base_commit/result_commit`。

- [x] **Step 5: 实现取消与 Web 控制**
  活动 Turn 在安全点协作取消；QUEUED Turn 直接取消；WAITING_APPROVAL 取消后不可审批。Web 提供批准、拒绝、停止和证据面板。

- [x] **Step 6: 运行真实 Docker 和里程碑核心验收**
  Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/workspace/test_session_sandbox.py tests/integration/api/test_approval_flow.py -q -m integration`
  验证审批后测试通过、`TOOL_STARTED` 对应唯一执行、Diff 可下载、来源仓库哈希不变。

- [x] **Step 7: 运行切片门禁并提交**
  Run: `.\.venv\Scripts\ruff.exe check src tests && .\.venv\Scripts\ty.exe check src\codeturn && .\.venv\Scripts\lint-imports.exe`
  Run: `pnpm --dir web test && pnpm --dir web lint && pnpm --dir web build`
  Commit: `[root] feat: 完成可审批的编码Turn`

## Slice 4: Queue, Session SSE, Cancellation And Recovery

**User-visible outcome:** 同一 Session 可连续排队多个请求；刷新或重启 API 后 Session、消息、未完成 Turn 和 Workspace 恢复；浏览器从最后 sequence 重连，不重复 Tool 副作用；审批和取消在重启后仍有效。

**Risk and Test-First scope:** Event sequence、Checkpoint、租约、乐观版本、恢复、不确定 Tool Call 和 Workspace 附着全部先写失败测试。

**Files:**

- Modify: `src/codeturn/domain/{session,turn,event,checkpoint,workspace}.py`
- Create: `src/codeturn/application/recovery_service.py`
- Create: `src/codeturn/application/execution.py`
- Modify: `src/codeturn/application/{event_projection,turn_scheduler,session_service}.py`
- Modify: `src/codeturn/adapters/database/{session_store,turn_store,event_store,lease_store}.py`
- Modify: `src/codeturn/api/{streaming,routes/sessions}.py`
- Create: `tests/component/application/test_turn_queue.py`
- Create: `tests/integration/database/test_session_recovery.py`
- Create: `tests/integration/api/test_session_sse.py`
- Create: `tests/integration/api/test_restart_recovery.py`
- Create: `web/tests/sse-reconnect.test.ts`
- Modify: `web/src/features/sessions/useSessionEventStream.ts`
- Modify: `web/src/features/sessions/SessionPage.tsx`

**Interfaces:**

- Consumes: Slice 3 的持久审批、Tool Call 和 Workspace commit。
- Produces: FIFO Turn 队列；Session 级长连接 SSE；Turn 租约；启动恢复；不确定副作用失败语义；控制请求幂等。

- [x] **Step 1: 写并发和恢复失败测试**
  添加 `test_one_session_has_one_running_turn`、`test_queued_turns_start_in_order`、`test_stale_version_cannot_override_turn`、`test_sse_after_sequence_resumes_without_duplicates`、`test_restart_attaches_same_workspace`、`test_tool_started_without_observation_is_not_retried`、`test_approval_after_restart_executes_once`、`test_cancel_after_restart_is_idempotent`。
  Run: `.\.venv\Scripts\python.exe -m pytest tests/component/application/test_turn_queue.py tests/integration/database/test_session_recovery.py tests/integration/api/test_session_sse.py -q -m integration`
  Expected: FAIL，因为当前 lease、checkpoint 和 SSE 仍按 Run 生命周期工作。

- [x] **Step 2: 实现队列与租约**
  使用 Session 行锁维护 active Turn；从最小 `QUEUED` Turn 按顺序调度；Turn 获取租约后才允许执行和续租；终态后释放租约并调度下一条。

- [x] **Step 3: 实现 Session 级 SSE**
  SSE 只在 Session 归档或客户端断开时关闭，不因某个 Turn 进入终态而关闭；按 Session sequence 续传，Event 投影与 REST 完全一致，不泄漏 Prompt、密钥或宿主路径。

- [x] **Step 4: 实现稳定恢复**
  启动时重建 Workspace attach、加载最新 Checkpoint、重放后置 Event；已有终态 Observation 的 Tool 跳过；只有 `TOOL_STARTED` 时标记 `TOOL_RESULT_UNCERTAIN` 并使 Turn 失败，不自动重试。

- [x] **Step 5: 验证浏览器重连和重启**
  在两个连续 Turn 之间保持 SSE；在等待审批时关闭 API 并重启；浏览器从最后 Event 重连；批准后 Patch 只执行一次。

- [x] **Step 6: 运行 PostgreSQL、SSE 与 Docker 核心门禁**
  Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/database tests/integration/api/test_session_sse.py tests/integration/api/test_restart_recovery.py tests/integration/workspace -q -m integration`
  Commit: `[root] feat: 完成会话排队与恢复`

## Slice 5: Two-Layer Context Compaction

**User-visible outcome:** 长 Session 在预算压力下显示压缩节点；用户继续追问时，Agent 仍保留目标、确认决定、仓库事实、修改文件、最后测试状态和未解决问题；原始消息和证据仍可查看。

**Risk and Test-First scope:** 摘要 Schema、事实提取、语义摘要校验、Event 顺序、Artifact、Token 复核和恢复信息先写失败测试。

**Files:**

- Modify: `src/codeturn/domain/{context,event,checkpoint}.py`
- Create: `src/codeturn/ports/context_summarizer.py`
- Create: `src/codeturn/runtime/{evidence_compactor,session_compactor}.py`
- Modify: `src/codeturn/runtime/context_pipeline.py`
- Modify: `src/codeturn/runtime/turn_runner.py`
- Modify: `src/codeturn/adapters/model/openai_compatible.py`
- Modify: `src/codeturn/application/{event_projection,session_service,recovery_service}.py`
- Create: `tests/component/runtime/test_context_compaction.py`
- Create: `tests/integration/database/test_context_artifacts.py`
- Create: `tests/integration/api/test_compaction_events.py`
- Create: `tests/contract/test_context_summary_schema.py`
- Create: `web/src/features/sessions/CompactionNode.tsx`
- Modify: `web/src/features/sessions/{ChatStream,SessionPage}.tsx`
- Modify: `web/src/api/types.ts`

**Interfaces:**

- Consumes: Slice 4 的 Session Event、Checkpoint、Artifact 和恢复流程。
- Produces: `TurnEvidenceCompactor`；`SessionContextCompactor`；`ContextSummarizer` Port；摘要 Artifact；压缩 Event 与 UI 节点。

- [x] **Step 1: 写压缩和恢复失败测试**
  添加 `test_turn_evidence_compactor_keeps_latest_failure_and_modified_files`、`test_semantic_summary_schema_rejects_invented_ranges`、`test_compaction_preserves_original_events`、`test_context_rebuild_stays_within_budget`、`test_cannot_fit_fails_with_budget_exhausted`、`test_resume_after_compaction_preserves_goal_decisions_and_open_questions`。
  Run: `.\.venv\Scripts\python.exe -m pytest tests/component/runtime/test_context_compaction.py tests/contract/test_context_summary_schema.py -q`
  Expected: FAIL，因为当前压缩只处理单 Run 的工具记录且没有语义摘要 Port。

- [x] **Step 2: 实现确定性与语义摘要合并**
  确定性提取文件、测试、错误、Tool Call 和 Event 范围；`ContextSummarizer` 生成目标、决定、约束、未完成事项；Schema 校验后合并，拒绝越界或不受支持的事实。

- [x] **Step 3: 接入 ContextPipeline**
  按 Runtime 指令、当前用户消息、未完成状态、最新测试、近期对话、Session Summary、Turn evidence、Repository context 的顺序构造有界上下文；Repository 和 Observation 作为不可信数据隔离。

- [x] **Step 4: 实现压缩 Event 与 Checkpoint**
  按 `CONTEXT_COMPACTION_STARTED → Summary Artifact → CONTEXT_COMPACTED → CHECKPOINT_SAVED` 追加；模型摘要期间不持有数据库事务；原始事实不删除。

- [x] **Step 5: 实现压缩 UI 和恢复场景**
  对话流显示压缩原因、摘要 Artifact 和覆盖 Event 范围；刷新后仍可查看节点并从摘要继续。

- [x] **Step 6: 运行真实 Artifact/Checkpoint 和恢复门禁**
  Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/database/test_context_artifacts.py tests/integration/api/test_compaction_events.py -q -m integration`
  Commit: `[root] feat: 完成会话双层上下文压缩`

## Slice 6: Extension Ports, Complete Workbench And Release Evidence

**User-visible outcome:** 本地 Web 完整支持 Session 列表、CHAT/PROJECT 创建、对话、Tool Trace、Diff、Tests、审批、取消、压缩节点、Artifact、Budget、归档和重新打开；最终演示完成分析 → 修改 → 测试 → 刷新继续追问答。

**Risk and Test-First scope:** MCP/Skill/RepositorySearch Port 契约、归档状态和最终恢复/E2E 先写测试；样式、布局和普通组件同步测试。

**Files:**

- Create: `src/codeturn/ports/{tool_provider,repository_search,skill_source}.py`
- Create: `src/codeturn/adapters/tools/builtin_provider.py`
- Create: `tests/contract/test_extension_ports.py`
- Create: `tests/contract/test_session_openapi.py`
- Create: `tests/integration/evaluation/test_session_scenarios.py`
- Create: `tests/integration/evaluation/test_multiturn_compaction.py`
- Create: `web/src/features/sessions/{BudgetPanel,ArtifactPanel,TracePanel}.tsx`
- Create: `web/tests/e2e/session-workbench.spec.ts`
- Create: `docs/runbooks/codeturn-v1-5-demo.md`
- Modify: `src/codeturn/api/routes/sessions.py`
- Modify: `src/codeturn/application/session_service.py`
- Modify: `src/codeturn/evaluation/` 以通过新 TurnRunner 运行现有 Python 修复任务
- Modify: `web/src/app/AppShell.tsx`
- Modify: `web/src/router.tsx`
- Modify: `web/src/index.css`
- Modify: `README.md`
- Modify: `docs/engineering/architecture.md`
- Modify: `docs/engineering/agent-protocol.md`
- Modify: `docs/engineering/tools-and-sandbox.md`
- Modify: `docs/engineering/testing-and-evaluation.md`
- Modify: `docs/engineering/roadmap.md`
- Modify: `docs/engineering/progress.md`
- Modify: `THIRD_PARTY_NOTICES.md`，仅在发生直接第三方代码复用时

**Interfaces:**

- Consumes: 前五片的完整 Session Runtime、Workspace、Tool、审批、SSE、恢复和压缩。
- Produces: 稳定但未实现的 `ToolProvider`、`RepositorySearch`、`SkillSource` Port；完整公开 Session API；可复现 Demo、Mock Evaluation 和发布证据。

- [ ] **Step 1: 写扩展 Port 和最终端到端失败测试**
  添加 `test_custom_tool_provider_uses_same_schema_policy_and_artifact_rules`、`test_skill_is_context_only_and_cannot_execute`、`test_repository_search_returns_bounded_evidence`、`test_archive_preserves_workspace_and_events`、`test_unarchive_restores_active_session`、`test_project_session_analysis_edit_test_reload_continue`。
  Run: `.\.venv\Scripts\python.exe -m pytest tests/contract/test_extension_ports.py tests/integration/evaluation/test_session_scenarios.py -q`
  Expected: FAIL，因为扩展 Port、归档完整语义和最终 Workbench 尚未完成。

- [ ] **Step 2: 实现扩展 Port 契约**
  定义命名空间 Tool、MCP 来源元数据、版本化 Skill Context 和代码检索证据边界；只实现 Builtin Tool Provider，不实现 MCP/Skill 管理器和向量数据库。

- [ ] **Step 3: 完成 Web 工作台**
  左侧 Session 列表和创建；中间对话与执行流；右侧 Context/Changes/Tests/Artifacts/Budget/Trace；底部消息、停止和审批；移动端分区保持等价能力。归档后可在归档视图重新打开。

- [ ] **Step 4: 迁移评测和演示**
  保留 20 个 Python 修复任务，新增仓库分析、审核、多轮上下文和压缩恢复场景。Mock Evaluation 必须确定性；真实模型报告单独记录模型、Token、成本、延迟和失败分类。

- [ ] **Step 5: 完成全量里程碑门禁**
  Run: `.\.venv\Scripts\python.exe -m pytest tests/unit tests/contract tests/component -q`
  Run: `.\.venv\Scripts\python.exe -m pytest tests/integration -q -m integration`
  Run: `.\.venv\Scripts\ruff.exe check src tests && .\.venv\Scripts\ruff.exe format --check src tests`
  Run: `.\.venv\Scripts\ty.exe check src\codeturn && .\.venv\Scripts\pyright.exe --pythonpath .\.venv\Scripts\python.exe src\codeturn && .\.venv\Scripts\lint-imports.exe`
  Run: `.\.venv\Scripts\alembic.exe upgrade head && .\.venv\Scripts\alembic.exe check`
  Run: `pnpm --dir web lint && pnpm --dir web test && pnpm --dir web build && pnpm --dir web test:e2e`
  Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/evaluation -q -m evaluation`
  Run: `git diff --check`

- [ ] **Step 6: 更新文档并提交**
  README、协议、架构、工具/沙箱、测试和进度只写实际实现和实际验证结果；不创建平行阶段报告。
  Commit: `[root] feat: 发布CodeTurn Session Runtime V1.5`

## Migration And Rollback

- 每个 Slice 使用一个聚焦提交，提交前运行 `git status --short` 并只添加该 Slice 文件。
- 旧 Run 包、路由、表和测试不作为长期兼容层；旧数据表仅在一次可逆 Alembic 迁移中改名为 `legacy_repairpilot_*`。
- 新表、API、CLI、配置前缀和 Web 路由在同一 Slice 内保持一致，不维护两套公开入口。
- 回滚优先使用 `git revert <sha>`；数据库使用对应 Alembic downgrade。禁止 `reset --hard`、`checkout --`、`clean` 和强制推送。
- 当前 43 项未提交文档改动不得被实现提交吸收，除非某次修改明确属于当前 Slice 的文档同步范围。
- 若新切片失败，保留既有用户改动和已生成 Artifact，先恢复旧 Slice 的可运行状态，再修正范围内的新提交。

## Verification Matrix

| Requirement | Slice | Primary tests | Real boundary |
|---|---:|---|---|
| Session/Turn/Step 领域 | 1 | `test_session_turn.py` | PostgreSQL |
| Event 唯一事实源 | 1, 4 | `test_session_events.py`, recovery tests | PostgreSQL + SSE |
| 连续 CHAT | 1 | `test_chat_turn.py`, `session-chat.test.tsx` | API + Playwright |
| Project Workspace | 2 | `test_project_turns.py`, workspace tests | Git snapshot |
| 仓库分析/审核 | 2 | repository tool tests | Workspace + API |
| Patch/测试/审批 | 3 | approval/policy/sandbox tests | Docker |
| 一个活动 Turn/队列 | 4 | queue tests | PostgreSQL |
| 取消与恢复 | 3, 4 | cancellation/recovery tests | API restart + Docker |
| Session SSE | 1, 4 | SSE contract/reconnect tests | HTTP stream |
| 双层压缩 | 5 | compaction and recovery-information tests | Artifact + PostgreSQL |
| Web 全部证据 | 2-6 | component + Playwright | Browser |
| MCP/Skill/检索 Port | 6 | extension port contract | Contract only |

## Approved Contract Extension

用户已批准新增 `POST /api/v1/sessions/{session_id}/unarchive`。归档为可逆控制操作；
重新打开继续使用原 Session、Workspace 和 Event 历史，且必须通过预期版本、幂等键和
`ARCHIVED → ACTIVE` 状态机校验。
