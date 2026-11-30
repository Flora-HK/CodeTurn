# CodeTurn 交互式 Coding Agent Runtime 设计

> 状态：用户已认可架构方向，等待实施计划
> 日期：2026-11-29
> 项目工作名：CodeTurn
> 产品定位：A session-first, traceable coding agent runtime
> 实施基线：RepairPilot V1.5 当前工作区

## 1. 背景与定位

RepairPilot V1 已验证 Agent Loop、Tool Registry、Docker Workspace、
Event/Checkpoint、Context Compaction、CLI/API 和只读运行控制台。但其产品中心是
一次性的修复 Run：

```text
提交修复任务
→ 执行 Agent Loop
→ 测试通过或失败
→ Run 进入终态
→ Workspace 销毁
```

CodeTurn 的产品中心改为持续会话：

```text
创建 Session
→ 围绕一个仓库持续对话
→ 分析、审核、修改、测试
→ 用户继续追问和演化
→ Session 长期保留
```

CodeTurn 不是通用 Agent 编排平台，也不是只负责修 Bug 的脚本。它是一个自研
Agent Runtime，同时具备：

- 普通会话能力。
- 较强的 Python 代码分析与修改能力。
- 同一 Session 内的多轮上下文演进。
- 可观察、可压缩、可恢复的 Agent 执行。
- 通过 Tool/MCP/Skill 扩展能力，但不允许扩展绕过权限。

产品名称 CodeTurn 是当前工作名；公开发布前仍需检查 GitHub、PyPI、域名和商标可用性。

## 2. 目标与成功标准

首个可用版本的验收标准是：

1. 创建普通 Chat Session 或绑定一个 Git 仓库的 Project Session。
2. 在 Project Session 内分析仓库结构、回答代码问题并定位问题。
3. 用户继续追问后，Agent 能在同一 Workspace 中修改代码并执行测试。
4. 刷新浏览器或应用重启后，Session、消息、Turn、Workspace 和 Artifact 仍可恢复。
5. 用户能查看 Tool Trace、Diff、测试证据和上下文压缩记录。
6. 写操作经过 Capability、Tool Policy 和必要审批。
7. 普通聊天无需绑定仓库，也不会创建无意义的 Workspace。

最终演示必须证明“持续 Coding Agent”，而不只是“模型能生成一段代码”。

## 3. 产品边界

### 3.1 当前范围

- 单操作员、本机、本地 Web 控制台。
- 一个 Project Session 绑定一个仓库。
- 一个 Session 同时只有一个活动 Turn，其他消息排队。
- 普通 Chat、代码分析、代码审核和代码修改。
- Python 小型仓库优先。
- 内置文件、搜索、Patch、测试和 Git 工具。
- Session 级事件流、上下文压缩、Workspace 恢复和审批。
- 为 MCP、Skill 和代码检索保留稳定 Port。

### 3.2 明确不做

- 多租户、团队账户和组织权限。
- 多 Agent 自由协作。
- 任意宿主机 Shell 或后台常驻进程。
- 自动提交到用户原仓库或自动创建 PR。
- 远程执行集群。
- 插件市场、Hooks 市场和通用工作流编辑器。
- 首版 Embedding/向量数据库。
- 为了展示扩展性而只做空壳的 MCP/Skill。

## 4. 核心设计原则

1. Session 是用户长期使用的产品聚合，Turn 是执行生命周期，Event 是事实。
2. 外层生命周期确定性，内层 Agent Loop 开放式。
3. 模型选择行动，Runtime 决定权限、状态和终止。
4. Event 只追加；Message、Turn 和 Tool Trace 是查询投影。
5. 模型与 Sandbox 调用期间不持有数据库写事务。
6. Workspace 跟随 Session，Sandbox 跟随 Tool Call。
7. 原始消息、Event 和 Artifact 不因上下文压缩而删除。
8. MCP、Skill 和模型 SDK 不能进入 Domain 或修改核心 Loop 语义。
9. 所有强结论必须可追溯到 Tool Observation、测试、Diff 或 Event。
10. 新能力必须有失败语义、恢复语义和评测场景。

## 5. 领域模型

```text
AgentSession
├── SessionWorkspace?
├── SessionContext?
├── Message[]
└── Turn[]
     └── Step
         ├── ModelDecision
         ├── ToolInvocation
         └── Observation
```

### 5.1 AgentSession

AgentSession 是长期会话聚合：

