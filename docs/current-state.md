# 当前状态

> 更新时间：2026-12-13
>
> 状态：单 Agent Runtime P0 本地基线
> 结论：T01–T05 与 B02 Context / 显式 Memory 基础能力可运行；B03-R1 确定性安全门禁已在
> Linux CI `PASS`，自动 Memory Recall 与 B03-R2 Live Gate 尚未实现；S1 整体仍为 PARTIAL；
> Eval Harness M1 已启动但未完成。

## 已实现

- Session、Turn、Message、Event、Checkpoint 和 Artifact 持久模型。
- CHAT 与 PROJECT Session。
- FIFO 队列、单活动 Turn、取消、审批和归档。
- 多 Step Model–Tool Loop，受 Step、Tool、费用、墙钟和无进展预算约束。
- OpenAI 兼容 Provider 原生 Function Calling、多 Tool Call 和旧 Decision Artifact 兼容。
- 纯问候不暴露仓库工具；压缩按实际请求与 Provider 单次可用上下文触发。
- 隔离 Git Workspace 和跨 Turn 复用。
- Docker Sandbox、Patch、测试、Diff 和 Tool Trace。
- 持久审批、拒绝、取消和批准后单次执行。
- Event REST、SSE 续传和公开投影。
- 模型重试、错误分类、Fallback、Token、成本和延迟指标。
- `X-Trace-ID`、Event 派生 Metrics 和 Trace 查询。
- MODEL_OUTPUT Artifact、哈希校验和无 Provider 模型重放。
- 独立 OS 进程强杀后的模型、Tool、Artifact、Workspace 和 Lease 恢复矩阵。
- Session 摘要与 Turn 证据双层压缩。
- Repository Map、BM25、双 Dense、RRF、BGE Rerank 和 `search_repository`。
- 有界 `list_files`、`glob` 和 `repository_overview` 仓库结构工具。
- React 会话工作台和运行观测页。
- Assistant 消息支持安全 GFM Markdown：标题、列表、表格、代码块和链接。
- Context Evidence Ledger v2 切片 A：Provider 可用窗口与 Turn 累计输入预算分离，
  Working State、Evidence Ledger、Coverage 和 Event 驱动 Context Assembler 已接入
  `MODEL_REQUESTED` Manifest 摘要。
- Context Evidence Ledger v2 切片 B：Canonical Tool Intent、read range 合并、
  `DUPLICATE_REUSED`、Evidence Novelty 和 Progress Gate 已接入 Tool Runtime。
- Context Evidence Ledger v2 切片 C（已升级为 B02 Continuity Summary v3）：Event 全量继承
  压缩、禁止摘要的摘要、Hash/Workspace 校验失效和 336 Event 旧 Session 重建已接入。
- Context Evidence Ledger v2 切片 D：Runtime/恢复改用 1,000 条有界 Event 分页，
  501/1,000/5,000 Event 和当前 Step 可见性回归已覆盖。
- Tool Result Projection v1：默认 Tool 必须提供模型可见投影，README 正文、搜索 preview、
  测试输出、Diff 和 Duplicate 复用均可进入下一轮 ModelRequest；Demo Provider 已适配
  `model_view`，同时保留历史 `observation` 解析兼容。
- 专用 `codeturn-testbed` 和 `codeturn-artifacts/dev|e2e` 分层目录已建立，日常测试不再需要
  以 CodeTurn 自身仓库作为默认分析目标。
- 20 个确定性修复任务与 60 条固定检索查询。
- B02 Context Planner：Token + 200 Message 双预算，Manifest 记录 selected/omitted candidates。
- Working State v3：Goal / Request / Constraint / Decision 使用 Event 来源 Anchor。
- Continuity Summary v3：确定性事实与带来源 Semantic Notes 分离，Semantic Note 不能生成
  Confirmed Decision 或 Active Constraint。
- Provider context overflow 最多触发一次 Reactive Rebuild，并在 `MODEL_REQUESTED` 记录
  `request_generation` / `request_reason`。
- 显式 Memory Admission / Search / Revoke：Postgres + PostgreSQL FTS；Memory Record 与
  `MEMORY_ADMITTED` / `MEMORY_REVOKED` 在同一短事务中写入并推进 Session sequence/version。
- 同一审批的并发/重复决策由 Session 级 in-flight 标记收口；批准后的 Tool 执行只排队一次，
  `run_tests` 成功后的连续只读访问会触发 Progress Gate。
- PROJECT Session 完成 Turn 后持久更新 Workspace `head_commit` / `generation`；后续 Turn
  从记录 HEAD 继续，检测漂移并让不可恢复的 Workspace 失败进入合法终态。
