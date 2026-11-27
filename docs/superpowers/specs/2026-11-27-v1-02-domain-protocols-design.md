# RepairPilot V1-02 Domain 与协议设计

> 状态：Draft，等待用户评审
> 日期：2026-11-27
> 阶段：V1-02 Domain 与协议
> 实施基线：`v1.01-foundation`

## 1. 目标

V1-02 建立后续 Runtime、Tool Registry、Workspace、Context、Event Store 和
Checkpoint 共同依赖的纯领域契约。

本阶段必须交付：

- 不可变、严格校验的 Run、Action、Event、Workspace、Artifact、Observation、
  Checkpoint、预算和错误模型。
- 显式、可测试的 Run 与 Workspace 状态转换函数。
- `ModelProvider`、`SandboxProvider`、`WorkspaceProvider`、`EventStore`
  四个最小 Port Protocol。
- Action、Event、Checkpoint 的 JSON Schema 快照和序列化往返契约测试。
- Domain 与 Ports 的架构依赖门禁。

V1-02 不执行 I/O，不访问网络、数据库、Docker 或宿主文件系统。

## 2. 上位约束与事实源

本设计是对现有约束的实现级补充，不替代以下文档：

| 文档 | 本设计遵守的约束 |
|---|---|
| `docs/versions/v1/requirements.md` | V1 用户场景、安全、恢复和可观测性目标 |
| `docs/versions/v1/domain-model.md` | Run、Event、Checkpoint、Artifact 的字段和关系 |
| `docs/versions/v1/api-design.md` | 不向 API 暴露内部路径、Prompt 和密钥 |
| `docs/engineering/architecture.md` | 模块依赖方向、四个 Port、领域不执行 I/O |
| `docs/engineering/agent-protocol.md` | 状态机、Action、Event、Checkpoint 和版本语义 |
| `docs/engineering/testing-and-evaluation.md` | Unit、Contract、Schema 和质量门禁 |
| `docs/engineering/reference-learning-and-reuse.md` | 五个参考项目的学习边界和复用等级 |

如本设计与上位文档冲突，以现有版本与工程约束为准；实施前必须更新对应文档或本设计，
不能保留两套相互矛盾的事实。

## 3. 范围与非目标

### 3.1 本阶段范围

- Domain 数据类型、字段边界、枚举和稳定错误码。
- 状态转换、预算消耗和检查点合法性等纯函数。
- 四个 Port 的结构化协议和最小方法集。
- 测试夹具、JSON Schema 快照和架构门禁。

### 3.2 明确不做

- Agent Loop、Action 解析器、Context Builder、Context Compaction 和停止策略。
- Tool Registry、工具实现、权限执行器和审批流程。
- PostgreSQL、SQLAlchemy、Alembic、Repository 或 EventStore Adapter。
- Docker、Subprocess Sandbox、Workspace 创建和清理实现。
- FastAPI Run API、CLI Run 命令、认证、SSE 和浏览器控制台。
- 真实模型调用、OpenAI-compatible Adapter 和评测任务。
- 多 Agent、MCP、Hooks、Skills、流式输出、租约和远程执行。

## 4. 参考项目机制对照

本节只记录概念学习与独立实现方向，不复制第三方源代码。

| 项目 | 吸收的机制 | V1-02 落地方式 |
|---|---|---|
| learn-claude-code | 任务检查点、执行预算、工具权限和可恢复状态 | Run/Event/Checkpoint 分离；转换函数显式校验；权限只保留协议字段 |
| nanobot | Provider、Tool Registry 和 Execution Policy 分层 | ModelProvider 只负责结构化模型调用，不包含工具执行或策略判断 |
| hello-agents | 单步决策、显式停止和 Loop 可观察性 | 一轮模型决策对应可追踪 Action/Step 事件；本阶段只定义契约 |
| all-in-rag | 上下文选择、证据边界和结果裁剪 | Observation 用摘要、结构化数据、Artifact 引用和 `truncated` 表达证据 |
| OpenHands | Workspace、Sandbox、事件流和控制平面边界 | WorkspaceRef 不暴露内部路径；事件记录执行事实；控制面依赖公开投影 |

