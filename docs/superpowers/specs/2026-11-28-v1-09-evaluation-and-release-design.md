# RepairPilot V1-09 评测与 V1 发布设计

> 状态：Approved
> 日期：2026-11-28
> 阶段：V1-09 评测与 V1 发布
> 实施基线：`v1.08-cli-and-api`

## 1. 目标

V1-09 收束 V1 Core Harness，使项目完成可真实运行、可确定性回归、可对照评测和
可审计发布：

```text
OpenAI-compatible Provider
+ 20 deterministic Python fixtures
+ B0 / B1 / B2 baselines
+ Patch/test evidence
-> JSON + Markdown evaluation report
-> V1 release report
```

阶段完成后应能证明：

- 通过通用 OpenAI-compatible Chat Completions 接口调用真实模型至少完成一个修复任务。
- 20 个确定性任务均有失败测试、验收测试、参考 Patch、路径和预算边界。
- B0、B1、B2 使用相同任务、仓库、预算和模型配置，输出逐任务结果与失败分类。
- Mock 结果完全离线、确定、可重复；真实模型结果单独报告模型、温度、Token、成本和延迟。
- Patch 内容、测试日志和运行摘要均有可追溯引用。
- README、CLI/API 文档、源码阅读指南和评测报告足以复现 V1 结论。

## 2. 非目标

- V1.5 的 SSE、浏览器控制台、人工审批和后台任务。
- V2 的 Provider Registry、Hooks、Skills、MCP、Embedding 和 Rerank。
- V3 的多 Agent、并发评测、远程执行器和 50～100 任务规模。
- 自动创建 PR、自动提交用户仓库或生产部署。
- 在代码中绑定 DeepSeek、OpenAI 或其他特定供应商。
- 将付费模型调用加入普通 Unit/Contract/Component CI。

## 3. 已确认决策

真实 Provider 使用通用 OpenAI-compatible 协议，供应商由配置选择，不在代码中绑定：

```text
REPAIRPILOT_MODEL_BASE_URL
REPAIRPILOT_MODEL_API_KEY
REPAIRPILOT_MODEL_NAME
REPAIRPILOT_MODEL_TEMPERATURE
REPAIRPILOT_MODEL_THINKING
REPAIRPILOT_MODEL_JSON_MODE
REPAIRPILOT_MODEL_TIMEOUT_SECONDS
REPAIRPILOT_MODEL_INPUT_COST_PER_MILLION_USD
REPAIRPILOT_MODEL_OUTPUT_COST_PER_MILLION_USD
```

前三个字段是真实调用必填项；价格字段可选。缺失价格时报告 `cost_usd=null`，不得伪造
成本。API Key 只使用 `SecretStr` 和 `Authorization: Bearer`，不进入日志、Event、报告或
异常。

## 4. 方案选择

### 4.1 Provider

采用现有 `httpx` 直接实现 Chat Completions Adapter：

- `POST <base_url>/chat/completions`。
- 请求使用现有 `ModelRequest.messages`、`temperature` 和 `max_tokens`。
- 可选的 `thinking` 开关用于兼容默认开启思考模式的服务；它与供应商绑定解耦。
- 响应读取 `choices[0].message.content` 与 `usage.prompt_tokens/completion_tokens`。
- 模型名来自配置或响应的 `model` 字段。
- 错误映射到现有 `ModelProvider` 失败路径，不新增供应商 SDK 依赖。

未采用官方 SDK：V1 只需要最小 Chat Completions 契约，直接 `httpx` 更易验证、
避免供应商耦合，也不扩大依赖面。

### 4.2 评测执行

采用独立 `EvaluationRunner`，复用现有 Workspace、Sandbox、Tool Registry 和 AgentLoop：

- 默认 Mock 评测不依赖 PostgreSQL、网络或付费模型。
- 测试命令在真实 Docker Sandbox 中运行。
- B2 使用现有单 Run Loop；B0/B1 是显式对照实现，不修改核心 Loop 语义。
- Evaluation 数据与 Runner 在仓库内版本化；临时 Git 仓库在系统临时目录生成。

未采用仅为评测复制一套 Agent Loop：会导致评测与真实 Runtime 漂移。

