# RepairPilot V1-06 Context Compaction 设计

> 状态：已确认，实施计划已编写
> 日期：2026-11-27
> 阶段：V1-06 Context Compaction
> 实施基线：`v1.05-workspace-sandbox`

## 1. 目标

V1-06 为单 Run Agent Loop 增加确定性的输入 Token 估算与显式上下文压缩：

```text
Tool Observation
-> bounded Context Candidate
-> deterministic Token Estimate
-> Structured Summary
-> CONTEXT_COMPACTION_STARTED
-> summary Artifact
-> CONTEXT_COMPACTED
-> rebuilt Context
```

阶段完成后应能证明：

- 模型请求前按 Run 的输入 Token 预算判断是否需要压缩。
- 压缩不静默丢弃任务、测试结果、工具调用关系、错误和修改文件等恢复信息。
- 压缩产生新的摘要与两个显式 Event，不覆盖原始 Observation 或 Artifact。
- 压缩后能用摘要与少量最近结果重建有效上下文。
- 摘要完全确定，不增加模型调用，不读取 `.env` 或任何 API Key。
- 压缩失败或压缩后仍超预算时，以稳定错误停止，不发起超预算模型请求。

V1-06 不实现模型生成摘要、Embedding、向量检索、EventStore/Checkpoint 持久化、
Run API、真实 Provider 调用或 V1.5 控制面。

## 2. 上位约束

本设计遵守：

- `docs/engineering/agent-protocol.md` 的第 5、6、8、9 节。
- `docs/engineering/architecture.md` 的 Runtime 无基础设施依赖约束。
- `docs/versions/v1/requirements.md` 的 FR-08 和非功能可观测性要求。
- `docs/engineering/testing-and-evaluation.md` 的确定性 Unit/Component 分层。
- `docs/superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md` 的现有
  ContextBuilder、EventJournal 和 Finish 验证语义。

如实现需要改变本文接口、事件字段或压缩语义，先更新设计并重新评审。

## 3. 方案选择

采用 **确定性结构化摘要**：

- 直接从 `AgentRun`、已校验工具结果和上一版摘要中提取恢复所需字段。
- 不调用 `ModelProvider`，不增加模型 Token、成本或网络依赖。
- 输出受长度限制的规范化 JSON 文本，并保存为 `ArtifactKind.SUMMARY`。
- 同一输入、配置和顺序产生完全相同的摘要。

未采用模型生成摘要：会增加额外模型预算、超时、错误和摘要提示注入边界，且当前阶段
没有真实 Provider 验收。

未采用仅截断旧 Observation：会静默丢失测试证据、工具对应关系和失败策略，违反
Agent Protocol。

## 4. 组件与职责

```text
src/repairpilot/runtime/
├── context_models.py      # ContextToolRecord、ContextSummary、CompactionResult
├── token_estimator.py     # 确定性、保守的输入 Token 估算
├── context_compactor.py   # 结构化摘要与恢复信息保留
├── context_builder.py     # 用 Summary + 最近记录构造 ModelRequest
├── context_policy.py      # 触发阈值、保留数量和重复结果策略
└── loop.py                # 压缩编排、Artifact 写入和 Event 顺序
```

`ContextBuilder` 继续只负责确定性消息构造；Token 估算、压缩判断和摘要生成分别位于
独立纯运行时模块。Runtime 不导入 Adapter、FastAPI、数据库或 Docker。

## 5. 运行时数据契约

```python
@dataclass(frozen=True, slots=True)
class ContextToolRecord:
    tool_call_id: UUID
    tool_name: str
    arguments_digest: str
    observation: Observation


@dataclass(frozen=True, slots=True)
class ContextSummary:
    text: str
    source_observation_count: int
    estimated_input_tokens: int


@dataclass(frozen=True, slots=True)
class CompactionDraft:
    summary: ContextSummary


@dataclass(frozen=True, slots=True)
class CompactionResult:
    summary: ContextSummary
    summary_artifact_id: UUID
```

