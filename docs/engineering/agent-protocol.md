# CodeTurn Agent Protocol

> `schema_version`: `codeturn-v1`

## 状态

Session：`ACTIVE ↔ ARCHIVED`。

Turn：

```text
QUEUED → RUNNING → COMPLETED
   │        ├────→ FAILED
   │        ├────→ CANCELLED
   │        └────→ WAITING_APPROVAL → RUNNING
   │                                  ├→ FAILED
   │                                  └→ CANCELLED
   └──────→ CANCELLED
```

终态为 `COMPLETED / FAILED / CANCELLED`。

## ModelDecision

- `RESPOND`：用户可见 Markdown。
- `CALL_TOOL`：工具名、严格参数和原因。

模型不能请求审批、修改 Turn 状态或提升 Capability。审批由 Tool Policy 产生。

传输级 Provider 重试属于同一个逻辑 Model Step，不额外产生 `MODEL_REQUESTED`，也不会重放
已经执行的 Tool。重试耗尽后可使用确定性 Fallback；Fallback 返回的仍是
`codeturn-v1` Decision。

Provider 返回的原始结构化响应保存为 `MODEL_OUTPUT` Artifact。`MODEL_RESPONDED` 只记录
`model_output_artifact_id`、`model_output_sha256`、Token、费用和 `step_id`，不复制正文。
恢复时校验 Artifact 所属 Session/Turn、类型和哈希；校验通过后重放 Decision，不重新调用
Provider。Artifact 缺失、不可读或哈希不一致时使用 `CHECKPOINT_INVALID`。

## Event

每个 Event 包含：

```text
event_id
session_id
turn_id?
step_id?
sequence
type
schema_version
created_at
payload
causation_id?
correlation_id?
```

HTTP 请求可携带 `X-Trace-ID` UUID。中间件缺失时生成新值，并把同一个值写入 Event 的
`correlation_id` 与公开 `trace_id` 投影。该字段用于跨 Session、Turn、Model 和 Tool
定位，不包含 Prompt 或响应正文。

核心类型：

```text
SESSION_CREATED
SESSION_ARCHIVED
SESSION_UNARCHIVED
USER_MESSAGE_RECORDED
TURN_QUEUED
TURN_STARTED
MODEL_REQUESTED
MODEL_RESPONDED
DECISION_RECORDED
DECISION_REJECTED
POLICY_DECIDED
APPROVAL_REQUESTED
APPROVAL_GRANTED
APPROVAL_DENIED
TOOL_STARTED
TOOL_FINISHED
TOOL_FAILED
OBSERVATION_RECORDED
CONTEXT_COMPACTION_STARTED
CONTEXT_COMPACTED
CHECKPOINT_SAVED
ASSISTANT_MESSAGE_RECORDED
TURN_COMPLETED
TURN_FAILED
TURN_CANCELLED
TURN_RESUMED
REPOSITORY_INDEX_STARTED
REPOSITORY_INDEX_READY
REPOSITORY_INDEX_FAILED
REPOSITORY_SEARCH_PERFORMED
REPOSITORY_SEARCH_DEGRADED
```

Event 仅追加。公开投影不得暴露完整 Decision 参数、Prompt、密钥、完整环境变量或宿主路径。

## Step 与 Tool

Step 不保存为可变实体，而由 Event 的 `step_id` 关联模型决策、Tool Call 和 Observation。
MVP 每 Step 最多一次模型调用和一次 Tool Call。

Step 在预算和取消预检通过后开始。`MODEL_REQUESTED` 是持久化后的 Step 起点，payload
包含 1-based `step_index`。同一 Step 的 `MODEL_REQUESTED`、`MODEL_RESPONDED`、
Decision、Policy、Approval、Tool、Observation 和终态事件必须复用同一个 `step_id`。
传输重试和中断后的模型重发属于同一个逻辑 Step，不能创建虚假 Step。