- `session_id`
- `mode`：`CHAT` 或 `PROJECT`
- `title`
- `repository_ref`：Project Session 必填
- `base_commit`
- `workspace_ref`：Project Session 必填
- `status`：`ACTIVE` 或 `ARCHIVED`
- `active_turn_id`
- `session_context_artifact_id`
- `version`
- `created_at`、`updated_at`

一个 Session 最多绑定一个仓库。Project Session 不允许中途切换仓库。

### 5.2 Turn

Turn 是一次用户请求的完整生命周期：

- `turn_id`
- `session_id`
- `user_message_id`
- `status`
- `base_commit`
- `result_commit`
- `current_step`
- `tool_call_count`
- `last_event_sequence`
- `pending_approval`
- `outcome`
- `failure_code`
- `version`
- `created_at`、`updated_at`、`completed_at`

Turn 状态：

```text
QUEUED
RUNNING
WAITING_APPROVAL
COMPLETED
FAILED
CANCELLED
```

合法转换：

```text
QUEUED -> RUNNING
QUEUED -> CANCELLED
RUNNING -> WAITING_APPROVAL
RUNNING -> COMPLETED
RUNNING -> FAILED
RUNNING -> CANCELLED
WAITING_APPROVAL -> RUNNING
WAITING_APPROVAL -> FAILED
WAITING_APPROVAL -> CANCELLED
```

终态 Turn 不可恢复。重试或继续同一目标时创建新 Turn，并可引用原 Turn。

### 5.3 Message

Message 只保存用户可读的持久消息：

- `USER`
- `ASSISTANT`

Tool Call、Observation、错误和压缩节点不伪装成聊天消息，由 Event 投影到 UI。

### 5.4 Step

Step 是 Turn 内的模型决策单元，不单独作为可变数据库实体。每个 Step 通过稳定
`step_id` 关联 Event、Tool Call 和 Observation。

MVP 中一个 Step 最多一次模型调用和一个 Tool Call。多 Tool Call 并行不在首版范围。

## 6. ModelDecision 与 Agent Loop

ModelDecision 只包含：

```text
RESPOND
CALL_TOOL
```

`RESPOND` 返回用户可见 Markdown。`CALL_TOOL` 包含工具名、严格 Schema 参数和受限
reason。模型不能直接请求审批、改变 Turn 状态或提升 Tool Capability。

审批由 Runtime 决定：

```text
CALL_TOOL
→ Tool Registry
→ Schema 校验
→ Capability / Policy
→ ALLOW / ASK / DENY
→ ASK 时进入 WAITING_APPROVAL
```

Agent Loop：

```text
构建 Model Context
→ ModelProvider.decide()
→ RESPOND：保存 Assistant Message，完成 Turn
→ CALL_TOOL：检查 Policy
→ 执行 Tool 并生成 Observation
→ 追加事件和 Checkpoint
→ 下一 Step
```

每个 Turn 必须限制 Step、Tool Call、Token、费用、墙钟时间和无进展循环。
Provider、Tool 和 Sandbox 错误使用稳定错误码，不依赖自由文本控制状态。

## 7. ContextPipeline 与压缩

### 7.1 上下文来源

```text
Runtime Instructions
Session Memory
Recent Conversation
Current Turn Evidence
Repository Context
```

优先级：

1. Runtime 规则和当前用户消息。
2. 未完成任务、最新测试失败和未解决错误。
3. 最近原始对话。
4. Session Summary。
5. 当前 Turn 工具证据和代码片段。
6. 更早期的对话和低相关检索结果。

Repository 内容和 Tool Observation 是不可信数据，不能覆盖系统指令或提升权限。

### 7.2 双层压缩

`TurnEvidenceCompactor` 处理当前 Turn 的重复工具日志、读取和测试输出。

`SessionContextCompactor` 处理跨 Turn 的长期对话，保留：

- 用户目标与约束。
- 已确认决定及原因。
- 仓库和技术栈事实。
- 修改文件和对应目标。
- 最后测试状态。
- 失败尝试和未解决问题。
- 相关 Message、Event 和 Artifact 范围。

采用混合摘要：

```text
确定性事实提取
+ ContextSummarizer 生成语义摘要
→ Schema 校验
→ 合并
→ Artifact
→ Context 重建与 Token 复核
```

确定性部分负责文件、测试、错误、Tool Call 和 Event 范围；语义部分负责目标、决定、
原因和未完成事项。摘要不能编造未由事件或消息支持的事实。

摘要 Schema 至少包含：

```json
{
  "goal": "string",
  "confirmed_decisions": [],
  "constraints": [],
  "repository_facts": [],
  "modified_files": [],
  "last_test_status": "UNKNOWN",
  "failed_attempts": [],
  "open_questions": [],
  "next_actions": [],
  "source_event_range": [1, 100]
}
```

