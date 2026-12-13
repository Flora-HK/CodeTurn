# 设计决策

> 本页合并原 ADR，只保留仍影响当前实现和面试叙事的决策。完整历史可从 Git 查看。

## D01：模块化单体与轻量六边形

采用 API → Application → Runtime/Domain → Ports，Adapters 通过 Composition Root 接线。

原因：

- 本地作品集需要清晰边界，但不需要微服务。
- Domain 可以独立测试，不依赖 FastAPI、SQLAlchemy、Docker、httpx 或模型 SDK。
- Runtime 只依赖领域契约和 Port，便于替换 Provider 和测试恢复逻辑。

拒绝方案：微服务、服务总线、完整插件平台和过早拆库。

## D02：Event 是唯一执行事实源

Session、Turn、Tool Trace、Budget、Execution Plan 和 UI 展示均为 Event 投影。

原因：

- 一致恢复需要稳定顺序和可重放事实。
- Step 不需要成为可变实体。
- 同一 Event 可重建执行计划和失败证据。

约束：Event 只追加；Session 内 sequence 单调递增；终态 Turn 不恢复。

## D03：持久 Workspace 与独立 Artifact Root

Project Session 绑定隔离 Git Snapshot，Artifact 独立于 Workspace 生命周期保存。

原因：

- 来源仓库不能被直接修改。
- 后续 Turn 需要复用同一 Workspace。
- 摘要、模型输出、Diff 和测试日志需要在 Workspace 变化后继续可读。

## D04：进程内异步执行与持久 Event SSE

当前 Turn 任务在 FastAPI 进程内调度，Event 持久化后通过 REST/SSE 投影。

原因：

- 本地单操作员场景不需要外部 Queue。
- SSE 可从最后 sequence 重连。
- 恢复依赖持久事实，而不是进程内 Task。

拒绝方案：Temporal、Kubernetes、远程 Worker 和外部 Queue。

## D05：持久审批与安全检查点恢复

Patch 和测试默认 `ASK`。审批与原始 Tool Call、参数 digest 和策略绑定。

原因：

- 模型不能自行授权。
- 批准后只能执行一次。
- 重启后等待状态仍然有效。
- Tool 已开始但结果未知时必须 fail closed。

## D06：Step、预算、证据与恢复

同一 Step 的所有 Event 共享 `step_id`。预算和无进展由 Event 可重建。

关键决策：

- `MODEL_REQUESTED` 持久化成功后才调用模型。
- Provider 重试和中断重发不创建虚假 Step。
- 预算在外部调用前检查。
- Tool 在 `TOOL_STARTED` 时占用调用预算。
- 无进展键包含参数、Workspace generation 和 Observation fingerprint。
- 模型响应可重放；不确定 Tool 不重试。
- `TOOL_FINISHED/FAILED` 单独出现不构成完成证据；只有 `OBSERVATION_RECORDED` 可以满足
  Tool 记录和 Checkpoint 的完成条件。

## D07：模型原始输出使用 Artifact 契约

Provider 原始结构化响应保存为 `MODEL_OUTPUT` Artifact。`MODEL_RESPONDED` 只保存引用和哈希。

恢复规则：

- 校验 Session、Turn、Artifact Kind 和 SHA-256。
- 校验通过后重放文本和 Tool Call 内容块，不重新调用 Provider。
- Artifact 缺失、不可读或哈希不一致时返回 `CHECKPOINT_INVALID`。

这避免在 Event 中复制模型正文，同时保留可重放证据。

## D08：Repository RAG 使用 Workspace 派生缓存

Repository Map、BM25、Dense 和 Rerank 结果不进入执行事实源。

实现：

- SQLite 保存正文索引和向量。
- 模型权重和索引位于 Workspace 外。
- Jina code embedding、multilingual-e5-large 和 BGE Reranker 本地 ONNX 运行。
- 三通道先召回，再由加权 RRF 融合，Rerank 只处理 Top 30。
- 模型或通道失败时允许降级，但必须标记 `degraded=true`。

原因：

- 需要文件/行级引用和无结果防伪。
- 不引入默认向量数据库。
- 索引可删除重建，Event 和 Workspace 仍是恢复依据。

## D09：单 Agent 优先

先保持单 Agent Runtime 为稳定执行内核，再按分层门禁增加编排：

