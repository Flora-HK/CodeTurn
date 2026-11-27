# RepairPilot V1-03 Mock Agent Loop 设计

> 状态：Draft，等待用户评审
> 日期：2026-11-27
> 阶段：V1-03 Mock Agent Loop
> 实施基线：`v1.02-domain-protocols`

## 1. 目标

V1-03 建立可离线、确定性运行的单 Agent 执行闭环：

```text
Context
-> Mock Model
-> Action Parse
-> Mock Tool Execution
-> Observation
-> Next Context
-> Stop or Finish
```

阶段完成后，Runtime 应能证明：

- 模型输出只能通过结构化 Action 进入执行链。
- 工具执行结果会影响下一轮上下文。
- 所有状态推进和外部结果写为有序 Event。
- 非法输出、预算耗尽、无进展、工具或模型错误能够稳定停止。
- `FINISH` 只有通过完成验证后才能产生 `COMPLETED`。
- `REQUEST_APPROVAL` 能暂停在 `WAITING_APPROVAL`。

V1-03 不需要真实模型、真实工具、Docker、数据库、API 或人工审批界面。

## 2. 上位约束

本设计遵守以下事实源：

| 文档 | 约束 |
|---|---|
| `docs/versions/v1/requirements.md` | Mock 确定性、结构化 Action、停止条件和可观察性 |
| `docs/versions/v1/domain-model.md` | Run、Event、Observation、Approval 和预算语义 |
| `docs/engineering/agent-protocol.md` | Loop、Action、停止条件、Event 顺序和错误分类 |
| `docs/engineering/architecture.md` | Runtime 只依赖 Domain、Ports 和标准库 |
| `docs/engineering/testing-and-evaluation.md` | Unit 与 Component 测试分层 |
| `docs/superpowers/specs/2026-11-27-v1-02-domain-protocols-design.md` | 冻结领域模型、Event Schema 和四个最小 Port |

如本设计与上位文档冲突，以上位文档为准，并先修正文档再实施。

## 3. 范围与非目标

### 3.1 本阶段范围

- 严格 Action 解析器。
- 确定性的 Scripted Mock Model Provider。
- 最小非压缩 Context Builder。
- 单 Run、单 Agent、串行异步 Agent Loop。
- Step、Tool Call、Token、成本、时间、无进展和完成验证停止条件。
- 通过现有 EventStore Port 追加事件。
- Mock 工具执行函数和完成验证函数的注入边界。
- 测试用内存 EventStore。
- Runtime Unit 与 Component 测试。

### 3.2 明确不做

- Tool Registry、真实工具、工具参数注册和权限策略执行器。
- Workspace、Sandbox、Docker、文件系统和进程执行。
- Context Compaction、摘要、Token 精确估算和检索。
- PostgreSQL、Checkpoint 持久化、租约和中断恢复。
- 真实 OpenAI-compatible Provider。
- Run API、CLI Run 命令、认证、SSE 和审批界面。
- 并发 Run、多 Agent、MCP、Hooks、Skills 和远程执行。

## 4. 参考项目取舍

只学习机制，不复制第三方源代码。

| 项目 | 吸收的机制 | 本项目实现 |
|---|---|---|
| learn-claude-code | 单步 Loop、错误回填边界、预算和停止 | 每轮一个 Action；非法 Action 保守失败 |
| nanobot | Provider 与执行策略分层 | ModelProvider 只生成响应；工具执行通过独立注入函数 |
| hello-agents | ReAct 式单步决策与显式完成 | Observation 驱动下一轮，FINISH 必须独立验证 |
| all-in-rag | 受控上下文与证据裁剪 | Context Builder 只保留任务和最近 Observation 摘要 |
| OpenHands | 事件化执行与控制面边界 | Runtime 写 Event，未来控制面只消费公开投影 |

本阶段为 Level 0 概念学习与 Level 1 接口参考，全部代码独立实现。

## 5. 方案选择

采用 **事件驱动的单 Run 异步 Loop**：

