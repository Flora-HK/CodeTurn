# CodeTurn T04 Step 证据、预算与恢复

> 起点 commit：`da84e66`
>
> T04 主切片结果：`149b602`
>
> Artifact 补口分支：`task/codex/2026-12-05-t04-model-output-artifact`
>
> Artifact 补口结果：本次 T04 补口 commit（以 `git log` 为准）
>
> 范围：Step 证据、执行计划投影、预算门禁、无进展停止、Checkpoint 恢复；不包含 T10 Worker/Router、真实模型评测或外部 Queue

## 1. 交付内容

- T04-A：稳定 `step_id` 贯穿 Model、Decision、Policy、Approval、Tool、Observation 和终态 Event。
- T04-A：模型原始响应持久化为 `MODEL_OUTPUT` Artifact，Event 只保存引用与哈希。
- T04-A：新增只读 Turn Plan 投影和 API，公开投影不复制 Prompt、模型正文或完整 Tool 输出。
- T04-B：执行 Step、Tool、费用、活跃墙钟和无进展限制，失败使用 `BUDGET_EXHAUSTED` + `budget_kind` 或 `NO_PROGRESS`。
- T04-B：取消和墙钟可中断等待中的模型调用；调用开始后准确计入预算。
- T04-C：新增纯领域 `RecoveryAssessment`，区分继续、模型重发、Tool 不确定、Checkpoint 无效、Workspace 不可用、等待审批和终态。
- T04-C：模型中断复用原 Step 重发；Tool 中断不重放；安全继续产生 `TURN_RESUMED`。
- T04-C：模型响应已持久化但 Decision 未记录时，恢复校验 Artifact 后重放，不再次调用 Provider。
- T04-C：Checkpoint 校验 Session/Turn、事件高水位、Tool 证据和 Workspace 引用；租约竞争只有一个恢复所有者。

## 2. 关键不变量

- Event 仍是唯一执行事实源，Step 和 Execution Plan 不保存为可变实体。
- Turn 状态机、终态不可恢复、一个 Session 单活动 Turn 均保持不变。
- Waiting Approval 重启后仍等待，批准后复用原 `tool_call_id` 且 Tool 最多执行一次。
- 公开投影不包含 Prompt、原始模型正文、完整 Decision 参数、完整 Tool 输出或宿主路径。
- T04 不扩大 Tool Capability、权限、路径安全或 Sandbox 边界。

## 3. 验收覆盖

| 场景 | 自动化证据 |
|---|---|
| 3 个模型 Step、2 个 Tool、RESPOND Step 可重放 | `tests/unit/application/test_execution_projection.py`、`tests/component/application/test_project_tool_turns.py` |
| Plan/Event 公开净化 | `tests/contract/test_session_api.py`、`tests/unit/api/test_public_event_projection.py` |
| Step/Tool/费用/墙钟/无进展限制 | `tests/component/application/test_turn_limits.py`、`tests/unit/domain/test_budget_and_progress.py` |
| 取消打断阻塞模型调用 | `tests/component/application/test_turn_cancellation.py` |
| 模型中断恢复同一 Step | `tests/integration/api/test_restart_recovery.py` |
| 模型输出 Artifact 持久化、哈希校验与无 Provider 重放 | `tests/component/application/test_model_output_artifact.py` |
| Tool 中断不重放 | `tests/component/application/test_recovery_flow.py` |
| Checkpoint/Workspace/终态恢复分类 | `tests/unit/domain/test_recovery_assessment.py` |
| 两个恢复竞争者只有一个继续 | `tests/component/application/test_recovery_flow.py` |

## 4. 实际验证

执行日期：2026-12-05。

- Unit + Contract + Component：`112 passed, 1 skipped`。
- PostgreSQL + Docker + API + Workspace Integration：`23 passed`。
- Web Vitest：`31 passed`。
- Playwright Desktop + Mobile：`21 passed, 3 skipped`。
- Ruff：通过。
- ty：通过。
- Pyright：`0 errors`。
- import-linter：`5 kept, 0 broken`。
- Alembic check：`No new upgrade operations detected`。
- Web lint、build：通过。
- `git diff --check`：通过。

跳过项来自 Windows 符号链接限制和既有移动端跳过，不是 T04 失败。

## 5. 已知边界

- 未调用真实模型，不声明真实模型准确率、生产稳定性或性能收益。
- 有完整 `MODEL_OUTPUT` Artifact 引用时自动重放；旧 Event 缺少 Artifact、Artifact 不可读或
  哈希不一致时保持 `CHECKPOINT_INVALID`。
- 未执行 Prometheus、OpenTelemetry Collector、外部 Queue、多 Worker、Router 或 T10 编排。
- 所有结果来自本地 Mock、PostgreSQL、Docker Workspace 和浏览器自动化门禁。
