# RepairPilot V1 领域模型约束

> 状态：V1-08 CLI 与基础 API 实现完成
> 日期：2026-11-25
> 对应协议：`docs/engineering/agent-protocol.md`
> 本文定义 V1 的具体实体、关系和持久化边界，不重复 Loop 语义

## 1. 建模原则

- Domain 对象不执行 I/O。
- Event 是执行历史的追加式来源。
- Run 状态是从 Event 和 Checkpoint 得到的当前投影。
- 工具原始大输出保存为 Artifact，事件只保存引用和受控摘要。
- Agent 不能直接修改 Workspace 外的任何文件。
- 所有可能含有用户数据或代码内容的字段都必须有长度和序列化边界。

## 2. 聚合与实体

```text
AgentRun
├── RunSpec
├── RunBudget
├── AgentEvent[]
├── Checkpoint?
├── WorkspaceRef
├── ArtifactRef[]
└── final outcome
```

### 2.1 AgentRun

`AgentRun` 是一次任务的聚合根。

核心字段：

| 字段 | 类型 | 约束 |
|---|---|---|
| `id` | UUID | 主键 |
| `status` | RunStatus | 只能通过合法转换修改 |
| `task` | str | 非空，最大 8,000 字符 |
| `repo_ref` | str | 受控仓库标识或 Fixture ID |
| `base_commit` | str \| None | 基准 Git Commit |
| `test_command` | list[str] | 非空参数数组 |
| `budget` | RunBudget | 创建后不可降低已消耗值 |
| `current_step` | int | 从 0 开始递增 |
| `tool_call_count` | int | 不得为负 |
| `last_event_sequence` | int | 单调递增 |
| `workspace_ref` | WorkspaceRef | 运行期间有效 |
| `pending_approval` | ApprovalRequest \| None | V1 保留字段，V1.5 使用 |
| `failure_code` | str \| None | 终态失败时存在 |
| `version` | int | 乐观锁，从 1 开始 |
| `created_at` | datetime | UTC |
| `updated_at` | datetime | UTC |
| `completed_at` | datetime \| None | 终态时存在 |

### 2.2 RunStatus

```text
CREATED
RUNNING
WAITING_APPROVAL
COMPLETED
FAILED
CANCELLED
```

V1 正常路径主要使用 `CREATED -> RUNNING -> COMPLETED/FAILED/CANCELLED`。`WAITING_APPROVAL` 为协议保留状态，V1.5 提供完整交互。

### 2.3 RunSpec

创建后不可修改：

| 字段 | 含义 |
|---|---|
| `task` | 用户任务 |
| `repo_ref` | Fixture 或允许根目录内的仓库引用 |
| `base_commit` | 固定运行版本 |
| `test_command` | 验收命令 |
| `allowed_paths` | 可修改路径，默认为整个 Workspace |
| `provider_profile` | 模型配置名称，不包含密钥 |

### 2.4 RunBudget

至少包括：

- `max_steps`
- `max_tool_calls`
- `max_input_tokens`
- `max_output_tokens`
- `max_cost_usd`
- `max_wall_time_seconds`
- `no_progress_limit`

预算规则：

- 创建时校验正值和上限。
- 消耗只能增加。
- 达到任一硬预算产生 `BUDGET_EXHAUSTED`。

## 3. Action 与工具调用

### 3.1 Action

Action 是一次模型决策的领域对象：

- `TOOL_CALL`
- `REQUEST_APPROVAL`
- `FINISH`

Action 必须先经过 Schema 和 Policy，才能变成 Tool Call。

### 3.2 ToolCall

Tool Call 不作为独立可变业务表，而是通过 Event 和 Step 投影表达。

领域字段：

| 字段 | 含义 |
|---|---|
| `tool_call_id` | UUID |
| `tool_name` | 注册工具名称 |
| `arguments_digest` | 规范化参数 SHA-256 |
| `status` | REQUESTED/RUNNING/SUCCEEDED/FAILED/DENIED |
| `started_at` | 开始时间 |
| `finished_at` | 完成时间 |
| `error_code` | 稳定错误码 |
| `artifact_ids` | 大输出引用 |

参数原文可保存在受控 Event payload，但进入模型上下文前必须脱敏和裁剪。

### 3.3 Observation

Observation 是工具结果的受控领域视图：

- `summary`
- `structured_data`
- `artifact_refs`
- `truncated`
- `error_code`

Observation 不得直接包含无限日志。

## 4. Event 与 Step

### 4.1 AgentEvent

Event 是不可修改的执行事实：

| 字段 | 约束 |
|---|---|
| `event_id` | UUID |
| `run_id` | 外键 |
| `sequence` | 同一 Run 内从 1 连续递增 |
| `type` | 受控枚举 |
| `schema_version` | V1 固定 `agent-protocol-v1` |
| `occurred_at` | UTC |
| `payload` | 受控 JSON |
| `causation_id` | 可选事件或工具调用 ID |
| `correlation_id` | 可选请求或 Step ID |

数据库唯一约束：

```text
(run_id, sequence)
```