- Runtime 通过现有 `ModelProvider` 和 `EventStore` Port 工作。
- 工具执行、完成验证、时间和 ID 使用注入函数。
- 不新增 Clock、IDGenerator、ToolExecutor 或 CompletionValidator Port。
- 所有外部结果先校验并记录 Event，再推进下一轮。

未采用纯回调状态机，因为它无法形成稳定事件来源。

未采用完整 Runtime Pipeline，因为 Policy Registry、Context Compaction 和多 Provider
路由分别属于 V1-04、V1-06 和后续版本，当前加入会扩大阶段范围。

## 6. 组件与文件职责

```text
src/repairpilot/runtime/
├── action_parser.py   # 严格解析 ModelResponse.content
├── context_builder.py # 构造稳定、有界的 ModelRequest
├── event_journal.py   # 生成 ID/时间/序号并追加 Event
├── stop_policy.py     # 预算、时间和无进展停止判定
├── tooling.py         # ToolExecutionResult、回调类型
└── loop.py            # 单 Run 编排

src/repairpilot/adapters/model/
├── __init__.py
└── mock.py            # 确定性 ScriptedModelProvider
```

测试用内存 EventStore 放在 `tests/component/runtime/`，不进入生产 Adapter。

## 7. 外部接口

### 7.1 ActionParser

```python
class ActionParseError(Exception):
    code = ErrorCode.ACTION_INVALID


class ActionParser:
    def parse(self, response: ModelResponse) -> AgentAction: ...
```

规则：

- 响应 `content` 必须是一个完整 JSON 对象。
- 不接受 Markdown 代码块、前后说明文字、多个 JSON 对象或 JSON 数组。
- 必须通过 `ActionAdapter.validate_json()`。
- `schema_version`、`type`、字段和 JSON 参数边界均严格校验。
- 失败只抛出 `ActionParseError`，不猜测或修补模型输出。

### 7.2 ContextBuilder

```python
class ContextBuilder:
    def build(
        self,
        run: AgentRun,
        observations: tuple[Observation, ...],
        *,
        remaining_output_tokens: int,
    ) -> ModelRequest: ...
```

消息顺序固定为：

1. 系统说明：只输出一个符合 `agent-protocol-v1` 的 JSON Action。
2. 用户任务：`task`、`repo_ref`、`test_command`。
3. Observation 摘要：最近最多 20 条，按产生顺序排列。

上下文总字符数最多 24,000。超过时从最旧 Observation 开始裁剪，并保留任务说明。
Observation 只包含 `status`、`summary`、`structured_data`、`truncated`、`error_code`，
不读取 Artifact 原文。本阶段不估算 Token，不生成压缩摘要。

`ModelRequest.temperature=0.0`，`max_output_tokens` 使用传入的剩余输出预算。

### 7.3 ToolExecutionResult

Runtime 内部只使用冻结的轻量数据对象：

```python
@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    observation: Observation
    made_progress: bool
```

该对象不持久化、不进入公开 Schema。

工具执行函数类型：

```python
ToolExecutor = Callable[[ToolCallAction], Awaitable[ToolExecutionResult]]
```

在 V1-03 中，该函数代表后续 Tool Registry、Policy 和 Tool Execution 的整体边界。
它只由测试或 Mock 提供，不能被模型文本替换或动态导入。

### 7.4 CompletionValidation

```python
@dataclass(frozen=True, slots=True)
class CompletionValidation:
    passed: bool
    summary: str
    acceptance_kind: AcceptanceKind
    test_status: TestStatus
    patch_artifact_id: UUID | None = None


CompletionValidator = Callable[
    [AgentRun, tuple[Observation, ...]],
    Awaitable[CompletionValidation],
]
```

验证函数在 `FINISH` 后被调用。`passed=False` 时 Run 失败，不自动继续下一轮。

### 7.5 ScriptedModelProvider

```python
class ScriptedModelProvider:
    name = "mock"
    model = "scripted"

    def __init__(self, responses: Sequence[ModelResponse]) -> None: ...

    @property
    def requests(self) -> tuple[ModelRequest, ...]: ...

    async def generate(self, request: ModelRequest) -> ModelResponse: ...
```

