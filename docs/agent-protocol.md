# Agent Protocol

> `schema_version`: `codeturn-v1`  
> 代码生成的 OpenAPI 和契约测试是 API 契约的唯一事实源。

## 状态

Session：

```text
ACTIVE ↔ ARCHIVED
```

Turn：

```text
QUEUED → RUNNING → COMPLETED
   │        ├────→ FAILED
   │        ├────→ CANCELLED
   │        └────→ WAITING_APPROVAL → RUNNING
   └──────→ CANCELLED
```

终态为 `COMPLETED / FAILED / CANCELLED`。终态 Turn 不恢复；重试创建新 Turn。

## Model Tool Calling

模型请求通过 Provider 原生 Tool Calling 返回内容块：

```text
TextBlock     { type, text }
ToolCallBlock { type, provider_call_id, tool_name, arguments }
```

- `ModelRequest.tools` 从 `ToolDefinition` 生成严格 JSON Schema。
- OpenAI 兼容 Provider 使用 `tools`、assistant `tool_calls` 和带 `tool_call_id` 的
  `tool` 消息。
- 一个响应可以包含多个 Tool Call；Runtime 在同一 Step 中按原顺序处理，副作用工具串行。
- Tool Result 必须与 Provider Call ID 配对，不能发送孤立 Tool 消息。
- 模型不能请求审批、修改 Turn 状态、提升 Capability 或直接写数据库。
- 历史 `codeturn-v1` `RESPOND / CALL_TOOL` Artifact 仍可规范化为新内容块进行恢复；
  新 Turn 不再依赖文本 JSON Decision。

传输级 Provider 重试属于同一逻辑 Model Step，不重复产生 `MODEL_REQUESTED`，也不会重放
已执行的 Tool。重试耗尽后可使用确定性 Fallback。

`MODEL_REQUESTED` 保存实际请求的 Context Manifest 摘要：Event 范围、估算 Token、
Provider 可用上下文、所选/省略 Evidence 数、Working State 版本、Workspace generation、
压缩级别和 Manifest hash。B02 还记录 `request_generation` 与 `request_reason`
（`INITIAL` / `REACTIVE_REBUILD`）；只有 Context Manifest 真正改变时才新增 generation。
不保存完整 Prompt。

Provider 的原始结构化响应保存为 `MODEL_OUTPUT` Artifact。`MODEL_RESPONDED` 只保存：

```text
model_output_artifact_id
model_output_sha256
input_tokens
output_tokens
cost_usd
step_id
```

恢复时先校验 Artifact 所属 Session/Turn、类型和哈希，再重放文本和 Tool Call 内容块，
不重新调用 Provider。

## Event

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

Event 只追加。公开 `trace_id` 映射自 `correlation_id`，不包含 Prompt 或响应正文。

TurnRunner、恢复和执行投影通过 `after_sequence + limit` 有界分页读取完整 Event 链，
默认每批最多 1,000 条。公开 Event REST/SSE 的游标分页保持独立。无法推进 sequence 的
Repository 分页会立即失败，避免静默截断或死循环。

核心事件：

```text
SESSION_CREATED
SESSION_ARCHIVED
SESSION_UNARCHIVED
SESSION_TITLE_UPDATED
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
TOOL_INTENT_DEDUPLICATED
TOOL_FINISHED
TOOL_FAILED
OBSERVATION_RECORDED
CONTEXT_COMPACTION_STARTED
CONTEXT_COMPACTED
PROGRESS_GATE_TRIGGERED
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
MEMORY_ADMITTED
MEMORY_REVOKED
```

公开投影不得暴露 Prompt、模型正文、完整 Decision 参数、完整 Tool 输出、凭证或宿主路径。

## Step 与 Tool

Step 不保存为可变实体，而由 Event 的 `step_id` 关联。一个 Turn 的 `step_index` 从 1 开始。

同一 Step 的 Model、Tool Call、Policy、Approval、Tool、Observation 和终态事件必须复用
`step_id`。一个模型响应中的多个调用也属于同一 `step_id`；Provider Call ID 只负责协议配对，
内部 `tool_call_id` 负责审批、幂等和持久化。

Tool 执行链：

```text
ToolCallBlock
→ Registry
→ Schema
→ Capability / Policy
→ ALLOW / ASK / DENY
→ Intent Reuse / Tool
→ Validated Tool Result
→ Raw Observation / Artifact
→ Evidence Record + Model View
→ Event
```