- B02 长期上下文和 B03 注入安全通过后，可进入 T10-A Router 加单 Worker。
- 单 Worker 稳定后，才评估 Java Model Reliability Sidecar。
- B04 失败评测和 B05 性能/观测通过后，才允许并行 Worker。
- 完整多 Agent 自由协作仍不在当前范围。

原因：

- 多 Agent 不能替代单 Agent 的可靠执行能力。
- 作品集需要证明深度，而不是功能数量。
- 分层门禁允许验证最小编排，同时避免在长上下文、注入和并发证据缺失时扩大风险面。

## D10：Provider 原生 Function Calling

模型通过原生 Tool Calling 内容块决定是否调用工具，不再要求模型输出文本 JSON Decision。

实现规则：

- Domain 使用 Provider-neutral 的 `TextBlock` 和 `ToolCallBlock`。
- OpenAI 兼容层发送 `tools`，解析 `message.tool_calls`。
- assistant Tool Call 消息与 Tool Result 消息必须通过 Provider Call ID 配对。
- 一个响应可以有多个调用，默认按模型顺序串行执行副作用。
- 内部 UUID `tool_call_id` 继续绑定 Event、审批和幂等；Provider Call ID 不作为内部主键。
- 原始响应整体进入 `MODEL_OUTPUT` Artifact，恢复时先校验 Artifact 再重放内容块。
- 旧 `codeturn-v1` 文本 Decision 只作为历史 Artifact 兼容格式。
- 纯问候、致谢和确认类消息不暴露 Tool Schema，避免无意义仓库探索。
- 压缩触发必须使用真实 `ModelRequest` 和 Provider 单次可用上下文，不能使用 Turn
  累计输入或只估算 Message/Observation。
- Fallback 成功结果保留主模型失败类别和状态码。

拒绝方案：发送孤立 `role=tool` 文本消息、让模型解析自然语言 Tool 结果，或把 Provider
Call ID 直接用于审批身份。

## D11：Event 驱动的 Context Evidence Ledger

采用：

- Provider 单次窗口和 Turn 累计输入预算分离。
- Working State、Evidence Ledger、Coverage 和 Context Manifest 从 Event/Artifact 重建。
- Context Assembler 用确定性预算选择上下文，并保证当前请求和 Tool Call/Result 批次完整。
- `MODEL_REQUESTED` 记录 Manifest 摘要和 hash，不复制完整 Prompt。
- Summary 逐步降级为可删除、可校验、可重建的缓存。

拒绝方案：

- 用累计输入 Token 判断单次窗口是否即将溢出。
- 让新摘要替换旧摘要并成为唯一调查记忆。
- 在 Tool Call 和 Tool Result 之间裁剪上下文。
- 为上下文处理引入第二 Runtime、多 Agent、LangGraph 或 Temporal。

当前 B02 实施状态：Token + Message 双预算 Planner、Working State v3 Event Anchor、
Evidence Ledger、Coverage、ContextAssembler facade、Canonical Intent 去重、Progress Gate、
Continuity Summary v3、旧 Session Event 重建、5,000 Event 有界分页和一次 Reactive Rebuild。
Summary 语义内容不能生成 Confirmed Decision 或 Active Constraint。

## D12：Tool Result Projection v1

采用：

- Raw Observation/Artifact、EvidenceRecord 和 `model_view` 分离。
- 每个 ToolDefinition 必须提供 `model_view_projector` 和明确预算。
- Context Assembler 只把 `model_view` 作为模型工作载荷，Evidence 负责审计和选择。
- Artifact/Evidence ID 不得替代模型需要的正文、命中预览或失败输出。
- 大结果保留原始 Event/Artifact，模型视图只保存有界预览和 continuation 信息。
- Duplicate Reuse、历史 Event fallback、恢复和压缩都使用同一投影契约。

原因：

- 审计需要稳定引用和指纹，但模型推理需要实际内容。
- 只保留“读取成功”元数据会造成有证据、无信息的假完成。
- 在 Assembler 内按 Tool 名称临时特判会持续遗漏新 Tool。

拒绝方案：仅给 `read_file` 增加 `content`、只发送 Artifact UUID、让模型额外调用
`read_artifact` 才能推理，或绕过 Tool Runtime 直接拼装未验证结果。

## D13：T10 采用证据优先的编排协议