复用等级为 Level 0 或 Level 1：参考接口、边界和测试思想，领域模型与实现全部独立编写。
不引入第三方 Agent 框架作为底座，不复制 MindBridge、TicketFlow 或本地模板业务代码。

## 5. 方案选择

### 5.1 采用：冻结 Pydantic 模型 + 纯转换函数

- 所有 Domain 模型继承统一严格基类。
- `model_config` 使用 `frozen=True`、`extra="forbid"`。
- 状态转换接收当前快照并返回新快照，不直接修改旧对象。
- Action 使用 `type` 字段作为判别器。
- Event 使用统一容器和按事件类型区分的强类型 payload 判别联合。

这种方式兼顾 Pydantic 2 的 JSON Schema、序列化和运行时校验能力，同时保持 Domain
无 I/O、测试确定、历史对象不可被静默覆盖。

### 5.2 未采用：纯 Dataclass 实体 + Pydantic 边界 DTO

该方案领域层更“纯”，但需要在 Domain、API、Event 和 Checkpoint 之间维护两套模型和
映射，V1 当前没有第二种序列化实现，映射成本高于收益。

### 5.3 未采用：可变领域实体

该方案减少状态转换时的复制，但容易绕过合法状态机，破坏 Event 作为执行事实、
Run 作为投影的边界。本阶段不采用。

## 6. 包与文件职责

建议文件结构：

```text
src/repairpilot/domain/
├── base.py          # 严格冻结基类、UTC 时间验证、JSON 值类型
├── errors.py        # 稳定错误码和领域异常
├── enums.py         # Run、Workspace、Tool、Test、Artifact、Event 枚举
├── budgets.py       # RunBudget、BudgetUsage 和预算消耗校验
├── actions.py       # Action 判别联合
├── model.py         # 模型中立 Message、Request、Response
├── tooling.py       # ToolCall、Observation、CommandResult
├── workspace.py     # WorkspaceSpec、WorkspaceRef 和状态转换
├── artifacts.py     # ArtifactRef
├── events.py        # Event 容器、payload 模型和判别联合
├── run.py           # RunSpec、ApprovalRequest、RunOutcome、AgentRun 和转换函数
└── checkpoint.py    # Checkpoint 和合法性校验

src/repairpilot/ports/
├── model_provider.py
├── sandbox.py
├── workspace.py
└── event_store.py
```

每个文件只承担一个稳定职责。Event payload 与事件容器保持在同一领域模块中，避免
事件类型和 payload 分散后产生类型不一致。

## 7. 公共校验规则

### 7.1 Domain 基类

- 所有模型冻结，禁止字段赋值。
- 未声明字段默认拒绝。
- 字符串不自动截断；超限直接校验失败。
- 时间字段必须带时区；统一规范化为 UTC。
- 所有集合使用不可变 tuple，映射使用只读映射或在边界复制。
- JSON 值只允许 JSON 可表达类型，不接受任意 Python 对象。
- 枚举以枚举成员保存在内存中，以字符串写入 JSON。

### 7.2 ID、时间与版本

- `run_id`、`event_id`、`tool_call_id`、`workspace_id`、`artifact_id`、
  `checkpoint_id` 使用 UUID。
- Domain 工厂不调用 `uuid4()`、`datetime.now()` 或其他隐式 I/O。
- 调用方必须传入 ID、时间和期望版本。
- Action、Event 和 Checkpoint 的 Schema 版本固定为对应协议版本。
- 新增字段默认应为可选字段；删除、重命名或改变语义必须升级版本并提供迁移说明。

### 7.3 字段边界

所有可能包含用户数据、代码或模型输出的字段必须显式限制：

| 字段类别 | 上限 |
|---|---|
| `task` | 8,000 字符 |
| 路径 | 1,024 字符 |
| 工具名、Provider、模型、Profile 名称 | 128 字符 |
| Summary、Reason、Message | 8,000 字符 |
| 单条模型消息或响应文本 | 200,000 字符 |
| 单个结构化 JSON 对象 | 序列化后 64 KiB |
| `test_command` | 1～64 个参数，每个参数 4,096 字符 |
| `allowed_paths` | 最多 1,000 项 |
| Artifact 引用集合 | 最多 256 项 |
| `completed_tool_call_ids` | 最多 10,000 项 |