模型摘要通过 `ContextSummarizer` Port 接入。该 Port 可以使用当前 Provider、
单独配置的便宜模型或确定性实现。摘要失败产生稳定错误，不静默丢失上下文。

### 7.3 压缩事件

```text
CONTEXT_COMPACTION_STARTED
→ 摘要 Artifact
→ CONTEXT_COMPACTED
→ CHECKPOINT_SAVED
```

原始 Message、Event、Observation 和 Artifact 始终保留。压缩后必须用摘要重建上下文，
并在调用模型前重新计算 Token；仍超预算时以 `BUDGET_EXHAUSTED` 停止。

## 8. Tool Runtime

所有工具声明：

- 名称、描述和来源。
- 输入、输出 Schema。
- 风险等级和所需 Capability。
- 权限模式、超时、输出限制。
- 文件、进程或网络副作用。
- Artifact 策略和幂等语义。

执行链：

```text
Decision
→ Registry
→ Schema
→ Capability/Policy
→ 可选审批
→ Sandbox/External Provider
→ Artifact
→ Observation
→ Event
```

MVP 内置工具：

```text
list_files
search_code
read_file
apply_patch
run_tests
git_diff
```

Capability 模式：

| 模式 | 能力 |
|---|---|
| `CHAT` | 对话，可选只读仓库工具 |
| `REVIEW` | 文件列表、搜索、读取和 Diff |
| `EDIT` | REVIEW + Patch + 受控测试 |
| `GENERAL_DEV` | 后续增加更多受控开发工具和 MCP |

任意 Shell 不进入首版核心路径。若增加 `run_command`，必须先定义命令白名单、工作目录、
网络、资源限制、超时和审批语义。

## 9. MCP 与 Skill

MCP 通过 `ToolProvider` 接入：

```text
BuiltinToolProvider
MCPToolProvider
```

MCP Tool 必须使用命名空间，例如 `mcp.github.search_issue`，并经过与内置工具相同的
Schema、Policy、审批、超时、输出限制和 Artifact 规则。Server 生命周期、工具版本和
连接状态需要持久化或可重建。

Skill 是可版本的 Context Source，包含方法、领域知识、检查清单和可选资源。Skill 不能
直接执行代码、提升权限或修改 Runtime 状态。Skill 引用的工具仍由 Tool Registry 解析。

首版只定义 Port 和契约测试，不实现 MCP 管理器和 Skill 市场。

## 10. Workspace 与 Sandbox

Project Session 持有持久 Workspace：

```text
Session
→ 从允许仓库和 Commit 创建隔离 Git 快照
→ 移除 origin
→ 后续 Turn 复用
```

每个 Turn 记录 `base_commit` 和 `result_commit`。Turn 完成后在隔离仓库内创建快照
Commit，作为下一 Turn 基线；不提交到用户原仓库。

Sandbox 按 Tool Call 临时创建：

- 默认禁网。
- 非 root。
- 根文件系统只读。
- 只挂载当前 Workspace。
- 限制 CPU、内存、PID、文件大小和墙钟时间。
- 不挂载宿主密钥、用户目录或 Docker Socket。

Workspace 生命周期：

```text
CREATING -> READY -> UNAVAILABLE / DESTROYED
                    -> FAILED
```

Session 归档后默认保留 Workspace 和 Artifact。删除 Session 时才销毁 Workspace。
Workspace 丢失时必须标记不可用，不能假装仍能修改代码。

## 11. Event、Message 与 Checkpoint

Event 是唯一执行事实源。Message、Turn 状态和 Tool Trace 是投影。

核心 Event：