- 响应按输入顺序返回，每次一个。
- 请求和响应均不修改原始对象。
- 响应耗尽时抛出稳定 `ScriptedResponsesExhausted`。
- 不使用随机数、系统时间、网络或文件。

### 7.6 AgentLoop

```python
class AgentLoop:
    def __init__(
        self,
        *,
        provider: ModelProvider,
        event_store: EventStore,
        tool_executor: ToolExecutor,
        completion_validator: CompletionValidator,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        action_parser: ActionParser | None = None,
        context_builder: ContextBuilder | None = None,
        stop_policy: StopPolicy | None = None,
    ) -> None: ...

    async def run(self, run: AgentRun) -> AgentRun: ...
```

Run 必须为 `CREATED` 且 Workspace 为 `READY`。重复调用已终止 Run 返回稳定错误，
不追加新的模型循环事件。

## 8. EventJournal

EventJournal 负责：

- 使用注入的 `id_factory()` 生成 Event ID。
- 使用注入的 `clock()` 生成 Event 时间。
- 使用本地最后序号计算下一个连续序号。
- 通过 `EventStore.append(event, expected_last_sequence=...)` 追加事件。
- 拒绝未列入 Event 判别联合的 payload。
- 在追加成功后推进本地序号。

EventStore 的“测试用内存实现”必须：

- 校验期望最后序号。
- 不允许重复序号。
- 按追加顺序保存不可变 Event。
- 返回 tuple，不暴露可变内部列表。

EventJournal 不保存完整 Prompt、完整模型响应或无限工具输出。

## 9. 执行流程

### 9.1 启动

```text
验证 Run=CREATED 且 Workspace=READY
-> 追加 RUN_CREATED(sequence=1)
-> 状态转换 RUNNING
-> 追加 RUN_STARTED(sequence=2)
```

### 9.2 每轮

```text
检查时间、Step 和无进展停止条件
-> 构造 Context
-> 追加 MODEL_REQUESTED
-> 调用 Provider
-> 追加 MODEL_RESPONDED
-> 累计 Token、成本和 Step
-> 检查实际资源预算
-> 解析 Action
-> 追加 ACTION_PARSED
-> 分派 Action
```

只有追加成功的事件才能影响后续投影。模型响应解析失败时：

```text
ACTION_REJECTED -> RUN_FAILED(ACTION_INVALID)
```

### 9.3 TOOL_CALL

```text
生成 tool_call_id
-> 计算规范化参数摘要
-> 追加 POLICY_DECIDED(ALLOW)
-> 追加 TOOL_STARTED
-> 调用 ToolExecutor
-> 追加 TOOL_FINISHED 或 TOOL_FAILED
-> 追加 OBSERVATION_RECORDED
-> 更新进展或无进展计数
-> 下一轮
```

V1-03 的 `POLICY_DECIDED(ALLOW)` 只表示注入的 Mock 执行边界已接受该调用，不代表
已经实现真实 Tool Policy。V1-04 将替换该边界并增加参数 Schema 与权限判定。

### 9.4 REQUEST_APPROVAL

```text
生成 tool_call_id 与参数摘要
-> 创建 ApprovalRequest
-> 状态转换 WAITING_APPROVAL
-> 追加 APPROVAL_REQUESTED
-> 返回当前 Run
```

不执行工具，不自动批准，不追加 `APPROVAL_GRANTED` 或 `APPROVAL_DENIED`。

### 9.5 FINISH

```text
调用 CompletionValidator
-> passed=True 且证据合法
   -> 状态转换 COMPLETED
   -> 追加 RUN_COMPLETED
-> passed=False 或验证异常
   -> 状态转换 FAILED
   -> 追加 RUN_FAILED
   -> 返回最终 Run
```

模型文本中的完成声明不能绕过验证函数。

## 10. 停止与错误语义

每轮模型调用前检查：

- 已达到 Step 上限。
- 已超过墙钟时间。
- 无进展次数已达到阈值。
- Run 已处于终态。

模型调用或工具执行后检查：

- Token、成本和实际耗时。
- Tool Call 上限。
- 工具结果是否形成进展。

稳定错误映射：

