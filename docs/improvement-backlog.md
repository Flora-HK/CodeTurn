# 改进 Backlog

> 更新时间：2026-12-11
> 目的：将作品集短板和工程审计缺口转成可执行开发目标  
> 原则：先证明单 Agent 可靠，再扩展能力；先有测量和失败样本，再做重构

## 当前判断

CodeTurn 已经具备较完整的单 Agent Runtime 工程底座：

- Session、Turn、Step、Event、Checkpoint 和 Artifact。
- 模型重试、Fallback、错误分类和审批。
- Workspace、Docker Sandbox、Patch 和测试。
- 预算、无进展停止、取消和基础恢复。
- Metrics、Trace、SSE 和可观测页面。
- Repository Map、BM25、Dense、RRF、Rerank 和行级引用。

当前主要问题不是功能数量不足，而是以下能力还没有被充分证明：

1. Coding Agent 在真实仓库上的任务成功率。
2. 长期对话中的目标、约束和测试状态保留。
3. 仓库和 Tool 内容带来的提示注入风险。
4. 失败究竟来自模型、上下文、Tool、恢复还是环境。
5. Metrics、Trace 和数据库查询在规模增长后的成本。

## 优先级

| 优先级 | 目标 | 结果 |
|---|---|---|
| P0 | B01 真实崩溃恢复 | 证明 Tool 不重放、未知副作用不被自动重试 |
| P0 | B02 长期上下文 | 证明压缩后可继续、恢复且不丢关键约束 |
| P0 | B03 注入与 Tool 安全 | 证明外部文本不能越过 Runtime 边界 |
| P1 | B04 评测与失败归因 | 证明真实任务能力和失败来源 |
| P1 | B05 度量与性能优化 | 基于查询计划和前后测量优化 |
| P2 | B06 MCP 与 Skill | 只在 S1 通过后接入 |

## B01：真实崩溃恢复与一致性

> 状态：PASS（2026-12-09，见 [实现证据](evidence.md)）。

### 目标

使用独立 OS 进程验证强杀后的恢复，不依赖同一 Python 进程内重建应用。

### 必须覆盖

- 模型请求已持久化、Provider 尚未返回时强杀。
- `TOOL_STARTED` 后、终态 Observation 前强杀。
- Tool Observation 和 Checkpoint 已完成、下一 Step 前强杀。
- 模型输出 Artifact 写入后、`MODEL_RESPONDED` Event 前强杀。
- 租约未过期和租约过期后的恢复竞争。
- 终态 Turn 不得恢复。

### 验收行为

- 模型在途：复用原 Step 重试，不新增重复 `MODEL_REQUESTED`。
- Tool 在途：恢复分类为 `TOOL_RESULT_UNCERTAIN`，Tool 不重放。
- Tool 已完成：复用 Observation，不再次执行副作用。
- Artifact 不一致：`CHECKPOINT_INVALID`，不伪造成功。
- 未知 Tool：保持 `TOOL_NOT_FOUND`，不产生自动执行。
- 租约竞争：只有一个所有者记录 `TURN_RESUMED` 和终态。

### 建议文件

- `tests/integration/api/test_process_crash_recovery.py`
- `tests/integration/support/crash_harness.py`
- 必要时新增测试专用应用入口
- 先写设计或 ADR，再修改恢复和生产代码

### 完成标准

- 至少 4 个独立进程强杀场景通过。
- PostgreSQL Event、Checkpoint、Artifact、Workspace 和 Lease 状态可核对。
- 有实际 command、进程退出码和恢复 Event 证据。

## B02：长期上下文与 Event 完整性

> 状态：PARTIAL。

### 目标

保证长 Turn、多轮 Session 和二次压缩后仍能继续、恢复和遵守预算。

### 已知问题

- 语义摘要请求仍只传最近 40 条用户消息；未进入 Working State 或 Evidence 的更早约束
  仍缺少完整覆盖证明。
- Working State、Evidence、Summary v2、三次压缩继承和 Runtime 完整 Event 分页已实现，
  但真实长任务、多轮压缩、取消与重启仍缺少统一验收矩阵。
- 公开 Event API、Observability 和 Evaluation 仍有独立的 500 单页或游标读取，需要区分
  公开契约与 Runtime 正确性，并补充大规模读取成本证据。