`artifact_id`、`sha256`、媒体类型和枚举使用格式校验。超限数据必须截断为 Artifact
引用或明确拒绝，不能静默接受无限输入。

## 8. 预算模型

### 8.1 RunBudget

不可变上限：

| 字段 | 类型 | 规则 |
|---|---|---|
| `max_steps` | int | 大于 0 |
| `max_tool_calls` | int | 大于 0 |
| `max_input_tokens` | int | 大于 0 |
| `max_output_tokens` | int | 大于 0 |
| `max_cost_usd` | Decimal | 大于等于 0 |
| `max_wall_time_seconds` | int | 大于 0 |
| `no_progress_limit` | int | 大于 0 |

### 8.2 BudgetUsage

单调递增的消耗快照：

| 字段 | 类型 | 初始值 |
|---|---|---|
| `steps_completed` | int | 0 |
| `tool_calls_completed` | int | 0 |
| `input_tokens` | int | 0 |
| `output_tokens` | int | 0 |
| `cost_usd` | Decimal | 0 |
| `elapsed_seconds` | int | 0 |

`consume_budget(budget, usage, delta)` 返回新的消耗快照。消耗不能减少；任一硬预算
达到或超过上限时抛出稳定错误 `BUDGET_EXHAUSTED`。连续无进展次数不属于资源消耗，
由 `AgentRun.no_progress_streak` 保存；取得进展时清零，无进展时递增。

`AgentRun.current_step`、`tool_call_count` 等公开投影从 `usage` 派生，不维护第二套计数。

## 9. Run 与 Action

### 9.1 RunSpec

创建后不可修改：

- `task`：1～8,000 字符。
- `repo_ref`：受控仓库或 Fixture 标识。
- `base_commit`：可选的固定 Git Commit。
- `test_command`：非空参数 tuple。
- `allowed_paths`：默认为空 tuple，表示 Workspace 默认规则。
- `provider_profile`：配置名称，不包含密钥。

### 9.2 AgentRun

保持 `domain-model.md` 的聚合字段，并增加 `budget_usage`、`no_progress_streak`、
`pending_approval` 和 `outcome`：

- `id`、`status`、`spec`、`budget`、`budget_usage`、`workspace_ref`。
- `last_event_sequence`、`version`、`created_at`、`updated_at`、`completed_at`。
- `failure_code`、`no_progress_streak`、`pending_approval`、`outcome`。

`current_step` 与 `tool_call_count` 作为只读派生投影提供，避免计数漂移。
`pending_approval` 只有在状态为 `WAITING_APPROVAL` 时存在；离开该状态时必须清除。
`failure_code` 与 `completed_at` 只在终态满足各自条件时存在。
`record_progress()` 清零 `no_progress_streak`，`record_no_progress()` 将其加一；
两个函数都递增 Run 版本并更新时间。

### 9.3 RunOutcome

终态结果包含：

- `summary`：受控长度的人类可读摘要。
- `acceptance_kind`：`TESTED` 或 `NON_TEST`。
- `test_status`：`UNKNOWN`、`PASSED` 或 `FAILED`。
- `patch_artifact_id`：可选 Patch 引用。
- `error_code`：失败时的稳定错误码。

`COMPLETED` 只接受 `TESTED + PASSED` 或 `NON_TEST` 的显式结论；`FAILED` 必须有
`error_code`。

### 9.4 Action

Action 是带 `type` 判别器的冻结联合：

- `TOOL_CALL`：`tool_name`、`arguments`、`reason`。
- `REQUEST_APPROVAL`：`tool_name`、`arguments`、`reason`。
- `FINISH`：`summary`、`expected_status="COMPLETED"`。

所有 Action 都含 `schema_version="agent-protocol-v1"`。协议示例省略该字段是为了聚焦
Action 内容，兼容性约束要求实际模型显式携带版本。参数必须是受控 JSON 对象，未知工具
字段不能在 Action 层自动通过。

### 9.5 ApprovalRequest

V1 保留最小审批请求：

- `request_id`
- `tool_call_id`
- `tool_name`
- `arguments_digest`
- `reason`
- `requested_at`

完整审批交互属于 V1.5；V1-02 只定义可进入 `WAITING_APPROVAL` 的快照。

## 10. 状态转换