`ContextToolRecord` 补齐当前仅有 `Observation` 时缺失的工具名和调用 ID，用于保持
Tool Call 与结果对应关系。它不是公开持久化 Schema。

## 6. Token 估算

采用保守的确定性估算，不声称匹配某个供应商 tokenizer：

- ASCII 字符按每 4 字符约 1 token。
- 非 ASCII 字符按每字符约 1 token，避免明显低估中文。
- 每条 Message 固定加入 4 token 结构开销。
- 最终使用整数向上取整。

接口：

```python
class TokenEstimator:
    def estimate_request(self, request: ModelRequest) -> int: ...

    def estimate_text(self, text: str) -> int: ...
```

估算结果用于请求前预算保护；模型返回的实际 `input_tokens` 仍按现有预算逻辑累计，
真实用量超限继续由 StopPolicy 处理。

## 7. 压缩策略

`ContextCompactionPolicy` 使用冻结配置：

- 最大摘要字符数：8,000。
- 最近保留工具记录数：6。
- 触发比例：剩余输入预算的 80%。
- 单次可压缩最少旧记录数：2。
- 连续重复 Observation Summary 阈值：3。

满足任一条件时触发：

1. 候选请求估算 Token 达到剩余输入预算的 80%。
2. 工具记录累计估算 Token 超过剩余输入预算的 40%。
3. 最近连续 3 条 Observation 的 status、summary 和 structured_data 相同。
4. 可压缩旧记录数量达到阈值且新记录将超过最近保留上限。

若剩余输入预算小于系统说明和任务本身的估算成本，直接以
`BUDGET_EXHAUSTED` 失败，不创建空压缩。

压缩只处理可被最近记录替代的旧 Observation。任务、测试命令和验收目标每次都从
`AgentRun` 重新加入，不依赖摘要转述。

## 8. 摘要内容

摘要使用稳定键排序的 JSON 文本，至少包含：

- `task`、`repo_ref`、`test_command`。
- 当前 Run 状态、Step、Tool Call 数和剩余预算。
- 已观察工具调用数、成功/失败/拒绝计数。
- 最后一次 `run_tests` 的 exit code、passed/failed 数、timeout 与 Artifact IDs。
- `run_tests` Observation 中受控长度的最后失败/断言摘录。
- 已修改文件路径与 Patch SHA-256。
- 最近的稳定错误码及对应工具名。
- 已尝试但失败的测试目标或修复操作的可识别摘要。
- 上一版摘要（最多保留受控长度）。
- 基于当前证据的确定性 `next_hint`。

禁止内容：

- API Key、Authorization、Cookie、完整环境变量或 `.env` 内容。
- Workspace/宿主绝对路径。
- 完整命令输出、完整 Prompt、完整模型响应或无限 Artifact 正文。
- 无法由 Observation 证据支持的“已完成”声明。

若需求文档要求但没有现有结构化事实（例如明确的用户计划），摘要写明信息不可用，
不得编造。

## 9. ContextBuilder 与 Loop

`ContextBuilder.build` 接收：

```python
summary: ContextSummary | None
records: tuple[ContextToolRecord, ...]
remaining_output_tokens: int
```

消息顺序保持稳定：

1. 系统 Action 约束。
2. 任务、仓库和测试命令。
3. 当前结构化摘要（如有）。
4. 最近工具结果（按原产生顺序）。

Loop 每轮顺序：

```text
构造候选 Context
-> 估算输入 Tokens
-> 超阈值时压缩
-> 追加 CONTEXT_COMPACTION_STARTED
-> 写 SUMMARY Artifact
-> 追加 CONTEXT_COMPACTED
-> 用摘要重建 Context
-> 检查输入预算
-> 追加 MODEL_REQUESTED
-> 调用 Provider
```

`CONTEXT_COMPACTION_STARTED` 在摘要生成和 Artifact 写入前追加，以记录尝试；
Artifact 或摘要失败时 Run 以稳定 `CONTEXT_COMPACTION_FAILED` 结束。

