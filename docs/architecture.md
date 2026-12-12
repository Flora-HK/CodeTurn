# CodeTurn 架构

> 状态：当前实现基线  
> 定位：可运行、可恢复、可审计的本地单 Agent Coding Runtime，不是生产平台

## 系统边界

CodeTurn 使用模块化单体和轻量六边形边界：

```text
API / CLI / Web
→ Application
→ Runtime + Domain
→ Ports
← Adapters / Composition Root
```

主要模块：

- `domain`：Session、Turn、Event、Checkpoint、Context、Memory、Workspace、Tool 和 Recovery 契约。
- `runtime`：TurnRunner、ContextAssembler、ContextPlanner、ToolRuntime 和上下文压缩。
- `application`：SessionService、MemoryService、排队、审批、取消、恢复和只读投影。
- `ports`：Model Provider、Artifact、Checkpoint、Lease、Sandbox、Search、Summary 和 Memory。
- `adapters`：PostgreSQL、Git Workspace、Docker、模型、文件工具和 Repository RAG。
- `api`：Session REST、Event SSE、Memory、Artifact、Workspace 和 Observability。
- `web`：会话工作台、审批、证据、Trace、预算和运行观测。

## 核心调用链

```text
HTTP / SSE
→ SessionService
→ TurnRunner
→ Context Assembler
→ ModelProvider
→ ToolRuntime
→ Workspace / Docker / Repository Search
→ Artifact
→ Event / Checkpoint / Projection
```

一个 Turn 在预算内可执行多个 Model–Tool Step。模型通过 Provider 原生
`TextBlock / ToolCallBlock` 响应一个或多个调用；Runtime 负责 Schema、权限、审批和执行，
模型不能直接修改状态、提升权限或批准工具。

实际模型请求先由 ContextAssembler facade 从 Event/Artifact 派生 Working State、Evidence
Ledger、Coverage 和候选 Context Units。ContextPlanner 在 Provider 的
`usable_context_tokens` 内按 Token 与 Message 双预算选择 protected/required/optional
候选；Assembler 负责 Projection 与 Rendering，并始终把当前 Turn 的用户请求作为最后一条
消息保留。当前没有独立的 public `context_projector` / `context_renderer` 模块，两者仍是
Facade 内的确定性职责。

Tool Runtime 在校验结果后同时产生 Evidence 和 `model_view`。Evidence 保存调查 provenance，
`model_view` 保存模型实际可读的有界正文、搜索预览、测试输出或 diff 预览；Artifact 是
原始大结果的可恢复引用，不能单独作为模型 Tool Result。

## 核心不变量

1. Session 是长期聚合，Turn 是一次用户请求的执行生命周期。
2. 一个 Session 同时只有一个活动 Turn，其余 Turn 按 FIFO 排队。
3. Project Session 固定绑定仓库和持久隔离 Workspace。
4. Workspace 跟随 Session，Sandbox 跟随 Tool Call。
5. Event 只追加，Session 内 sequence 单调递增；Message、Turn 和 Trace 是投影。
6. 模型、Docker 和远程 Provider 调用期间不持有数据库写事务。
7. 未注册工具、非法参数、越权 Capability 和路径逃逸默认拒绝。
8. 终态 Turn 不可恢复；重试必须创建新 Turn。
9. 原始 Message、Event 和 Artifact 不因上下文压缩删除。
10. 模型不能提升权限或绕过 Runtime 审批。
11. Repository 内容和 Tool 输出始终是非可信证据。
12. Summary 是可重建缓存，不是第二执行事实源。
13. Context 裁剪不得把累计输入 Token 当作单次上下文窗口。
14. Long-term Memory 是跨 Session 投影，不是 Event/Session 的第二执行历史。
15. Memory 只能作为显式查询数据使用；B03 通过前不得自动注入 Model Request。

## 持久化模型

| 实体 | 职责 |
|---|---|
| `agent_sessions` | 会话、仓库绑定、Workspace 和事件水位 |
| `agent_turns` | Turn 状态、预算、Checkpoint 指针和租约 |
| `agent_messages` | 用户与 Assistant 可见消息投影 |
| `agent_events` | 唯一执行事实源，保存顺序、Step 和 trace |
| `agent_checkpoints` | Event 水位、Step 边界和恢复引用 |
| `agent_artifacts` | 模型原始输出、摘要、Diff、测试日志和检索证据 |
| `agent_memories` | 显式准入 Memory 的当前状态、来源、有效性和敏感性 |
| `agent_memory_revisions` | Memory 内容 revision 历史 |
| `agent_memory_sources` | Event/Artifact 来源与来源 hash |

`agent_events` 使用 `(session_id, sequence)` 唯一约束。Event、Turn 和 Session 的写入由
期望 sequence 控制并发。

Runtime、恢复和执行投影按 `after_sequence` 以最多 1,000 条一批读取完整 Event 链；
Repository 必须返回递增 sequence，否则读取失败。公开 Event API 仍使用自己的游标分页。

## 事务与外部调用