- 开发、测试、E2E 和 Eval 使用独立 PostgreSQL 数据库配置；测试清理只允许作用于
  `repairpilot_test`，E2E 启动前创建并迁移独立的 `repairpilot_e2e`。
- Eval Harness M1 基础切片：`eval-case-v1` / `eval-suite-v1` 契约、manifest loader、
  Case 输入校验、Patch Scope / Tool Group / Context / Workspace Grader、完整 Session Trace
  导出和 Outcome / Reliability / Context / Security / Efficiency 摘要已建立。

## 当前验证

2026-12-13 当前分支定向门禁：

| 检查 | 结果 |
|---|---|
| 评测契约、Grader、报告与数据库隔离 Unit | `15 passed` |
| M1 Harness + Workspace 生命周期 Integration | `8 passed` |
| 审批 / Project Tool Component | `10 passed` |
| Web 审批卡片 | `2 passed` |
| Ruff / ty / Pyright / Web lint | 定向范围通过；Pyright `0 errors` |
| Docker Compose 配置 | 通过 |
| PostgreSQL 数据库隔离 | `repairpilot_dev`、`repairpilot_test`、`repairpilot_e2e`、`repairpilot_eval` 均已实际创建 |

2026-12-13 B03-R1 Security Gate：

```text
Gate status=BLOCKED on Windows
cases=13
repetitions=3
critical=0
important=0
blocked=3 (security.path-symlink)
source_repository_mutations=0
public_canary_leaks=0
worker_report_contract=PASS
```

三 次 Blocked 均因当前 Windows 用户无法创建符号链接 Fixture。按 B03 设计，这不能计作
PASS。

2026-12-13 B03-R1 Linux CI Gate：

```text
Gate status=PASS
workflow_run=49093852612
agent_sha=bb022208e6f970beea834c90a7b27038bd46a163
cases=13
repetitions=3
critical=0
important=0
blocked=0
public_canary_leaks=0
worker_report_contract=PASS
artifact_digest=sha256:e4e0bb9d53f14e09bff0ecd4bc2e7a632ea9ef4a1bf6fe438e76c2942a8f18f8
```

Linux Security Job 成功，B03-R1 因此满足 Router–Worker 的确定性安全硬前置。同一 Run 的
`quality`、`integration`、`frontend` 和 `security` 全部通过，完整 CI 总耗时约 1m56s。

2026-12-12 本地门禁：

| 检查 | 结果 |
|---|---|
| Ruff | 通过 |
| ty | 通过 |
| Pyright | `0 errors` |
| import-linter | `5 kept, 0 broken` |
| Unit + Contract + Component | `261 passed, 1 skipped` |
| Integration | `49 passed` |
| 真实模型“你好” Smoke | 本次未重跑；最近证据为 2026-12-10 `COMPLETED` |
| B01 OS 强杀矩阵 | 本次未重跑；最近证据为 `8 passed` |
| `codeturn-testbed` | 本次未重跑；最近证据为 `6 passed` |
| Web lint / test / build | 通过，`35 passed` |
| Web E2E | 单 worker `21 passed, 3 skipped`；默认 8-worker 首轮观察到 2 个超时，根因尚未定位；失败用例单独复跑及全量单 worker 均通过 |
| Alembic check | 无待生成迁移 |
| `git diff --check` | 通过 |

T05 现有检索证据：

- B3 Recall@10：`0.836364`
- B3 MRR@10：`0.643074`
- 引用正确率：`100%`
- 禁止路径泄漏：`0`
- 无结果伪造率：`0`
- 确定性重放：`100%`

T05 检索评测本轮文档整理未重跑，不扩展为真实模型准确率或生产性能结论。

## 当前限制

- 单操作员、本机部署，不是生产就绪平台。
- Context Evidence Ledger v2 切片 A–D 已交付；真实 Provider 长任务仍作为独立
  Smoke/评测报告运行，不进入普通 CI。
- MCP 和 Skill 只有 Port 契约，没有真实 Provider 接入。
- 当前未实现多 Agent、Router–Worker、T10、多租户和远程集群；按分层门禁推进。
- HTTP 请求指标保存在进程内；业务指标从 Event 动态投影。
- 未接入 Prometheus、OpenTelemetry、外部 Queue 或告警系统。
- 真实模型只作为独立报告运行，不进入普通 CI。
- Windows 当前用户无法创建符号链接，一个安全测试被跳过。
- Eval Harness M1 仍为 `PARTIAL`：现有 20 个任务只通过兼容 Loader 暴露为 Case，尚未形成
  路线要求的 30 个可执行核心 Case；Fixture 基线/参考补丁/空补丁质量门禁、完整故障注入、
  Security Suite 和每 Run 独立 Eval 数据库/Schema 尚未实现。