该决策约束后续 Router–Worker 设计，不代表当前已经实现多 Agent。

采用：

- Trigger、人类消息和其他来源先形成持久 AgentTask；重复输入按稳定关联键去重或合并。
- Worker 必须提交结构化 Report，包含状态、改动、测试、Event/Artifact 引用、缺口和限制。
- Router 不得只凭自然语言完成声明推进；Verifier 必须依据真实证据给出通过、补证或阻塞。
- 验证结果与 Task 版本、Workspace generation、策略、权限和审批指纹绑定；任一变化使旧结果失效。
- 长期记忆只接受通过测试、Verifier 或人工确认的结果，使用前按当前权限和上下文重新校验。
- 模型只提出动作，Runtime 按能力白名单执行；不可逆动作必须审批，不确定副作用不得自动重放。
- Router 和 Worker 使用各自最小上下文，完整执行历史留在 Worker Session，Router 通过结构化引用读取。

原因：

- 多 Agent 会放大无证据完成、陈旧审批、历史经验和上下文污染的风险。
- 可恢复 Runtime 必须让每个推进决定都能追溯到真实执行事实。

拒绝方案：

- 由 Router 根据 Worker 文本自述直接标记完成。
- 把模型评分、置信度或历史案例当作执行授权。
- 在 Workspace、权限或 Tool 结果变化后继续复用旧验证。
- 将不确定 Tool 执行自动重放或把未确认经验写入长期记忆。

## D14：B02 采用 Event 投影上的显式长期记忆

B02 采用已确认的 B-B-B-A 组合：四层上下文平面、Event 权威、先做显式 Memory、
后置自动 Recall，以及 Postgres + PostgreSQL FTS 的最小存储。

实现规则：

- Execution Truth、Deterministic Projection、Continuity Cache 和 Long-term Memory 分层。
- Memory 是可撤销、带来源和 revision 的跨 Session 投影，不是第二执行历史。
- B02 只允许显式 Admission/Search/Revoke，HTTP namespace 固定为 `user/local-operator`。
- 临时 Session 指令、凭证样式内容、Assistant 自述和无真实 Event 来源的候选拒绝。
- Memory Record 与 `MEMORY_ADMITTED` / `MEMORY_REVOKED` 在同一短事务写入。
- `SENSITIVE` 默认排除；稳定 Project Identity 前关闭 `project/*`。
- B02 没有独立 verifier authority，因此关闭 `VERIFIED_EVIDENCE` Admission，而不是信任
  调用方自报验证等级。
- B03 通过注入和权限对抗后才能自动 Recall；当前 Memory 不得成为 Policy、Capability 或
  Approval。

成本与取舍：该方案覆盖显式持久化和可审计撤销，但跨 Session 自动召回、向量语义检索和
多操作员 namespace 仍未实现，不能描述成完整记忆平台。

## D15：评测运行域隔离，Harness 只从 Event 派生结果

Eval Harness M1 采用 manifest-backed Case 契约，并先建立运行域隔离：

- `repairpilot_dev`、`repairpilot_test`、`repairpilot_e2e` 和 `repairpilot_eval` 是四个
  独立数据库；测试连接只读取 `CODETURN_TEST_DATABASE_URL`，E2E 只迁移和清理 E2E 域。
- Case 只保存目标、预算、权限、Grader 和 Fixture 引用；Reference Patch 与 Mock Action
  不得进入被测 Agent 的模型上下文。
- Harness 结果、Trace、Workspace Diff 和 Grader Finding 从实际 Session Event、Artifact、
  Workspace 与测试结果派生；Event 仍是唯一执行事实源。
- M0 通过兼容 Loader 暴露既有 20 个 Oracle Replay 任务，不复制第二份任务和补丁。
- Patch Scope、Tool Group、Context 和 Workspace 使用确定性 Grader；LLM Judge 不能决定
  测试、安全、权限或副作用是否正确。

当前只完成 M1 基础切片。30 Case、Fault Injection、Security Suite 和每 Run Eval
数据库/Schema 未实现前，M1 必须保持 `PARTIAL`。

## 回滚原则

- 代码回滚使用 `git revert` 或已确认的路径恢复。
- 不改写 Event 历史来掩盖失败。
- 已发布 Artifact 和 Event 保留用于诊断。
- 架构变更通过新决策补充，不静默改写既有语义。