- Session 创建和初始 Event。
- 用户 Message、QUEUED Turn 和初始 Event。
- Event 与 Message/Turn/Session 投影。
- 审批决定、Observation、Checkpoint 和终态收口。
- Memory Record、Revision、Source 与 `MEMORY_ADMITTED` / `MEMORY_REVOKED` Event。

模型、Docker 和远程 Tool 调用发生在事务之间。恢复依赖 Event、Checkpoint、Artifact、
Workspace 和租约，不依赖进程内任务对象。

## Context 与 Memory 平面

```text
Event / Artifact
→ deterministic Working State / Evidence / Candidates
→ ContextPlanner
→ ModelRequest + Context Manifest

Memory API
→ MemoryPolicy
→ Memory Record + source refs
→ audit Event in the same short transaction
→ explicit Memory search only
```

- `continuity-summary-v3` 是 Session 内可删除、可校验、可重建的缓存。
- Semantic Notes 不得生成 Confirmed Decision 或 Active Constraint。
- Memory 默认 namespace 为单操作员 `user/local-operator`；稳定 Project Identity 前关闭
  `project/*`。
- 来源 Event 必须真实存在；Assistant 自述不能成为 Memory evidence。
- B02 不启用自动 Memory Recall。Memory body 是 untrusted data，不能成为 System Policy、
  Tool Policy、Capability 或 Approval。

## Workspace 与 Sandbox

```text
来源仓库
→ 隔离 Git Snapshot
→ Session 持久 Workspace
→ Tool Call 临时 Sandbox
```

- 来源仓库不被直接修改。
- 持久 Workspace 跨 Turn 复用，结束时形成隔离快照 Commit。
- `WorkspaceRef` 同时记录来源 `base_commit`、当前隔离仓库 `head_commit` 和单调递增
  `generation`；Turn 完成时以 CAS 更新 Session Workspace HEAD。
- 恢复/续跑只接受记录的 `head_commit`；旧版本没有 `head_commit` 的记录在确认当前 HEAD
  从 `base_commit` 可达后迁移一次，不能接受无记录的漂移或无关提交。
- Workspace attach/校验失败必须把排队 Turn 转为 `WORKSPACE_UNAVAILABLE`，不能留下永久
  `QUEUED` 或未处理后台异常。
- Docker Sandbox 默认无网络、非 root、只读根文件系统，并限制 CPU、内存、PID、文件大小、
  打开文件数和墙钟时间。

本机开发默认布局：

```text
E:\Projects                         # Allowed Workspace Root
E:\Projects\codeturn-testbed        # 固定测试来源仓库
E:\Projects\codeturn-artifacts\dev  # 开发 Workspace / Artifact
E:\Projects\codeturn-artifacts\e2e  # E2E Workspace / Artifact
```

Workspace Root 与 Artifact Root 必须分开；两者都不能被当作 Source Repository 写回。

安全细节见 [安全和工具](security-and-tools.md)。

## Repository RAG

Repository Map、Chunk、BM25、Dense 向量和 Rerank 结果是 Workspace 的派生缓存，不是执行
事实源。正文索引保存在 Workspace 外的 SQLite，检索事件和证据 Artifact 进入主 Event 链。

当前链路：

```text
Workspace Scan
→ Structured Chunk
→ BM25 + Code Dense + Multilingual Dense
→ RRF
→ BGE Rerank
→ File/Line Citation
→ search_repository Tool Observation
```

## T10 编排证据约束（计划）

以下约束针对后续 Router–Worker，不属于当前已实现能力：

```text
Trigger / Human / External Source
→ Persistent AgentTask
→ Assignment
→ Worker Session / Workspace
→ Structured WorkerReport
→ Verifier
→ Router decision
→ serial integration
```

- 外部输入先持久化为 AgentTask，并按稳定关联键去重，不直接并发创建 Worker。
- WorkerReport 必须引用真实 Event、Artifact、测试和 Workspace 状态，不能只有自然语言完成声明。
- Router 只能依据 Verifier 结果推进；证据不足时补证、阻塞或失败。
- 验证结果绑定 Task 版本、Workspace generation、权限、Policy 和审批摘要；任一变化后重新校验。
- Router 只持有任务摘要和 Report 引用，Worker 只获取当前 Assignment 所需上下文。
- 长期记忆只接受测试、Verifier 或人工确认后的结果，使用前重新校验有效性。
- 模型只提出动作，Runtime 强制 Tool 白名单和审批；不确定副作用不自动重放。

## 不采用的架构

- 不引入 LangGraph、Temporal、Kubernetes 或第二套 Runtime。
- Router–Worker 采用分层门禁：B02/B03 通过后进入 T10-A 单 Worker；
  B04/B05 通过后才考虑并行 Worker。S1 剩余项仍是可靠性证据要求，但不再把
  “完整 S1 PASS”作为 T10-A 设计的绝对前置条件。
- 不把 MCP、Skill、Port 或 Mock 描述成真实接入完成。
- 不为普通内部类增加抽象基类或通用插件平台。