| 场景 | ErrorCode |
|---|---|
| 非法 Action 或 JSON | `ACTION_INVALID` |
| Provider 异常或 Scripted 响应耗尽 | `MODEL_ERROR` |
| ToolExecutor 异常 | `TOOL_EXECUTION_FAILED` |
| 预算耗尽 | `BUDGET_EXHAUSTED` |
| 连续无进展 | `NO_PROGRESS` |
| FINISH 验证未通过 | `COMPLETION_UNVERIFIED` |
| CompletionValidator 自身异常 | `INTERNAL_ERROR` |

V1-03 增加上述新的 ErrorCode 值，已有枚举值不变。Event Schema 快照必须同步更新。

非法 Action、完成验证失败和不可恢复异常均不自动重试。

## 11. 预算与投影

- Step 在模型响应和 Action 解析完成后计为一次。
- Tool Call 在工具执行开始前计数。
- Token、成本和耗时为累计值。
- 达到任一硬预算后以 `BUDGET_EXHAUSTED` 结束。
- Runtime 返回最终 Run 时必须包含最终 `budget_usage`、`no_progress_streak` 和
  `last_event_sequence`。
- Domain 状态仍只通过 `transition_run()`、`record_progress()` 和
  `record_no_progress()` 修改。
- Event 序号和资源投影由 Runtime 汇总，不引入新的持久化对象。

## 12. 测试策略

### 12.1 Unit

- ActionParser：三种合法 Action、非法 JSON、Markdown、未知字段和版本错误。
- ContextBuilder：顺序稳定、Observation 上限、总长度裁剪和剩余 Token 预算。
- StopPolicy：Step、时间、Token、成本、Tool Call 和无进展边界。
- ScriptedModelProvider：顺序、请求记录和响应耗尽。
- EventJournal：ID、时间、连续序号和存储冲突。

### 12.2 Component

使用内存 EventStore、ScriptedModelProvider、Mock ToolExecutor 和固定 Clock/ID：

1. Tool Call 后 Observation 进入下一轮，最终验证通过。
2. 非法 Action 不执行工具并失败。
3. FINISH 验证失败不产生 COMPLETED。
4. Step、Token、Tool Call 或时间预算耗尽。
5. 连续无进展达到阈值。
6. Model Provider 异常。
7. ToolExecutor 异常。
8. REQUEST_APPROVAL 暂停并返回 WAITING_APPROVAL。

每个成功场景都断言完整 Event 顺序、Sequence、Run 状态和最终预算投影。

### 12.3 Contract

- Event schema 增加 ErrorCode 后重新生成并检查快照。
- Runtime 测试不得访问网络、数据库、Docker 或宿主文件系统。
- Import-linter 继续保证 Runtime 不依赖 API、Application、Adapter 或基础设施。

## 13. 验收清单

- Mock Provider 下可确定性运行 Tool Call -> Observation -> Finish。
- 所有模型动作先解析再执行。
- 非法 Action 绝不进入工具执行。
- FINISH 未验证通过时 Run 不能 COMPLETED。
- REQUEST_APPROVAL 停在 WAITING_APPROVAL。
- Step、Tool Call、Token、成本、时间和无进展停止条件均有测试。
- Event 按序追加且序号连续。
- 新增 ErrorCode 与 Event Schema 快照同步。
- Ruff、ty、Pyright、import-linter 和所有 Unit/Component/Contract 测试通过。
- 不实现 Tool Registry、真实工具、Context Compaction、数据库或 Docker。
- 完成后生成阶段报告、更新进度并打 `v1.03-mock-agent-loop` 标签。

## 14. 后续提示

以下能力只记录，不在 V1-03 实现：

- V1-04：真实 Tool Registry、Schema、Policy 和审批执行。
- V1-05：Workspace/Sandbox 与安全命令执行。
- V1-06：Context Compaction 与 Token 估算。
- V1-07：EventStore/Checkpoint 持久化、租约和恢复。
- V1-08：Run API、CLI、认证和幂等。
- V1-09：真实 Provider、修复任务和评测。

这些提示不构成提前实现授权。