`StepProjection` 和 `ExecutionPlanProjection` 只从 Event 重放，不保存为可变计划实体。
公开投影只包含 Step 序号、Phase、Decision 类型、Tool 参数摘要和 digest、Observation
引用、进度和稳定失败码；不复制 Prompt、原始模型正文、完整 Tool 输出或敏感路径。

Repository 搜索事件与 Tool Step 复用相同 `step_id`、`tool_call_id` 和 trace。公开
`REPOSITORY_SEARCH_PERFORMED`/Tool observation 只包含 `index_id`、策略、候选数、命中数、
通道排名、文件/行号、分数、Artifact 引用、降级和 no-result 状态；不得暴露源码预览。
`REPOSITORY_SEARCH_DEGRADED` 列出缺失通道，degraded 结果不能证明 T05 完整质量门禁通过。

## Budget 与进度

每个 Turn 在外部调用前检查 Step、Tool、费用和活跃墙钟预算：

```text
STEPS
TOOL_CALLS
COST_USD
WALL_TIME
```

预算失败使用 `BUDGET_EXHAUSTED`，payload 的 `budget_kind` 区分上述限制。Tool 在
`TOOL_STARTED` 时占用调用预算；模型响应返回后记录实际 Token、费用和调用状态。
RUNNING 活跃墙钟不包含 QUEUED 和 WAITING_APPROVAL 的用户等待时间。

模型和 Tool 调用必须可被取消或墙钟截止立即打断。取消在 `TOOL_STARTED` 前发生时不执行
Tool；Tool 已启动但无法确认结果时保留不确定证据，不自动重放。

无进展判断使用 Tool 名称、规范化参数 digest、Workspace generation 和 Observation
fingerprint。成功写入且产生进展时推进 generation；写入后读取、失败后更换参数和写入后
重跑测试不得仅因调用名称重复被终止。达到 `no_progress_limit` 使用 `NO_PROGRESS`。

Tool 执行链：

```text
CALL_TOOL
→ Registry
→ Schema
→ Capability / Policy
→ ALLOW / ASK / DENY
→ Tool
→ Artifact
→ Observation
→ Event
```

批准后复用原 `tool_call_id` 和原参数。拒绝不执行 Tool。`TOOL_STARTED` 无终态 Observation
时，恢复不得自动重试。

## 恢复

恢复只依赖持久 Turn、Event、Checkpoint、Workspace 和租约，不读取进程内任务对象。稳定
分类为：

```text
SAFE_TO_CONTINUE
RETRY_MODEL_STEP
TOOL_RESULT_UNCERTAIN
CHECKPOINT_INVALID
WORKSPACE_UNAVAILABLE
WAIT_FOR_APPROVAL
TERMINAL
```

Running Turn 的有效 Checkpoint 必须属于本 Session/Turn、不得超前 Event，并有对应
`CHECKPOINT_SAVED` 和已完成 Tool 证据。模型请求无响应且不存在未决 Tool 时，重发同一
逻辑 Step，不新增 `MODEL_REQUESTED`。`TOOL_STARTED` 无终态时必须停止自动执行。

获得租约并完成恢复评估后，在执行恢复动作前记录 `TURN_RESUMED`。终态 Turn 不恢复；
Waiting Approval 本身不产生恢复记录，批准或拒绝后再记录并继续。重复恢复竞争者只有
租约所有者可以产生 `TURN_RESUMED` 和后续终态。

## Context

压缩顺序：

```text
CONTEXT_COMPACTION_STARTED
→ Summary Artifact
→ CONTEXT_COMPACTED
→ CHECKPOINT_SAVED
```

摘要包含目标、确认决定、约束、仓库事实、修改文件、最后测试状态、失败尝试、未解决事项、
下一步和真实 Event 范围。

## 错误

错误使用稳定错误码，例如 `MODEL_ERROR`、`TOOL_ARGUMENT_INVALID`、
`TOOL_RESULT_UNCERTAIN`、`WORKSPACE_UNAVAILABLE`、`BUDGET_EXHAUSTED`、
`CHECKPOINT_INVALID`、`NO_PROGRESS`。自由文本只用于诊断展示，不控制状态。