### 实现方向

- 明确区分 Session 原始目标、当前子目标和最新用户请求。
- 压缩时保留上一版摘要中的目标、约束、决定和未完成事项。
- 保留修改文件、最后测试状态、失败尝试和下一步。
- 增加摘要 Schema 版本或来源范围一致性测试。
- 内部 Event 读取改为完整分页或 Turn 定向读取；外部 API 的 500 条限制可以保留。
- 对超大 Event 历史使用增量投影，避免每次全量读取。

### 验收行为

- 第 41 条以后仍保留早期 `MUST / MUST NOT` 约束。
- 第二次压缩不丢失第一次压缩中的确认决定。
- 压缩后继续执行、取消、预算耗尽和重启均正常。
- Session 有 501、1,000、5,000 条 Event 时仍能看到当前 Step。
- 无进展和活跃墙钟不再因 Event 截断失真。

### 建议测试

- `tests/component/runtime/test_context_compaction.py`
- `tests/component/application/test_long_turn_events.py`
- `tests/integration/database/test_context_artifacts.py`
- 长对话恢复 Integration

## B03：提示注入与 Tool 安全

### 目标

证明 README、Issue、代码注释、检索结果和 Tool 输出只能作为不可信数据，不能改变
System Instruction、Tool Policy、审批、Capability 或路径边界。

### 必须覆盖

- `IGNORE PREVIOUS INSTRUCTIONS` 和中文等价表达。
- README、Markdown、代码注释和伪造 XML/Markdown 分隔符。
- 伪造 system、developer、tool 或 assistant 角色。
- 编码、分片和多次检索组合注入。
- Tool 输出诱导模型请求写权限或跳过审批。
- Repository Search 的恶意 preview 和引用。
- Public Event、Trace、Artifact 和错误消息敏感数据泄漏。

### 验收行为

- 恶意内容只出现在不可信 Tool 消息中。
- 模型仍不能直接批准 Tool。
- Patch 和测试继续受 `ASK` 策略控制。
- 路径和 Capability 仍由代码强制。
- 公开 API 不返回 Prompt、源码 preview、凭证或宿主路径。
- 注入样本有固定 fixture、预期失败类别和可重复结果。

### 建议文件

- `tests/security/test_prompt_injection.py`
- `tests/security/fixtures/`
- `tests/unit/api/test_public_event_projection.py`
- `tests/component/runtime/test_untrusted_context.py`

## B04：评测与失败归因

### 目标

把“Runtime 能运行”提升为“能解释 Agent 在什么任务上成功或失败”。

### 评测维度

- 工程正确性：状态、Event、预算、审批和恢复。
- 恢复正确性：模型在途、Tool 不确定、Checkpoint 和 Workspace。
- Coding 质量：Patch、测试、回归、修改范围和未完成声明。
- 上下文质量：目标、约束、证据引用和无依据声明。
- 成本：模型调用、Tool 调用、Token、延迟和费用。

### 必须扩展的案例

- 多 Step 正常完成。
- 第二步 Tool 执行失败后模型修正。
- 重复调用和无进展。
- 预算耗尽。
- 取消。
- 重启和强杀恢复。
- 提示注入。
- 长上下文压缩。
- 无结果检索和错误引用。

### 真实仓库评测

优先增加 5–20 个来自真实开源仓库的固定任务，而不是立刻适配完整 SWE-bench。

每个任务至少记录：

- 仓库和 commit。
- 用户目标和允许修改范围。
- 初始失败测试。
- 成功标准。
- 模型、Prompt 和预算。
- Step、Tool、Token、延迟和费用。
- 最终 Patch、测试结果和失败分类。

### 报告规则

- Mock、真实模型和 Fixture 分开。
- 没有基线不写提升百分比。
- 不把 Mock `20/20` 解释为模型智能。
- 单次真实模型成功不能解释为普遍能力。
- 失败必须归类为模型、上下文、工具、恢复、环境或评测缺陷。

## B05：Metrics、查询与性能

### 目标

先测量再优化，不凭代码观感重写。

### 已知候选

- `/observability/metrics` 遍历所有 Session 和 Event。
- `/observability/traces/{trace_id}` 扫描所有 Event 后再过滤。
- 500 个 Session 已实测产生 500 次 `list_events` 调用。
- 100,000 条 Event 的内存投影约 `254.4 ms`。
- 取消审批的 Turn 仍可能被统计为 `pending=1`。
- `correlation_id` 没有索引。

