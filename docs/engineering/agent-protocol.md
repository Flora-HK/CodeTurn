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
```

Event 仅追加。公开投影不得暴露完整 Decision 参数、Prompt、密钥、完整环境变量或宿主路径。

## Step 与 Tool

Step 不保存为可变实体，而由 Event 的 `step_id` 关联模型决策、Tool Call 和 Observation。
MVP 每 Step 最多一次模型调用和一次 Tool Call。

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
`CHECKPOINT_INVALID`。自由文本只用于诊断展示，不控制状态。
