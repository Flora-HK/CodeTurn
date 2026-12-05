# ADR-0007：Step 证据、预算门禁与检查点恢复

> 状态：Accepted
> 日期：2026-12-05
> 基线：`da84e66`

## Context

T03 已提供 Event 指标和 Trace，但 Model、Decision、Tool 与 Observation 没有从 Step
开始共享稳定 `step_id`。`TurnBudget` 主要作为展示字段存在；重复 Tool Call 没有无进展
语义；Checkpoint 恢复主要检查记录是否存在；`TURN_RESUMED` 尚未形成实际事实。

本轮属于 L2 核心变更，涉及 Turn 内部协议、Event/Checkpoint、公开投影和恢复。Event
仍是唯一执行事实源，Step 不新增持久实体。

## Decision

### Step 关联

- Step 在 Model、Tool、费用、墙钟和取消预检通过后开始。
- 每个 Turn 内 `step_index` 从 1 开始。
- `MODEL_REQUESTED` 持久化成功后才调用模型。
- Model、Decision、Policy、Approval、Tool、Observation 和终态事件复用同一 `step_id`。
- Provider 重试和中断后的模型重发属于同一逻辑 Step。
- `StepProjection` 与 `ExecutionPlanProjection` 是 Event 的纯函数投影。

### 预算与无进展

- 预算使用 Event 可重建账本；Tool 在 `TOOL_STARTED` 时占用调用预算。
- Model、Tool 等外部调用前检查 Step、Tool、费用和活跃墙钟预算。
- 返回后记录实际 Token、费用、调用状态和耗时。
- 墙钟只累计 RUNNING 活跃时间，不包含 QUEUED 和 WAITING_APPROVAL。
- 费用达到上限时先记录实际响应和 Usage，再在进一步处理或外部调用前失败。
- 无进展键包含 Tool、规范化参数 digest、Workspace generation 和 Observation fingerprint。
- 成功写入且产生进展时推进 Workspace generation；写入后读取和写入后测试不会被误杀。
- 达到 `no_progress_limit` 使用 `NO_PROGRESS`，对应 Turn FAILED。

### Checkpoint 与恢复

- Checkpoint 保存 Event 高水位、Step 边界、已完成 Tool 引用、Workspace 引用、Summary
  Artifact 引用和 Pending Approval，不保存完整执行计划。
- Running Turn 恢复必须验证 Checkpoint 与 Event、Turn、Session、Workspace 和审批事实一致。
- 纯领域恢复分类为 `SAFE_TO_CONTINUE`、`RETRY_MODEL_STEP`、
  `TOOL_RESULT_UNCERTAIN`、`CHECKPOINT_INVALID`、`WORKSPACE_UNAVAILABLE`、
  `WAIT_FOR_APPROVAL` 和 `TERMINAL`。
- 模型请求无响应且没有未决 Tool 时，可以在同一 Step 重发模型。
- `TOOL_STARTED` 无终态时结果保持不确定，不自动重试。
- 可从持久事实继续时，在取得租约后、执行恢复动作前记录 `TURN_RESUMED`。
- Waiting Approval 重启后仍等待；批准或拒绝后重新验证，原 Tool 最多执行一次。
- 终态 Turn 不可恢复，一个 Session 单活动 Turn 和一个 Turn 单租约所有者保持不变。

### 模型输出 Artifact

- Provider 原始结构化响应写入 `ArtifactKind.MODEL_OUTPUT`，作为恢复证据。
- `MODEL_RESPONDED` 只保存 Artifact ID、内容哈希、Token、费用和 Step 关联。
- 恢复先校验 Artifact 引用、类型和内容哈希，再从原输出重新解析 Decision。
- 恢复重放不得再次调用 Provider；Artifact 缺失、不可读或哈希不一致使用
  `CHECKPOINT_INVALID`。
- 模型输出正文不进入 Step、Event 或 Turn Plan 公开投影。

### 公开投影

- 新增 Turn 执行计划只读接口。
- Event REST、SSE 和计划投影共用公开净化规则。
- 公开层不返回 Prompt、原始模型正文、完整 Decision 参数或完整 Tool 输出。
- 用户最终消息仍通过 Message 投影返回。

## Consequences

- `agent_events.step_id` 和 `MODEL_OUTPUT` Artifact 类型可复用，预计不需要 Alembic
  migration。
- Event payload 和 OpenAPI 产生兼容性变化，必须同步契约测试和协议文档。
- 恢复逻辑从进程内 Task 状态转为持久事实评估，可以独立单元测试。
- 取消和墙钟需要可中断的外部调用边界；Tool Adapter 必须支持取消和资源收口。
- T10 多 Worker、Router、外部队列和新的工作流引擎不在本 ADR 范围。

## Verification

- Mock Provider 完成 3 个有序 Step 和 2 个 Tool Call，完整关联 Event。
- 五类预算限制和无进展分别有独立测试。
- 模型中断、Tool 中断、Checkpoint 损坏和 Workspace 丢失有稳定分类。
- 两个恢复竞争者和重复审批不会产生双执行或双终态。
- PostgreSQL、Docker、Workspace、API、SSE 和现有前后端门禁不回归。