未注入 `SummaryWriter` 的旧构造仍可用于不触发压缩的测试；一旦策略决定压缩，
Loop 必须在 Provider 调用前以 `CONTEXT_COMPACTION_FAILED` 失败。

## 10. 摘要 Artifact 写入边界

Runtime 不导入 `LocalArtifactWriter`。Loop 注入摘要写入函数：

```python
SummaryWriter = Callable[[AgentRun, str], Awaitable[UUID]]
```

可信 Application/测试构造层负责把写入函数绑定到 V1-05 的 Artifact Adapter：

- `kind=ArtifactKind.SUMMARY`
- `media_type="application/json"`
- `run_id=AgentRun.id`
- 返回 `artifact_id`

默认未注入时使用测试内存实现；生产接线不得让模型参数控制 Writer。

## 11. Event 与预算

使用已有 Event：

```text
CONTEXT_COMPACTION_STARTED
CONTEXT_COMPACTED
```

- STARTED 记录 step、稳定 trigger reason 和估算输入 Tokens。
- COMPACTED 记录 step、summary Artifact ID 和压缩后估算 Tokens。
- 两个 Event 均进入现有 EventJournal 连续序号。
- 不新增 Event 类型；Event Schema 仅在字段不足时显式升级。
- Token、成本和工具调用预算继续由现有 StopPolicy 与 BudgetUsage 管理。

## 12. 错误语义

新增稳定错误：

| 场景 | ErrorCode |
|---|---|
| 摘要生成或 Artifact 写入失败 | `CONTEXT_COMPACTION_FAILED` |
| 压缩后仍超过输入预算 | `BUDGET_EXHAUSTED` |
| 配置非法或摘要字段越界 | `CONTEXT_COMPACTION_FAILED` |

错误消息不包含摘要正文、密钥或宿主路径。

## 13. 测试策略

Unit：

- TokenEstimator 对 ASCII、中文、空文本和消息开销的确定性边界。
- 四类触发条件分别命中，未达到阈值时不压缩。
- 摘要包含任务、测试证据、修改文件、错误、Artifact 和工具调用对应关系。
- 摘要不包含密钥、完整环境变量、完整输出或宿主路径。
- 重复摘要截断、上一版摘要合并和最大长度。
- 不支持的字段不产生虚构事实。

Component：

- 大量 Observation 触发一次显式压缩并继续完成 Loop。
- 压缩后请求只包含摘要与最近记录。
- `CONTEXT_COMPACTION_STARTED -> CONTEXT_COMPACTED` 顺序与序号正确。
- 摘要 Writer 失败映射为稳定失败。
- 压缩后仍超预算不调用 Provider。
- 未触发压缩时 Provider 调用次数与 V1-05 行为无变化。

恢复信息测试：

- 只使用压缩结果重建上下文，仍包含任务、验收命令、最后测试状态、失败断言摘要、
  修改文件、未解决错误和下一步。
- 最近 Tool Call 与 Observation 的调用 ID/tool name 保持对应。

## 14. 验收

- 不调用额外模型即可确定性地压缩上下文。
- 压缩产生新摘要 Artifact 和两个显式 Event。
- 原始 Observation 和 Event 不被覆盖。
- 压缩后上下文满足保守 Token 预算，并保留恢复所需信息。
- 不读取 `.env`、DeepSeek Key 或任何宿主密钥。
- Unit、Contract、Component、现有 Docker Integration、Ruff、ty、Pyright、
  import-linter 与 `git diff --check` 全部通过。
- README、progress、roadmap、agent-protocol、testing-and-evaluation 和阶段报告同步。

## 15. 已知风险

- 字符级 Token 估算不是供应商精确 tokenizer；实现选择偏保守，并通过实际用量继续
  执行硬预算。
- 确定性摘要只保留结构化事实，不能理解自由文本中的隐含计划。
- 摘要 Artifact 当前仍依赖本地临时 Writer；跨进程恢复将在 V1-07 接入持久化。