## 5. Provider 契约

新增 `OpenAICompatibleProvider`：

```python
class OpenAICompatibleProvider:
    name = "openai-compatible"
    model: str

    async def generate(self, request: ModelRequest) -> ModelResponse: ...
```

请求：

```json
{
  "model": "<configured-model>",
  "messages": [{"role": "system|user|assistant", "content": "..."}],
  "temperature": 0.0,
  "max_tokens": 8000,
  "stream": false
}
```

响应必须包含非空文本内容。Token 用量优先使用 Provider usage；成本由可选单价计算：

```text
cost = input_tokens / 1e6 * input_rate
     + output_tokens / 1e6 * output_rate
```

Adapter 异常消息不包含 API Key、完整请求、完整响应或 Authorization Header。Provider
调用期间不得持有数据库事务。

Composition Root 始终注册 `mock`；配置完整时额外注册 `openai-compatible`。API 与 CLI
只能选择已注册 Profile。

## 6. Patch Artifact

现有 `apply_patch` 成功后，Handler 将实际应用过的 Unified Diff 写入
`ArtifactKind.PATCH`：

- `ApplyPatchResult` 增加可选 `artifact_id`。
- Tool Observation 的 `structured_data` 保存该 Artifact ID。
- Run 完成时，`RUN_COMPLETED` 和 Run Outcome 的 `patch_artifact_id` 指向最后一次成功
  Patch。
- API/CLI 通过现有 Artifact 下载接口导出 Patch。

Artifact 写入失败视为 Tool 执行失败，不宣称 Patch 已可追溯。

## 7. Evaluation 数据模型

每个任务位于：

```text
evaluation/tasks/<task_id>/
├── task.json
├── reference.patch
└── repo/
```

`task.json` 至少包含：

```text
id
category
task
test_command
allowed_paths
budget
mock_actions
single_prompt_action
```

`reference.patch` 不进入模型上下文，只用于 B0 和 Fixture 环境自检。

固定 20 个任务：

| ID | 类别 |
|---|---|
| `null-guard` | 单元逻辑错误 |
| `off-by-one` | 边界条件 |
| `missing-return` | 单元逻辑错误 |
| `exception-fallback` | 异常处理 |
| `empty-input` | 边界条件 |
| `dict-default` | 数据转换 |
| `string-normalization` | 数据转换 |
| `date-boundary` | 边界条件 |
| `validation-contract` | API 行为 |
| `pagination-limit` | API 行为 |
| `api-status-code` | API 行为 |
| `api-json-shape` | API 行为 |
| `parse-integer` | 数据转换 |
| `transform-records` | 数据转换 |
| `stable-dedup` | 单元逻辑错误 |
| `decimal-rounding` | 边界条件 |
| `retry-boundary` | 异常处理 |
| `refactor-behavior` | 简单重构后回归 |
| `multi-file-dependency` | 多文件依赖 |
| `regression-existing-test` | 既有测试回归 |

每个 Fixture 必须在隔离 Git 仓库中满足：

1. 初始测试失败。
2. 参考 Patch 可应用。
3. 应用参考 Patch 后验收测试通过。
4. 未允许路径不被参考 Patch 修改。

## 8. Baseline 语义

### B0：Fixed Oracle

直接应用任务 `reference.patch`，运行测试并生成结果。它验证 Fixture、Docker 和报告管线，
不是智能模型基线；报告明确标记 `oracle=true`。

### B1：Single Prompt

构造一次包含任务与仓库文本快照的 Prompt，调用一次 Provider。响应必须是一个
`TOOL_CALL apply_patch` Action；应用后运行测试。不进行后续模型轮次。

Mock 模式使用任务内固定 `single_prompt_action`；真实模式使用配置 Provider。该基线用于
衡量“不进行多轮反馈”的能力。

### B2：RepairPilot Loop

使用现有 ContextBuilder、Tool Registry、Docker Sandbox、Event 和停止策略。

- Mock 模式使用任务 `mock_actions`。
- 真实模式使用配置 Provider。
- 最多执行任务预算，完成判定继续要求真实测试证据。

## 9. Evaluation Runner

CLI：