### 10.1 Run 状态

严格遵循 `agent-protocol.md`：

```text
CREATED -> RUNNING
CREATED -> CANCELLED
RUNNING -> WAITING_APPROVAL
RUNNING -> COMPLETED
RUNNING -> FAILED
RUNNING -> CANCELLED
WAITING_APPROVAL -> RUNNING
WAITING_APPROVAL -> CANCELLED
```

状态转换函数必须：

- 校验调用方提供的 `expected_version`。
- 校验来源状态和目标状态。
- 更新 `updated_at` 并递增 `version`。
- 进入终态时设置 `completed_at`。
- `FAILED` 必须带稳定 `failure_code`。
- `COMPLETED` 必须有测试通过证据或显式非测试验收结论。
- 终止状态不能恢复，也不能再进入 Agent Loop。

### 10.2 Workspace 状态

```text
CREATING -> READY -> STOPPING -> DESTROYED
                    -> FAILED
```

合法转换严格限定为：

```text
CREATING -> READY
READY -> STOPPING
STOPPING -> DESTROYED
STOPPING -> FAILED
```

Run 开始前 Workspace 必须为 `READY`。创建失败不伪造未定义的领域转换，由调用方记录
稳定错误并终止 Run。失败或取消路径同样需要进入 `STOPPING`，清理失败记录 `FAILED`。
现有 `WorkspaceRef` 没有版本字段，因此 Workspace 转换只校验来源与目标状态，不虚构
乐观锁；Run 的版本校验保持不变。

## 11. Event 契约

### 11.1 Event 容器

所有 Event 共享：

- `event_id`
- `run_id`
- `sequence`：同一 Run 从 1 连续递增。
- `type`
- `schema_version="agent-protocol-v1"`
- `created_at`
- `payload`
- `causation_id`
- `correlation_id`

`AgentEvent` 是按 `type` 判别的冻结联合。payload 不接受任意字典，每种事件都有独立
Pydantic 模型；未知字段、缺失字段和事件类型不匹配均在构造阶段失败。

### 11.2 Event payload

| Event type | payload 关键字段 |
|---|---|
| `RUN_CREATED` | `spec`、`budget` |
| `RUN_STARTED` | 空 payload |
| `MODEL_REQUESTED` | `step`、`provider`、`model`、`request_artifact_id` |
| `MODEL_RESPONDED` | `step`、`response_artifact_id`、token 与成本 |
| `ACTION_PARSED` | `step`、`action` |
| `ACTION_REJECTED` | `step`、`error_code`、`message` |
| `POLICY_DECIDED` | `tool_call_id`、`tool_name`、`decision`、`reason_code` |
| `APPROVAL_REQUESTED` | `tool_call_id`、`tool_name`、`arguments_digest`、`reason` |
| `APPROVAL_GRANTED` | `tool_call_id`、`decision_reason` |
| `APPROVAL_DENIED` | `tool_call_id`、`decision_reason` |
| `TOOL_STARTED` | `tool_call_id`、`tool_name`、`arguments_digest` |
| `TOOL_FINISHED` | `tool_call_id`、`tool_name`、`observation`、`duration_ms` |
| `TOOL_FAILED` | `tool_call_id`、`tool_name`、`error_code`、`duration_ms` |
| `OBSERVATION_RECORDED` | `tool_call_id`、`observation` |
| `CONTEXT_COMPACTION_STARTED` | `step`、`reason`、`estimated_input_tokens` |
| `CONTEXT_COMPACTED` | `step`、`summary_artifact_id`、`input_tokens_after` |
| `CHECKPOINT_SAVED` | `checkpoint_id`、`checkpoint_version`、`last_event_sequence` |
| `RUN_RESUMED` | `checkpoint_id`、`previous_sequence` |
| `RUN_COMPLETED` | `summary`、`acceptance_kind`、`test_status`、Patch 引用 |
| `RUN_FAILED` | `error_code`、`summary` |
| `RUN_CANCELLED` | `reason`、`cancelled_by` |

原始大输出、完整模型响应和完整测试日志不进入 Event payload，只保存受控摘要与
Artifact 引用。日志、Trace 和异常不得包含 Token、Authorization、Cookie、完整环境变量
或完整请求正文。