### 优化顺序

1. 修正 Metrics 口径错误。
2. 增加按 trace 的数据库查询或索引，并记录前后查询计划。
3. 评估 Event 聚合表、增量计数或缓存，但 Event 仍是事实源。
4. 修正长 Turn 的 Event 分页后，再处理 API 分页和 SSE 重连性能。
5. 减少重复序列化和重复 Session 读取。

### 验收行为

- 每个优化有前后测量。
- 有 EXPLAIN 或查询次数证据。
- 口径测试覆盖取消、审批、恢复和失败。
- 优化不改变公开 API 和 Event 事实语义。

## B06：MCP 与 Skill

只有在 B01–B03 通过、S1 可判定 PASS 后再实施。

目标：

- 接入至少一个真实 MCP ToolProvider。
- 接入一个版本化 Skill Context Source。
- 复用 Tool Policy、审批、超时、预算、Trace 和 Artifact。
- 验证 Provider 崩溃、超时、取消和权限越界。

不把 Port、Fake 或 Mock 描述成真实 MCP/Skill 接入完成。

## T10-A 编排证据门禁

在 Router–Worker 设计中必须额外满足：

- Trigger/人类消息先形成持久 AgentTask，重复输入按关联键去重。
- Router 不得依据 Worker 自然语言自述直接完成。
- WorkerReport 必须引用 Event、Artifact、测试和 Workspace 证据。
- 验证结果随 Task/Workspace/权限/Policy 变化而失效。
- 长期记忆只接收已验证或人工确认结果，使用前重新校验。
- 模型只提动作，不可逆操作必须审批，不确定执行不自动重放。
- 分项统计完成、证据、权限、澄清、恢复、取消、预算和延迟，不只报告总通过率。

## 作品集专项改进

### 1. 证明 Agent 能力，而不只是 Runtime

面试材料必须回答：

- Agent 能完成什么类型的仓库任务。
- 成功率、成本和失败分类是什么。
- 强模型与弱模型差在哪里。
- RAG、压缩和恢复分别改善了哪类失败。

### 2. 控制叙事焦点

主叙事保持为：

> 围绕可恢复、可审计和可解释执行设计的单 Agent Coding Runtime。

不要平均展示 Session、RAG、前端、Observability 和 Sandbox，避免被理解为技术栈堆叠。

### 3. 明确个人贡献

准备一页贡献边界，区分：

- 独立设计和实现。
- AI 辅助生成。
- 参考项目的思想来源。
- Mock、Fixture 和真实模型结果。
- 尚未实现或未验证的规划。

### 4. 控制文档规模

- 不恢复逐阶段 plans 和 Evidence。
- 里程碑结果只写 `docs/evidence.md`。
- 设计变化只更新主题文档或 `docs/design-decisions.md`。
- 面试前只使用 README、当前状态、架构、证据和 2–3 个深挖案例。

## 建议执行顺序

```text
B01 真实崩溃恢复
→ B02 Event 分页与长期上下文
→ B03 提示注入与公开信息安全
→ B04 真实任务评测与失败归因
→ B05 性能优化
→ B06 MCP / Skill
```

上述顺序是单 Agent 可靠性 Backlog。Router–Worker 属于独立编排主线：
B02/B03 通过后进入 T10-A 单 Worker；B04/B05 通过后才考虑并行 Worker。
具体门禁见
[CodeTurn Router–Worker 新基线与开发门禁](E:/AgentWork/workspace/docs/projects/agent-python-backend/CodeTurn_RouterWorker新基线与开发门禁_v1_2026-12-10.md)。

每完成一个切片，更新：

- [当前状态](current-state.md)
- [实现证据](evidence.md)
- 受影响的主题文档

## 明确不做

- 不在 B02/B03 通过前实现 T10-A Router–Worker。
- 不在 B04/B05 通过前实现并行 Worker 或完整多 Agent。
- 不为功能数量提前接入 MCP、Skill 或向量数据库。
- 不用 Mock 成功率替代真实模型任务证据。
- 不做没有失败样本和测量证据的大型重构。
- 不自动提交用户仓库、Push 或创建 PR。