Event 不更新、不删除。测试清理使用隔离数据库或 `TRUNCATE`。

### 4.2 Step

Step 是 Event 的只读投影，用于表示一次模型或工具决策。

- 由同一 `step_id` 的 Event 聚合而成。
- V1 不单独持久化可变的 Step 实体。
- API 可以返回 Step 投影，但恢复依据仍是 Event 和 Checkpoint。

## 5. Workspace

### 5.1 WorkspaceRef

| 字段 | 含义 |
|---|---|
| `workspace_id` | UUID |
| `kind` | LOCAL_TEMP/DOCKER |
| `state` | CREATING/READY/STOPPING/DESTROYED/FAILED |
| `base_commit` | 固定源码版本 |
| `created_at` | 创建时间 |

内部路径和容器 ID 不进入公开 API。持久化只保存恢复所需的引用。

### 5.2 Workspace 生命周期

```text
CREATING -> READY -> STOPPING -> DESTROYED
                    -> FAILED
```

- Run 开始前 Workspace 必须 READY。
- Run 进入终态后必须执行清理。
- 清理失败产生明确事件和失败码。

## 6. Artifact

Artifact 保存不适合进入上下文的完整内容：

- 工具原始输出。
- 测试日志。
- Patch。
- Git Diff。
- 生成摘要。

字段：

| 字段 | 含义 |
|---|---|
| `artifact_id` | UUID |
| `run_id` | 所属 Run |
| `kind` | TOOL_OUTPUT/TEST_LOG/PATCH/DIFF/SUMMARY |
| `media_type` | 内容类型 |
| `size_bytes` | 大小 |
| `sha256` | 内容校验 |
| `storage_ref` | 内部存储引用 |
| `created_at` | 创建时间 |

约束：

- Artifact 创建后内容不可修改。
- 下载前校验 Run 和权限。
- 删除遵循 Run 数据保留策略。

## 7. Checkpoint

Checkpoint 保存恢复执行所需的最小状态：

| 字段 | 含义 |
|---|---|
| `checkpoint_id` | UUID |
| `run_id` | 所属 Run |
| `checkpoint_version` | Schema 版本 |
| `version` | 同一 Run 内递增 |
| `last_event_sequence` | 对应已落盘 Event |
| `next_step` | 下一 Step 序号 |
| `completed_tool_call_ids` | 已完成工具 |
| `workspace_ref` | 当前 Workspace |
| `context_summary_artifact_id` | 当前上下文摘要 |
| `last_test_status` | UNKNOWN/PASSED/FAILED |
| `created_at` | UTC |

只有对应 Event 已提交后才允许创建 Checkpoint。一个 Run 可以有多个 Checkpoint，默认读取版本最高且合法的记录。

## 8. 状态转换不变量

- 状态转换必须由领域函数完成。
- API 和 Adapter 不得直接给 `status` 赋值。
- `COMPLETED` 必须有成功测试证据或明确的非测试验收结果。
- `FAILED` 必须有 `failure_code`。
- `CANCELLED` 必须记录取消来源。
- 终态后 Event 只能追加最终清理事件，不能继续模型循环。
- 同一 Run 同时最多一个执行所有者。
- 终态 Workspace 清理成功后，Run 投影记录 `DESTROYED`；失败记录 `FAILED`。
- 成功 Patch 的 Run Outcome 可引用不可变 `PATCH` Artifact。

## 9. 并发与幂等

- Run 更新使用 `version` 乐观锁。
- 创建 Run 使用客户端 `Idempotency-Key`。
- 同键同载荷返回同一 Run。
- 同键不同载荷返回 `409 IDEMPOTENCY_KEY_CONFLICT`。
- 恢复 Run 使用租约或 owner token，避免两个工作进程同时执行。
- Tool Call 使用稳定 `tool_call_id` 和参数摘要检测重复执行。

## 10. V1 持久化映射

V1-08 实际使用的 PostgreSQL 表：

```text
agent_runs
agent_events
agent_checkpoints
agent_artifacts
agent_idempotency_keys
```

Workspace 和 Tool Call 先作为 Run/Event 投影，不提前拆成独立表。出现明确的查询和扩展需求后再迁移。

实现补充：

- Event 和 Checkpoint 由 `PostgresEventStore` 持久化。
- Run 快照由 `PostgresRunStore` 保存，并使用版本条件更新。
- 执行租约保存在 `agent_runs` 的 lease 列。
- Artifact 内容保存在独立 `<artifact_root>/<run_id>`，元数据保存在
  `agent_artifacts`；Workspace 销毁不删除 Artifact Root。
- Workspace 通过 `WorkspaceRuntime.attach` 按 WorkspaceRef 恢复内部句柄。
- `agent_idempotency_keys` 保存创建、取消和恢复操作的请求哈希、稳定结果或错误码。

## 11. 数据保留

- 原始 Artifact 与 Event 遵循同一 Run 保留期。
- 日志和 Trace 不额外复制完整任务正文。
- 测试数据使用独立数据库和临时存储。
- V1 不实现自动数据分类和远程审计平台。