## 12. 领域结果模型

### 12.1 Observation

包含：

- `status`
- `summary`
- `structured_data`
- 受控 `artifact_refs`
- `truncated`
- `error_code`
- `duration_ms`

### 12.2 ArtifactRef

只暴露：

- `artifact_id`
- `run_id`
- `kind`
- `media_type`
- `size_bytes`
- `sha256`
- 不公开的 `storage_ref`
- `created_at`

Domain 按 `domain-model.md` 保存不透明的 `storage_ref`，供 EventStore 或 Artifact
Adapter 恢复内容；它不得进入 API 响应、日志或 Trace。

### 12.3 CommandResult

Sandbox 返回：

- `exit_code`
- `timed_out`
- `duration_ms`
- `stdout_summary`
- `stderr_summary`
- `truncated`
- 可选 stdout/stderr Artifact ID

命令必须以参数 tuple 表示，不接受 Shell 字符串。

### 12.4 ToolCall

Tool Call 的只读投影包含：

- `tool_call_id`
- `tool_name`
- `arguments_digest`
- `status`：`REQUESTED`、`RUNNING`、`SUCCEEDED`、`FAILED` 或 `DENIED`
- `started_at`
- `finished_at`
- `error_code`
- `artifact_ids`

`arguments_digest` 为规范化参数 JSON 的 SHA-256 十六进制值。Tool Call 本阶段不单独
持久化。

### 12.5 WorkspaceRef 与 WorkspaceSpec

WorkspaceRef 包含：

- `workspace_id`
- `kind`：`LOCAL_TEMP` 或 `DOCKER`
- `state`
- `base_commit`
- `created_at`

WorkspaceRef 不包含宿主路径或容器 ID。

Workspace 创建参数包含：

- `repo_ref`
- `base_commit`
- `allowed_paths`

不包含宿主绝对路径、容器 ID、密钥或环境变量快照。

## 13. Checkpoint

Checkpoint 包含：

- `checkpoint_id`
- `run_id`
- `checkpoint_version`
- `version`
- `last_event_sequence`
- `next_step`
- `completed_tool_call_ids`
- `workspace_ref`
- `context_summary_artifact_id`
- `last_test_status`
- `created_at`

`checkpoint_version` 固定为 `checkpoint-v1`。

校验规则：

- `version` 与 `last_event_sequence` 均为正数。
- 只有对应 Event 已记录后才允许创建 Checkpoint。
- Checkpoint 不能包含锁、线程、连接、密钥或无限日志。
- 恢复时验证 Run、Workspace、Schema 版本和最后一步完整性。
- V1-02 只定义模型和合法性函数，不实现持久化、租约或恢复 Adapter。

## 14. 最小 Port Protocol

所有 Port 使用 `typing.Protocol` 定义，不创建抽象基类，不引入具体 Adapter 类型。

### 14.1 ModelProvider

```python
class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResponse: ...
```

`ModelMessage` 包含 `role`、`content` 和可选 `name`。消息角色限定为 `system`、
`user`、`assistant`、`tool`。`ModelRequest` 包含 1～200 条消息、
`max_output_tokens` 和 0～2 的可选 `temperature`。`ModelResponse` 返回文本、
非负 input/output token 用量和可选非负成本。工具 Schema、流式输出、重试和
Provider Registry 延后实现。

### 14.2 WorkspaceProvider

```python
class WorkspaceProvider(Protocol):
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef: ...
    async def destroy(self, workspace: WorkspaceRef) -> None: ...
```

创建和销毁的实现、复制仓库、临时路径和容器 ID 均属于 Adapter。

### 14.3 SandboxProvider

```python
class SandboxProvider(Protocol):
    async def execute(
        self,
        workspace: WorkspaceRef,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult: ...
```

Port 不接受任意 Shell，不定义网络、后台进程、Docker 参数或宿主机秘密。

### 14.4 EventStore

```python
class EventStore(Protocol):
    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None: ...

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]: ...

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None: ...

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None: ...
```

实现必须保证：

- 新事件序号连续，并发追加不能静默覆盖。
- `expected_last_sequence` 不匹配返回稳定并发错误。
- Checkpoint 不会保存到尚未落盘的 `last_event_sequence`。
- 读取事件按序号升序。