批准后复用原 `tool_call_id`、Provider Call ID、参数和参数摘要。拒绝不执行 Tool。
审批决策在服务端按 Session 加锁并保持 in-flight 标记；同一 approval 的重复批准不会再次
排队执行，冲突决策返回版本冲突。前端在决策请求返回后立即锁定按钮，直到审批 ID 被新的
审批替换或请求失败，避免旧审批被第二次点击重放。

`apply_patch` 的 `git apply --check` 失败按 `TOOL_ARGUMENT_INVALID` 处理，不冒充路径越界；
只有真实路径守卫失败才返回 `WORKSPACE_ESCAPE`。

### Tool Result Projection

Tool Result 分成三个消费者视图：

- Raw Observation / Artifact：恢复和审计事实。
- EvidenceRecord：Intent、Coverage、Novelty、文件和结果指纹。
- `model_view_schema=tool-view-v1`：下一轮模型真正可阅读的内容。

`Artifact ID`、Evidence ID、hash 或“读取成功”摘要本身不构成有效模型结果。Provider 不会
自行解引用 Runtime UUID，因此 ToolDefinition 必须声明 `model_view_projector`；新增 Tool
没有投影器时 Contract 测试失败。

默认投影：

- `read_file`：path、行范围、有界正文、truncated、next_start_line。
- `search_code/search_repository`：有界命中列表、文件、行号和 preview。
- `list_files/glob/repository_overview`：有界路径、入口和类型统计。
- `run_tests`：退出码、失败测试、stdout/stderr 预览和 Artifact。
- `git_diff/apply_patch`：变更文件、hash/计数和有界 diff 预览。

投影大小由 ToolDefinition 限制。大结果保留原始 Event/Artifact，`model_view` 只放有界
预览；正文截断时模型通过后续 read range 继续，不依赖 Artifact 解引用。历史 Event 没有
`model_view` 时，Runtime 从 Raw Observation 做 deterministic、有界 fallback。

`DUPLICATE_REUSED` 必须复用原 `model_view`；否则去重会再次造成“有 Evidence、无内容”。

## Budget 与进度

预算类型：

```text
STEPS
TOOL_CALLS
INPUT_TOKENS
COST_USD
WALL_TIME
```

预算在外部调用前检查。Tool 在 `TOOL_STARTED` 时占用调用预算；模型返回后记录实际 Token、
费用和调用状态。活跃墙钟不包含 QUEUED 和 WAITING_APPROVAL。

Tool Intent 使用稳定语义键：search 归一化 query/scope/glob，read 归一化 path/line range，
list/glob 归一化 path/pattern/hidden policy，test 归一化 target set。`max_results`、
`max_entries` 和 `limit` 默认不进入 Intent；只有上次结果截断且请求扩大范围时才重新执行。
Workspace generation 改变后，旧读取证据失效。

Session Workspace 的 `base_commit` 是来源仓库基线，`head_commit` 是隔离仓库当前 HEAD，
`generation` 随成功的 Workspace Commit 单调递增。续跑时 Runtime 必须确认隔离仓库 HEAD
与记录的 `head_commit` 一致，并确认 `base_commit` 是其祖先；旧记录没有 `head_commit` 时
只允许一次可审计迁移。Attach 失败必须形成 `WORKSPACE_UNAVAILABLE` 终态，不允许排队 Turn
因后台任务异常永久停留。

重复 Intent 在 Handler 和 `TOOL_STARTED` 之前返回 `DUPLICATE_REUSED`，携带
`existing_evidence_id`、Intent key、关键事实和原 Artifact 引用；不执行 Handler、不生成重复
Artifact、不重复计 Tool 完成或 Evidence Novelty，但仍生成合法 Tool Result。

每个 Step 比较新增文件、符号、行范围、搜索命中、测试状态、失败和确认决定。连续
`no_progress_limit` 个 Step 没有 Novelty 时记录一次 `PROGRESS_GATE_TRIGGERED`，下一轮移除
Tool Schema 并注入强制回答指令。模型直接回答时可以完成；继续请求 Tool 时以
`NO_PROGRESS` 失败，不伪造完成。

若 `run_tests` 已成功且之后连续出现只读 Tool Step，Runtime 会在 `no_progress_limit` 阈值
内触发 `PROGRESS_GATE_TRIGGERED`，关闭下一轮 Tool Schema，要求模型基于已有测试证据收尾。
新的写入或测试会重置该只读循环。