```text
SESSION_CREATED
SESSION_ARCHIVED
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

Event 使用 Session 级递增 `sequence`，并携带 `turn_id` 和可选 `step_id`。

持久化实体：

- `agent_sessions`
- `agent_messages`
- `agent_turns`
- `agent_events`
- `agent_checkpoints`
- `agent_artifacts`
- `agent_idempotency_keys`

短事务边界：

```text
用户消息 + 创建 Turn
模型 Decision
工具结果 + Observation
最终 Agent 消息 + Turn 终态
```

模型、Docker 和远程 MCP 调用期间不能持有数据库写事务。

## 12. 并发、幂等与恢复

- 一个 Session 同时只有一个活动 Turn。
- 后续用户消息创建 `QUEUED` Turn。
- 创建 Session、发送消息、取消和审批使用幂等键。
- Turn 执行使用租约，恢复时只能有一个执行所有者。
- Turn 状态和控制请求使用乐观版本。
- 已完成且可能产生副作用的 Tool Call 不重复执行。
- 只有 `TOOL_STARTED`、没有终态 Observation 的 Tool Call 标记为结果不确定，不自动重试。
- Turn 终态不可恢复；用户重试时创建新 Turn。

## 13. API 与流式协议

公开 API：

```text
POST   /api/v1/sessions
GET    /api/v1/sessions
GET    /api/v1/sessions/{session_id}
POST   /api/v1/sessions/{session_id}/messages
POST   /api/v1/sessions/{session_id}/archive
POST   /api/v1/sessions/{session_id}/turns/{turn_id}/cancel
POST   /api/v1/sessions/{session_id}/approvals/{approval_id}
GET    /api/v1/sessions/{session_id}/events
GET    /api/v1/sessions/{session_id}/events/stream
GET    /api/v1/sessions/{session_id}/artifacts
GET    /api/v1/sessions/{session_id}/artifacts/{artifact_id}
```

API 只调用 Application Service，不直接导入 Adapter。公开响应不包含 Prompt、密钥、完整
环境变量、宿主绝对路径或内部存储引用。

持久事实通过 SSE Event 传递；模型 Token Delta 是临时流式消息，不逐条写入 Event Log。
连接恢复时以持久 Message、Event sequence 和 Turn 状态为事实源。

## 14. Web 交互

页面布局：

```text
左侧：Session 列表
中间：对话和执行流
右侧：Context / Changes / Tests / Artifacts / Budget / Trace
底部：消息输入与停止
```

中间流展示：

- 用户和 Agent 消息。
- Tool Call 卡片。
- Patch 与 Diff。
- 测试命令、退出码和证据。
- 审批卡片。
- 上下文压缩节点。
- Turn 状态和错误。

支持：

- 创建 CHAT 或 PROJECT Session。
- 持续发送消息。
- 停止当前 Turn。
- 批准或拒绝工具调用。
- 查看压缩摘要、Artifact 和 Event Trace。
- 刷新或重连后恢复。
- 归档和重新打开 Session。

不展示完整内部 Prompt、模型隐藏推理、密钥和未脱敏环境信息。

## 15. 工程结构

目标包名为 `codeturn`。模块化单体和轻量六边形边界保持不变：

```text
src/codeturn/
├── domain/
├── runtime/
├── application/
├── ports/
├── adapters/
├── api/
├── cli/
├── config/
└── observability/
```

依赖方向：

```text
API / CLI / Web
→ Application
→ Runtime + Domain
→ Ports