V1-02 只定义协议，不规定事务 SQL、数据库表或连接生命周期。

## 15. 错误模型

Domain 错误使用类型和稳定错误码，不依赖自由文本解析控制流。

最低类型：

- `DomainValidationError`
- `InvalidTransition`
- `BudgetExhausted`
- `CheckpointInvalid`
- `EventSequenceConflict`
- `WorkspaceEscape`

稳定错误码：

| 异常类型 | 错误码 |
|---|---|
| `DomainValidationError` | `DOMAIN_VALIDATION_ERROR` |
| `InvalidTransition` | `INVALID_TRANSITION` |
| `BudgetExhausted` | `BUDGET_EXHAUSTED` |
| `CheckpointInvalid` | `CHECKPOINT_INVALID` |
| `EventSequenceConflict` | `EVENT_SEQUENCE_CONFLICT` |
| `WorkspaceEscape` | `WORKSPACE_ESCAPE` |

错误文本用于人阅读，测试和调用方以错误码与异常类型判断行为。

### 15.1 枚举

本阶段固定以下枚举：

- `RunStatus`
- `WorkspaceKind`
- `WorkspaceState`
- `ToolCallStatus`
- `TestStatus`
- `ArtifactKind`
- `EventType`
- `PolicyDecision`：`ALLOW`、`ASK`、`DENY`
- `AcceptanceKind`：`TESTED`、`NON_TEST`
- `MessageRole`：`SYSTEM`、`USER`、`ASSISTANT`、`TOOL`

## 16. 测试策略

### 16.1 Unit

- 冻结模型拒绝赋值和未知字段。
- 预算消耗单调、越界和错误码。
- Run 与 Workspace 的全部合法和非法状态转换。
- Action 判别、字段校验和 JSON 往返。
- Event 每种 type 的 payload 校验。
- Checkpoint 字段和引用约束。
- Domain 工厂不隐式生成 ID 或时间。

### 16.2 Contract

提交以下 JSON Schema 快照：

```text
tests/contract/schemas/action.schema.json
tests/contract/schemas/event.schema.json
tests/contract/schemas/checkpoint.schema.json
```

快照由 Pydantic 生成，不手写第二份 Schema。测试比较规范化 JSON，并验证判别联合和
真实 JSON 示例的序列化往返。

### 16.3 Architecture

新增 import-linter 契约：

- `domain` 不得导入 `ports`、`runtime`、`application`、`api`、`adapters`。
- `ports` 不得导入 `adapters`、`api`、`application`、`runtime`。
- `runtime` 不得导入 FastAPI、SQLAlchemy、SQLModel、Docker、httpx 或 adapters。

现有 Domain 禁止基础设施依赖的契约继续保留。

## 17. 验收清单

- 模型、错误、预算、Action、Event、Checkpoint、Workspace 和 Artifact 契约完整。
- 所有 Domain 模型冻结且拒绝未知字段。
- 状态转换覆盖全部合法与非法路径。
- 四种事件 payload 判别有效，未知事件不能解析。
- Action、Event、Checkpoint Schema 快照通过。
- 四个 Port 只包含本文列出的最小方法。
- `domain`、`ports` 不依赖任何基础设施或上层模块。
- Unit、Contract、Ruff、ty、Pyright、import-linter 和 `git diff --check` 全部通过。
- 不新增数据库、Docker、Agent Loop、Tool Registry 或 API Run 功能。

## 18. 后续开发提示

以下能力已识别但不在 V1-02 实现：

- V1-03：Action 解析、Mock Provider、停止条件与预算消费。
- V1-04：Tool Registry、工具参数 Schema、策略决策和审批执行。
- V1-05：Workspace/Sandbox Adapter、路径校验、命令超时和输出 Artifact。
- V1-06：Context Builder 与显式压缩事件。
- V1-07：PostgreSQL EventStore、Checkpoint 持久化、租约和恢复。
- V1-08：Run API、认证、幂等键和公开投影。
- V1-09：Fixture 仓库、20 个评测任务和基线报告。
- 后续版本：流式模型输出、Provider Registry、MCP、Hooks、Skills、远程 Sandbox、
  并发租约和 SSE。

这些提示不构成提前实现的授权。