默认 Turn 上限为 24 Step、32 Tool Call、250,000 累计输入 Token、16,000 单次输出
Token、20 分钟和 0.50 USD。`max_input_tokens` 作为累计输入预算的兼容序列化别名保留。
Provider 能力单独声明 `context_window_tokens / max_output_tokens /
safety_margin_tokens`，单次输入可用容量为三者计算后的 `usable_context_tokens`。

压缩判断只比较实际请求和 `usable_context_tokens`，默认阈值为 80%；累计输入 Token
只用于 Turn 总成本上限。纯问候类请求不提供工具 Schema，要求直接回答。

## 恢复

恢复只依赖持久 Turn、Event、Checkpoint、Artifact、Workspace 和租约：

```text
SAFE_TO_CONTINUE
RETRY_MODEL_STEP
TOOL_RESULT_UNCERTAIN
CHECKPOINT_INVALID
WORKSPACE_UNAVAILABLE
WAIT_FOR_APPROVAL
TERMINAL
```

- 模型请求无响应且不存在未决 Tool 时，可重发同一逻辑 Step。
- `TOOL_STARTED` 后没有 `OBSERVATION_RECORDED` 时，即使已写入 `TOOL_FINISHED/FAILED`，
  也必须按 `TOOL_RESULT_UNCERTAIN` fail closed，不得自动重试。
- 已完成 Tool 的 Observation 应复用，不重新执行。
- Checkpoint 中的完成 Tool 只能由 `OBSERVATION_RECORDED` 证明。
- 等待审批在重启后仍等待；拒绝或批准后再恢复。
- 重复恢复竞争者只有租约所有者可以记录 `TURN_RESUMED` 和后续终态。

## Context Evidence

Context View 从 Event 和 Artifact 确定性重建，Summary 只作为可删除缓存：

```text
Event / Artifact
→ Working State
→ Evidence Ledger + Coverage
→ Context Assembler
→ bounded ModelRequest + Context Manifest
```

- `WorkingState` 保存原始目标、当前 Turn 请求、阶段、用户/Runtime 约束、已确认决定、
  修改文件、最后测试状态、具体缺口和下一步。
- `EvidenceRecord` 为 read/search/glob/list/overview/test/patch/diff 保留工具身份、参数
  digest、稳定 intent key、文件与符号引用、关键事实、结果指纹和 Artifact 引用。
- `Coverage` 汇总 query、scope、pattern、目录、文件/行范围、符号、测试、修改文件和缺口。
- Assembler 固定当前请求，按预算选择相关历史 Evidence 和最近 Tool Evidence；Tool
  Call/Result 作为不可拆分批次处理，大结果只放结构化摘要与 Artifact 引用。
- Assistant 文本不得自动成为 Open Gap；审批或用户确认之外的内容不得成为 Confirmed
  Decision。

当前已交付预算拆分、Working State v3 来源 Anchor、ContextPlanner 双预算选择、Evidence
Ledger、Coverage、Assembler facade、Canonical Intent 去重、Progress Gate、Tool Result
Projection、Continuity Summary v3、旧 Session Event 重建和 5,000 Event 分页读取。

## Context Compaction

```text
CONTEXT_COMPACTION_STARTED
→ Summary Artifact
→ CONTEXT_COMPACTED
→ CHECKPOINT_SAVED
```

摘要字段：

- `schema_version=continuity-summary-v3`。
- 目标。
- 确认决定。
- 约束。
- Repository facts。
- 修改文件。
- 最后测试状态。
- 失败尝试。
- 未解决问题。
- 下一步。
- Lookup hints 与带 `source_event_range` 的 Semantic Notes。
- 真实 Event 范围。
- Workspace generation。
- Manifest hash。
- 压缩级别。

压缩链：

```text
Level 0：不压缩
Level 1：大 Tool Output 保存为 Artifact
Level 2：Observation 投影为 EvidenceRecord
Level 3：Context View 使用 Evidence 引用和大结果预览
Level 4：旧非执行对话做确定性摘要
Level 5：确定性结果仍超限时才允许模型辅助摘要
```