```powershell
uv run repairpilot eval --suite v1 --baseline b0 --baseline b1 --baseline b2 --provider-profile mock
uv run repairpilot eval --suite v1 --task null-guard --baseline b2 --provider-profile openai-compatible
```

Runner 输出：

```text
evaluation/reports/v1-<provider>-<timestamp>.json
evaluation/reports/v1-<provider>-<timestamp>.md
```

JSON 是机器事实源，Markdown 是摘要。结果至少包含：

- suite/task/baseline/provider/model/temperature。
- 最终状态、测试通过、Patch 可应用、修改文件正确性。
- 模型调用数、工具调用数、Token 和成本。
- p50/p95 或单任务延迟。
- 失败分类和失败摘要。
- `deterministic`、`oracle` 标记。

默认 CI 只运行 Mock 数据完整性和确定性回归；真实模型评测使用显式环境开关：

```text
REPAIRPILOT_RUN_REAL_MODEL_TESTS=1
```

## 10. 失败分类

评测失败使用固定分类：

```text
MODEL_PLANNING
RETRIEVAL_MISSING
CONTEXT_COMPACTION
TOOL_ARGUMENT
PATCH_INVALID
TEST_UNDERSTANDING
NO_PROGRESS
SANDBOX_ENVIRONMENT
BUDGET_EXHAUSTED
PROVIDER_ERROR
UNKNOWN
```

参考 Patch 或 Fixture 自身失败使用 `FIXTURE_INVALID`，与 Agent 能力失败分开。

## 11. 安全与可观测性

- 所有执行仓库仍限制在可信 Fixture 或 Allowed Workspace Root 内。
- 测试命令继续经过白名单、Docker 禁网和资源限制。
- Provider 只通过 `httpx` 调用已配置 Base URL。
- 报告不保存 API Key、Authorization、完整环境变量或完整 Prompt。
- Run Event 继续保存模型名、Token、成本和 Tool/Artifact 引用。
- 真实模型报告不得声称生产质量、业务收益或普遍可靠性。

## 12. 测试策略

Unit：

- Settings 默认值、缺失配置和 SecretStr 不泄露。
- Provider 请求构造、响应解析、Token 和可选成本计算。
- B0/B1/B2 分类器和失败分类。
- Patch Artifact 关联到 Run Outcome。

Contract：

- OpenAI-compatible 请求/响应映射和错误响应。
- EvaluationTask JSON Schema。
- EvaluationReport JSON Schema。
- 不包含 API Key、Prompt 正文或宿主路径的报告契约。

Component：

- Mock B0/B1/B2 对同一任务运行。
- Provider 超时/非法 JSON/Markdown 输出映射稳定失败。
- Patch Artifact、测试证据和 Run 完成验证闭环。

Integration：

- 20 个 Fixture 的初始失败、参考 Patch 通过和路径约束。
- Mock B2 使用真实 Docker 完成全部 20 个任务。
- 真实 Provider 至少一个显式启用的任务完成修复。
- 现有 PostgreSQL、恢复、API 和 Sandbox 测试无回归。

## 13. 验收

- 通用 OpenAI-compatible Provider 可通过环境配置调用，不绑定供应商。
- Mock 的 20 个任务在相同条件下确定性复现。
- B0/B1/B2 均有逐任务结果、汇总指标和失败分类。
- 真实模型至少完成一个修复任务并记录模型、温度、Token、成本和延迟。
- Patch、测试日志和摘要可追溯；公开报告无敏感信息。
- README、CLI/API、测试和发布报告可复现。
- 完整门禁、真实 PostgreSQL、真实 Docker 和 `git diff --check` 全部通过。
- 阶段结束时更新长期文档，打 `v1.09-v1-release` 标签并停止。

## 14. 已知风险

- OpenAI-compatible 服务对 `max_tokens`、JSON 输出和 usage 字段的实现可能存在差异。
- 真实模型结果具有随机性和供应商漂移；固定 temperature=0 不保证完全确定性。
- Docker 逐任务执行使完整评测耗时较长。
- 成本只有在配置单价时才能计算；缺失时报告为空。
- B0 是环境/上界基线，不能代表智能能力。