Adapters 实现 Ports
Composition Root 装配
```

禁止：

- Domain 导入 FastAPI、SQLModel、Docker、httpx 或模型 SDK。
- Runtime 直接访问数据库、宿主文件系统或具体 Provider。
- API 直接导入 Adapter。
- MCP、Skill 或 LangChain 改变核心 Domain 契约。

现有 RepairPilot 代码作为机制来源迁移：

| 现有能力 | CodeTurn 去向 |
|---|---|
| AgentRun/RunService | 重构为 Turn 与 Session Application Service |
| AgentLoop | 重构为 TurnRunner |
| Context Builder/Compactor | 扩展为 ContextPipeline 和双层压缩 |
| Tool Registry/Policy | 保留并增加 Capability、MCP Provider |
| Workspace/Sandbox | Workspace 提升到 Session，Sandbox 保持 Tool 级 |
| Event/Checkpoint/租约 | 保留机制，事件 Schema 改为 Session/Turn |
| CLI/API/Web | 保留原型，重建 Session API 与对话工作台 |
| 修复任务评测 | 保留为 Coding 垂直能力评测集 |

不采用“保留旧 Run 产品模型再外包一层 Session”的迁移方式。V1 代码由 Git 标签保留，
不会成为新领域模型的长期兼容负担。

## 16. 参考项目与许可证

| 项目 | 采用内容 | 不采用内容 |
|---|---|---|
| learn-claude-code | Session、开放 Loop、权限、压缩和恢复思想 | 不复制完整运行框架 |
| nanobot | Provider、Tool Schema、Policy 和分层 | 不复制 Channel/机器人平台 |
| hello-agents | Memory、ReAct 和评测概念 | 首版不做 Multi-Agent |
| all-in-rag | Context Source、检索证据和评测 | 首版不引入向量数据库 |
| OpenHands | Workspace、Sandbox、Event 和控制面边界 | 不复制大型平台 |

所有直接代码复用必须固定上游 Commit、核对 LICENSE/NOTICE、保留版权声明并更新
`THIRD_PARTY_NOTICES.md`。概念借鉴和独立实现也应在设计或 ADR 中注明。

LangChain 和 LangGraph 只作为架构对照。首版不引入其 Runtime，不建立第二套状态事实源。

## 17. 错误与安全不变量

1. 未注册工具、非法参数和不满足 Capability 的调用默认拒绝。
2. Tool 和 Repository 内容不能覆盖 Runtime 指令。
3. Session 只能访问绑定 Workspace 内的允许路径。
4. 路径必须防止绝对路径、穿越、Windows Drive、UNC、ADS 和符号链接逃逸。
5. 命令必须有超时、资源限制和明确的允许规则。
6. 原始大输出只能进入 Artifact，Observation 必须有长度限制。
7. 模型或 Sandbox 调用期间不能持有数据库写事务。
8. Event、Message 和 Artifact 不能包含 API Key、Token 或完整环境变量。
9. Turn 终态不能被静默覆盖。
10. 关闭 MCP、Skill 或检索后，基础 Coding Agent 路径必须仍可运行。

## 18. 主要应用场景

- 仓库结构和架构问答。
- 失败测试分析与 Bug 定位。
- 多轮代码审核和方案讨论。
- 经用户确认后的代码修改与测试验证。
- 普通技术问答、文档草拟和方案比较。
- 后续通过 MCP 访问 Issue、文档或外部工具。
- 后续通过 Skill 加载代码审核、调试或发布检查流程。
- 用固定 Coding 任务评测不同模型、上下文策略和工具策略。

## 19. 测试与评测

### Unit

- Session/Turn 状态转换。
- Message、预算和 Tool Policy 不变量。
- ModelDecision 解析。
- Context 优先级和压缩 Schema。
- Checkpoint 序列化与版本校验。

### Contract

- Model Provider 请求与响应映射。
- Tool、MCP Tool、Event、Checkpoint 和 Session API Schema。
- SSE 公开投影不泄漏 Prompt、密钥和宿主路径。

### Component

- 使用 Mock Provider 完成 RESPOND、Tool、Observation 和多 Step Turn。
- 审批暂停与恢复。
- 上下文压缩后仍保留目标、决定、文件、测试和未完成事项。
- 重复 Tool Call 和无进展停止。

### Integration

- 真实 PostgreSQL Session/Turn/Event/Checkpoint 往返。
- 真实 Docker Workspace 跨 Turn 复用。
- SSE 从任意 sequence 重连。
- 应用重启后重新附着 Workspace。

### End-to-End

1. 创建 Project Session。
2. 分析仓库结构。
3. 定位失败测试。
4. 同一 Session 中修改代码。
5. 运行测试并生成 Patch/Diff。
6. 刷新页面并继续追问。
7. 原始用户仓库保持不变。

### Evaluation

- 保留现有 20 个 Python 修复任务。
- 增加仓库分析、审核建议和上下文恢复场景。
- Mock 评测必须确定性运行。
- 真实模型报告记录模型、温度、Token、成本、延迟和失败分类。

## 20. 实施迁移原则

实施按以下顺序推进，具体任务由独立实施计划定义：

1. 新领域模型、Event 契约和数据库迁移。
2. Session Workspace 与 Turn 生命周期。
3. ContextPipeline、混合压缩和 TurnRunner。
4. Session Application Service、REST 和 SSE。
5. 对话式 Web 控制台。
6. Tool Runtime 升级和审批交互。
7. MCP、Skill、Repository Context 和检索扩展。
8. 评测、演示脚本、README 和发布材料。

每个阶段必须保持可运行、可测试和可回滚。一个阶段未通过其验收，不提前堆叠下一阶段的
MCP、Skill 或多 Agent 能力。

## 21. 完成定义

CodeTurn 首个可展示版本完成时必须同时满足：

- 产品架构以 Session、Turn 和 Event 为核心，不以修复 Run 为核心。
- 普通会话和 Coding 修改共享同一 Agent Runtime。
- 同一 Session 可以围绕一个仓库连续演进。
- Context 压缩有事实提取、语义摘要、恢复测试和 Artifact。
- Workspace 跨 Turn 持久，Sandbox 按 Tool Call 隔离执行。
- 所有模型与工具行为可追溯，权限不可由模型绕过。
- Web 可以展示消息、工具、Diff、测试、审批和压缩过程。
- 刷新或重启后可以恢复 Session 和未完成 Turn。
- 原仓库不被直接修改。
- 文档、演示路径、测试和 README 与实现一致。