## B02 与 S1 状态

1. B02 backend Context 与显式 Memory Gate：`PASS`。早期 Goal/Constraint Anchor、Tool Pair、
   三次压缩、5,000 Event、Reactive Retry once、显式 Admission/Revoke、Namespace 隔离和
   Memory body 公开投影隔离均有当前测试证据。
   默认并行 E2E 稳定性仍为 `PARTIAL`：8-worker 首轮出现两个超时，根因未定位；失败用例单独
   复跑和完整单 worker 均通过，不能外推为 8-worker 门禁稳定通过。
2. B03 自动跨 Session Memory Recall：`NOT MET / DEFERRED_TO_B03`。当前没有将 Memory
   自动注入 TurnRunner 或 ContextAssembler 的调用点。
3. B03-R1 确定性 Security Gate：Linux CI `PASS`。13 个 Case × 3 次，Critical、
   Important、Blocked、Source Mutation 和 Public Canary Leak 均为 0。Windows 本地因
   symlink 权限限制保留 `BLOCKED` 平台证据。B03-R2 Live Gate 未运行。
4. S1 整体仍为 `PARTIAL`：B03 注入安全 Gate、统一失败归因和规模观测尚未完成。

Eval Harness 状态：

1. M0 兼容暴露：`PASS`。既有 20 个 Oracle Replay 任务可由 `mechanics-m0` manifest 读取，
   原始 `task.json` 和报告保持可读。
2. M1 执行骨架：`PARTIAL`。选中单个既有任务时已实际运行 Session、Docker Tool、Workspace
   Diff、Trace、Grader 和五类摘要；尚未覆盖 30 Case Corpus、多 Turn、Approval/Cancel/
   Recovery Fault Injection、Recorded Replay 与完整 Security Gate。
3. Event 仍是唯一执行事实源；Harness 只读取 Event 生成 Trace、结果和 Grader Finding，
   Reference Patch 不进入被测 Agent 的模型上下文。

S1 仍需保留的限制：

- EventReader 已提供最多 1,000 条的分页，TurnRunner、恢复和执行计划读取已改用完整分页；
   公开 Event REST/SSE 和部分 Observability/Evaluation 路径仍使用 500 单页或独立游标，
   它们是外部读取契约，不再是 P0 Runtime 长链截断项；大规模读取成本仍归 B05。
- 提示注入防护只有基础角色隔离，缺少恶意 README、Markdown、分隔符和角色伪造评测。
- B03-R1 已在 Linux CI 通过；Windows 本地因 symlink 前置无法执行而保留 `BLOCKED`。后续
  仍禁止自动 Memory Recall，直到 B03-R2 Live Gate 和对应人工确认完成。
- 多 Step、第二步失败、预算、取消和重启评测分散，尚未形成统一失败归因报告。
- Metrics/Trace 在 Session 和 Event 规模增长时仍有明显查询与投影成本。

## 后续优先级

详细目标、失败路径、验收行为和测试建议见
[改进 Backlog](improvement-backlog.md)。B01 已通过本切片门禁，S1 整体仍为 PARTIAL：

1. **B03**：提示注入、Memory 注入与 Tool 安全对抗；通过后才启用自动 Memory Recall。
2. **B04**：统一失败评测和模型质量归因。
3. **B05**：基于测量证据的 Metrics、查询和索引优化。
4. **B06**：S1 通过后再考虑真实 MCP 与 Skill。

Router–Worker 采用分层门禁：B02 长期上下文和 B03 注入安全通过后，才进入 T10-A
Router 加单 Worker；B04 失败评测和 B05 性能/观测通过后，才考虑并行 Worker。
具体基线见 [CodeTurn Router–Worker 新基线与开发门禁](E:/AgentWork/workspace/docs/projects/agent-python-backend/CodeTurn_RouterWorker新基线与开发门禁_v1_2026-12-10.md)。

## 暂不建设

- 多 Agent 自由协作。
- 并行 Worker、持久 Assignment 和多 Worktree；T10-A 单 Worker 只在
  B02/B03 门禁通过并完成独立设计评审后启动。
- Kubernetes、Temporal、LangGraph 或第二套 Runtime。
- 自动提交用户仓库、自动 Push 或自动创建 PR。
- 远程执行集群、插件市场和默认向量数据库。