`compact` 与 `rebuild` 都从完整 Event/Artifact 重建 Working State、Evidence Ledger、
Coverage 和 Summary，不读取上一版 Summary 作为压缩输入，因此禁止摘要的摘要。目标、
约束、确认决定、七类 Tool facts、失败和缺口均从 Event 重新继承。

Summary 加载时校验 Artifact hash、`continuity-summary-v3` schema、Manifest hash 和 Workspace
generation。旧版本、损坏或 Workspace 失配的 Summary 返回无效，由 Event 重建 Context View；
336 Event 旧 Session 已覆盖重建回归。

压缩不删除原始 Event、Message 或 Artifact。

Provider 返回 context overflow 时，TurnRunner 可在没有副作用 Tool 在途的情况下重建一次
Context 并重试同一逻辑 Step。第二次仍 overflow 以 `BUDGET_EXHAUSTED` 结束，不循环。

## Memory Protocol

B02 已实现显式 Memory Admission、Search 和 Revoke，不实现自动 Recall：

```text
POST /api/v1/memories
GET  /api/v1/memories/search
POST /api/v1/memories/{memory_id}/revoke
```

- 所有端点使用 Operator Token；HTTP namespace 固定为 `user/local-operator`。
- `source_event_ids` 必须引用真实 Event；Assistant 自述不能成为 evidence。
- `MemoryPolicy` 拒绝临时 Session 指令、凭证样式文本、无稳定来源和 `project/*`。
- B02 没有独立 verifier authority，因此关闭 `VERIFIED_EVIDENCE` Admission；
  `OPERATOR` 需要 Operator authority Event，`EXPLICIT_USER` 必须有用户消息直接支持。
- Memory Record、Revision、Source 与 `MEMORY_ADMITTED` / `MEMORY_REVOKED` 在同一 PostgreSQL
  短事务中写入，并用 Session sequence/version CAS 防止并发覆盖。
- Search 强制 namespace、`ADMITTED`、有效时间窗和非 `SENSITIVE` 过滤。
- 公开 Memory Event 只返回 metadata/source refs 白名单，不返回 Memory body 或 source hashes。
- Memory 不是 Event/Session 的第二事实源，也不能改变 Policy、Capability 或 Approval。
- 自动跨 Session Recall 为 `NOT MET / DEFERRED_TO_B03`；当前没有 TurnRunner /
  ContextAssembler 自动 Memory 调用点。

## 错误

稳定错误码示例：

```text
MODEL_ERROR
TOOL_ARGUMENT_INVALID
TOOL_RESULT_UNCERTAIN
WORKSPACE_UNAVAILABLE
BUDGET_EXHAUSTED
CHECKPOINT_INVALID
NO_PROGRESS
CONTEXT_COMPACTION_FAILED
REPOSITORY_SEARCH_FAILED
```

自由文本只用于诊断，不控制状态。

## T10 Router–Worker Planned Protocol Constraints

本节描述后续计划，不表示当前 API 已支持多 Agent。

### AgentTask

- Trigger、人类消息和其他外部输入先创建持久 `AgentTask`。
- `source_key`、`correlation_id` 或等价关联键用于去重或归并同一任务。
- Task 生命周期独立于 Worker Session 和单次 Assignment。

### Assignment 与 WorkerReport

- Assignment 表示 Worker 的一次执行尝试，不改变 AgentTask 的长期身份。
- WorkerReport 至少包含：

```text
assignment_id
status
summary
changed_files
tests
evidence_event_ids
artifact_ids
workspace_generation
blockers
limitations
```

- Report 内容是不可信证据。Router/Verifier 必须校验引用、权限、Workspace 和失败路径。
- 只有结构化状态和已验证证据可以推进 Task；自然语言完成声明没有终态效力。

### Validation Binding

验证、审批或执行计划必须绑定当前最小状态指纹：

- Task/Assignment version。
- Workspace generation 和关键文件 fingerprint。
- 权限、Policy、Tool/SQL 检查结果和审批摘要。

任何绑定状态变化使旧结果失效，必须重新检查。

### Memory Admission

- 未验证 WorkerReport、Assistant 自述和模型推测不得进入长期记忆。
- 长期条目必须记录来源、版本、验证依据和失效条件。
- 使用记忆前重新检查当前权限、Workspace 和任务上下文。

### Action Authorization

- 模型只能提出动作；Tool 白名单、Policy、审批和不可逆操作分级由 Runtime 执行。
- 副作用已开始但终态未知时按不确定处理，不自动重放。
