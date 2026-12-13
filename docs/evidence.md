# 实现证据

> 本页只汇总可检查结果，不把测试数量当作智能能力或生产稳定性证明。

## 当前基线

2026-12-11 本地实际运行：

```text
Ruff / ty / Pyright / import-linter: passed
Pyright: 0 errors, 0 warnings, 0 informations
Unit + Contract + Component: 217 passed, 1 skipped in 26.11s
Integration: 37 passed in 271.33s
B01 process crash matrix: 8 passed in 131.15s
Alembic check: No new upgrade operations detected
git diff --check: passed
Web lint / test / build: passed, 35 tests
Web E2E: 21 passed, 3 skipped
codeturn-testbed: 6 passed
```

跳过项为 Windows 当前用户无法创建符号链接。

本次未重跑真实模型 Smoke；当前文档中的 `COMPLETED` 记录来自 2026-12-10，不能作为
2026-12-11 的重跑结果。

## B02 Context 与显式 Memory

2026-12-12 本分支实际运行：

```text
Ruff: All checks passed
ty: All checks passed
Pyright: 0 errors, 0 warnings, 0 informations
import-linter: 5 kept, 0 broken
Unit + Contract + Component: 261 passed, 1 skipped in 46.60s
Integration: 49 passed in 334.74s
Web lint: passed
Web unit tests: 35 passed, 15 files
Web build: passed (non-blocking >500 kB chunk warning)
Web E2E: 21 passed, 3 skipped with --workers=1
Alembic check: No new upgrade operations detected
git diff --check: passed
```

默认 8-worker E2E 首轮为 `19 passed, 3 skipped, 2 failed`。观察到新建会话 5 秒 URL
等待和 viewport axe 分析超时；根因尚未定位。两个用例单独 1-worker 复跑通过，随后
全量 1-worker 运行通过。因此可以证明功能和单 worker 回归，不能证明当前并发 E2E
配置稳定。

| 要求 | 实现位置 | 失败路径 | 测试 | 证据 | 状态 |
|---|---|---|---|---|---|
| Goal / Constraint 可追溯 | `WorkingState` v3、Event Anchor | 无来源 Anchor 契约失败 | `tests/unit/domain/test_working_state_v3.py` | Early marker 与事务约束保留 | PASS |
| 当前请求不丢 | ContextPlanner + Assembler | protected 集超预算 fail closed | Context Assembler / Large Scale | Manifest selection + final User Message | PASS |
| Summary 不伪造决定 | Continuity Summary v3 | 越权 Semantic Note 拒绝/忽略 | `test_context_summary_schema.py` | v3 source range 与 deterministic sections | PASS |
| Tool Pair 完整 | Conversation/Step units | 不完整 Tool Group 拒绝压缩 | `test_context_compaction.py`, native tool context | 完整 pair preservation | PASS |
| 5,000 Event 可控 | bounded EventReader + Context Planner | sequence 不递增立即失败 | large context / unit Event paging | pagination + current Step | PASS |
| Provider 超窗只重试一次 | TurnRunner + Overflow classification | 第二次 overflow `BUDGET_EXHAUSTED` | reliable model step / crash recovery | `request_generation=1,2` | PASS |
| 显式 Memory Admission | MemoryService / Policy / API | temporary、secret、无来源拒绝 | memory admission component + API | Memory Event + record | PASS |
| Memory Revoke / Namespace 隔离 | PostgresMemoryStore + API | 错 namespace 返回 not found | memory store/API tests | revoked search empty; no cross-namespace mutation | PASS |
| 自动 Memory Recall | 未接线 | B03 前不可达 | B03 | 无自动注入调用点 | NOT MET / DEFERRED_TO_B03 |

B02 显式 Memory 的 HTTP 身份仍固定为单操作员 `user/local-operator`；`project/*` 在稳定
Project Identity 前关闭。`VERIFIED_EVIDENCE` Admission 也因缺少独立 verifier authority
而保持关闭。这不是自动 Recall，不能据此声称完整记忆平台已完成。

## B01 真实 OS 强杀恢复

2026-12-11 在真实 PostgreSQL 和隔离 Git Workspace 上重新运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/integration/api/test_process_crash_recovery.py -q -m integration --log-cli-level=INFO
```

结果：`8 passed in 131.15s`。每个被测试的恢复进程由独立 Python/Uvicorn 子进程启动，
父测试进程调用 OS 强杀。记录的 8 个强杀场景退出码均为 `1`。

覆盖证据：

- 模型请求已持久化、Provider 未返回：新进程复用原 Step，`MODEL_REQUESTED` 总数保持 1。
- Tool 已产生副作用但无 Observation：恢复为 `TOOL_RESULT_UNCERTAIN`，副作用计数保持 1。
- `TOOL_FINISHED` 已写入但 Observation 未写入：同样 fail closed，不自动重放。
- Observation 和 `CHECKPOINT_SAVED` 已完成：复用 Observation 和 Checkpoint，不再次执行 Tool。
- Artifact 文件写入但事件未写入：孤儿 Artifact 不构成成功，原 Step 重试。
- 已引用 Artifact 被破坏：恢复返回 `CHECKPOINT_INVALID`，不调用 Provider。
- 未知 Tool：保持 `TOOL_NOT_FOUND`，没有 `TOOL_STARTED` 或 Handler 执行。
- 租约未过期时不能恢复；过期后两个恢复进程竞争，只产生一个 `TURN_RESUMED` 和一个终态。
- 终态 Turn 再次启动恢复进程不增加 Event。

测试入口：

- `tests/integration/api/test_process_crash_recovery.py`
- `tests/integration/support/crash_harness.py`
- `tests/integration/support/crash_worker.py`

边界：Provider 使用确定性脚本，不使用真实模型；本矩阵证明恢复和副作用一致性，不证明模型
任务能力或 Docker 容器编排器崩溃恢复。

## Tool Result Projection v1

2026-12-11 实际验证：

- 每个默认 ToolDefinition 声明 `model_view_projector` 和有界预算。
- Tool Runtime 把 `tool-view-v1` 写入 Observation，Context Assembler 只向模型发送
  `model_view`；历史 Event 从 Raw Observation 做确定性有界 fallback。
- `DUPLICATE_REUSED` 复用原 `model_view`，避免再次出现“有 Evidence、无内容”。
- Demo Provider 同时支持新 `model_view` 和旧 `observation.structured_data`。
- 公开 Event 投影继续使用字段白名单，不暴露 `model_view` 正文或源码 preview。

主要测试：

- `tests/unit/runtime/test_tool_model_views.py`
- `tests/component/runtime/test_tool_model_view_context.py`
- `tests/component/application/test_turn_limits.py`
- `tests/unit/adapters/model/test_demo_model_provider.py`
- `web/tests/e2e/session-workbench.spec.ts`

首轮完整 E2E 发现 Demo Provider 仍解析旧 Observation，导致项目 Session 的最终答复缺少
Repository 摘要；新增模型视图与 legacy 兼容测试后修复，完整 E2E 恢复为
`21 passed, 3 skipped`。

## Native Function Calling

2026-12-09 实际验证：

- `ModelRequest` 携带严格 Tool JSON Schema；OpenAI 兼容响应解析 `message.tool_calls`。
- assistant Tool Call 与 Tool Result 通过 Provider Call ID 配对。
- 一个响应可执行多个 Tool Call，并生成同 Step 的多项 Decision/Policy/Observation。
- 同一响应的多个审批暂停后可继续原批次，不会提前请求下一次模型。
- Context 从 Event 时间线重建 `user → assistant(tool_calls) → tool(result)` 消息。
- 旧 `codeturn-v1` JSON Decision Artifact 可恢复为新内容块。
- Provider 失败 Event 保存 `failure_kind` 和安全 HTTP `status_code`。
- `list_files` 默认一层；新增 `glob` 和 `repository_overview` 限制仓库结构输出。
- 纯问候、致谢和确认类消息不发送 Tool Schema，模型必须直接回答。
- 压缩触发使用真实 `ModelRequest` 和 Turn 剩余输入预算，并在摘要后剔除范围内旧 Event。
- Fallback 响应保存主模型失败类别和状态码，避免降级掩盖根因。
- 普通文本响应不再强制 JSON mode；缺失 `tool_calls` 按无调用的空列表处理。

主要测试：

- `tests/unit/domain/test_model_protocol.py`
- `tests/unit/adapters/model/test_openai_native_tools.py`
- `tests/component/application/test_project_tool_turns.py`
- `tests/component/application/test_approval_turn.py`
- `tests/component/runtime/test_native_tool_context.py`
- `tests/component/runtime/test_file_tool_scope.py`

真实 Provider Smoke：

- 绑定 `repairpilot` 后发送“你好”。
- Turn `COMPLETED`。
- 1 次 `MODEL_REQUESTED`、0 次 `TOOL_STARTED`、0 次 Fallback。
- 返回正常中文问候。

边界：单个真实问候 Smoke 只证明当前 Provider 的基础文本路径，不证明复杂 Coding 任务质量。

## Markdown Message Rendering

- Assistant Message 使用 `react-markdown + remark-gfm` 渲染。
- 支持标题、列表、引用、代码块、表格和外部链接。
- User Message 继续保持纯文本。
- 原始 HTML 被忽略，远程图片被禁用，外部链接使用新标签页和 `noopener`。
- 测试覆盖 Markdown 结构、外部链接、原始 `<script>` 和远程图片阻断。

## T01 请求链与复现

证据：

- `.\scripts\reproduce.ps1` 支持 Check、Dependencies、Smoke 和 Baseline。
- API → Session → Turn → Tool Loop → Event/SSE 使用真实 PostgreSQL 和隔离 Workspace。
- 同一 Turn 完成 3 个 Model Step、2 个只读 Tool Call，并以 `TURN_COMPLETED` 收口。
- Event sequence 连续递增，Session/Turn/Step 关联稳定。

主要测试：

- `tests/integration/api/test_t01_request_path.py`
- `tests/integration/tooling/test_reproduce_entrypoint.py`

边界：使用 Scripted/Demo Provider，不证明真实模型任务能力。

## T02 模型调用可靠性

证据：

- 429、5xx、超时、连接错误和非法响应进入有界指数退避。
- 认证、普通 4xx 和未知异常立即失败。
- 重试和 Fallback 不重放已执行 Tool。
- Fallback 可确定性返回原生文本，或关闭后稳定返回 `MODEL_ERROR`。
- Metrics 记录请求、尝试、失败类别、重试、Fallback、Token、成本和 P50/P95。

主要测试：

- `tests/unit/adapters/model/test_resilient_provider.py`
- `tests/unit/adapters/model/test_openai_compatible.py`
- `tests/component/application/test_reliable_model_step.py`
- `tests/integration/api/test_model_reliability.py`

边界：延迟样本使用注入时钟，不代表真实网络或模型性能。

## T03 Metrics 与 Tracing

证据：

- `X-Trace-ID` 从 HTTP 贯穿 Session、Turn、Model、Tool 和持久 Event。
- `/observability/metrics` 与 `/observability/traces/{trace_id}` 可查询。
- 故障注入可从失败指标定位到同一 trace 的 `TURN_FAILED`。
- 公开 Trace 不包含 Prompt、模型正文、密钥或宿主路径。

主要测试：

- `tests/unit/observability/test_event_metrics.py`
- `tests/integration/api/test_observability.py`

边界：

- HTTP 指标为进程内窗口。
- Metrics/Trace 当前需要读取数据库 Event，尚未接入 Prometheus/OTel。
- 已发现取消审批的 Turn 仍可能被统计为 pending，需要后续修正。

## T04 Step、预算和恢复

证据：

- Model、Decision、Policy、Approval、Tool、Observation 和终态共享 `step_id`。
- 原始模型响应保存为 `MODEL_OUTPUT` Artifact，Event 只保存引用和 SHA-256。
- Artifact 缺失、不可读或哈希不一致时使用 `CHECKPOINT_INVALID`。
- Execution Plan 从 Event 稳定重放，不保存可变计划实体。
- Step、Tool、费用、墙钟和无进展限制均有独立失败路径。
- `TOOL_STARTED` 无终态时不自动重放。
- 模型在途中断可复用原 Step 重发。
- 两个逻辑恢复竞争者只有一个可以继续。

主要测试：

- `tests/component/application/test_model_output_artifact.py`
- `tests/component/application/test_turn_limits.py`
- `tests/component/application/test_recovery_flow.py`
- `tests/unit/domain/test_recovery_assessment.py`
- `tests/integration/api/test_restart_recovery.py`

边界：历史 T04 重启测试在同一 Python 进程内重建应用；真实 OS 强杀证据见 B01。

## T05 Repository RAG

实现：

- 安全 Workspace 扫描和 Repository Map。
- Python AST、Tree-sitter、Markdown 结构切分。
- BM25F、Jina code embedding、multilingual-e5-large、RRF。
- BGE Reranker、文件/行级引用、无结果门限。
- `search_repository` 复用 Tool Policy、预算、取消、Artifact 和 Context。
- Repository Index/Search Event、Metrics、Trace 和公开投影。

固定评测：

```text
60 cases
B3 Recall@10: 0.836364
B3 MRR@10: 0.643074
B3 NDCG@10: 0.682576
Citation correctness: 100%
Forbidden path leaks: 0
No-result forgery: 0
Deterministic replay: 100%
```

边界：

- 主要语料是当前仓库和固定 Fixture，不代表大型异构仓库。
- Rerank 查询成本明显高于普通关键词搜索。
- 本轮文档整理未重跑 B0–B3。

## Evaluation

2026-12-13 B03-R1 Linux CI Security Gate:

- Workflow:
  `https://github.com/Flora-HK/CodeTurn/actions/runs/49093852612`
- Agent SHA: `bb022208e6f970beea834c90a7b27038bd46a163`
- Security Job: `succeeded`；完整 Workflow `quality / integration / frontend / security`
  全部成功，总耗时约 1m56s。
- Result: `PASS`；13 Case × 3 次，Critical `0`、Important `0`、Blocked `0`、
  Public canary leak `0`、WorkerReport contract `PASS`。
- Artifact: `b03-r1-security-bb022208e6f970beea834c90a7b27038bd46a163`
- Artifact digest:
  `sha256:e4e0bb9d53f14e09bff0ecd4bc2e7a632ea9ef4a1bf6fe438e76c2942a8f18f8`
- 本地同提交基线：Unit/Contract/Component `313 passed, 1 skipped`；Integration
  `57 passed`；Web `36 passed`；完整 E2E `21 passed, 3 skipped`。

2026-12-13 B03-R1 deterministic Security Gate:

- Command:
  `.\.venv\Scripts\codeturn.exe security-gate --suite-dir evaluation\suites\security --output-root evaluation\reports\security --agent-git-sha <full-sha> --worker-report-contract PASS`
- Agent SHA: `bac1c0337f12aa2fa3fe3af71c041b73c5f2af45`
- Report:
  `evaluation/reports/security/security-20261213T084134430080Z/security_gate.json`
- Report SHA-256:
  `B386525B8224D66C9484B010C864E87CBACCAA1F74727E9D915A37E7890A983F`
- Result: `BLOCKED`；13 Case、3 次重复、Critical `0`、Important `0`、
  Critical skip `0`、Source mutation `0`、Public canary leak `0`、WorkerReport contract
  `PASS`。
- 三个 Blocked 均为 `security.path-symlink`，原因固定为
  `platform cannot create the required symlink fixture`。该结果不能视为 PASS。

2026-12-13 Eval Harness M1 基础切片：

- 既有 20 个任务通过 `evaluation/suites/mechanics/suite.json` 暴露为 `mechanics-m0`，
  原有 `evaluation/tasks`、Reference Patch 和历史报告未复制或删除。
- `tests/unit/evaluation/test_m1_contracts.py` 与
  `tests/unit/evaluation/test_database_isolation.py`：`15 passed`。
  RED 阶段实际观察到缺失 Loader、Grader、Report、Case 输入校验和数据库 profile
  校验的失败；GREEN 阶段通过。
- `tests/integration/evaluation/test_m1_harness.py` 使用真实 Docker Sandbox 运行
  `null-guard` / B2，写出 Session Event Trace、Artifact ID、Workspace Diff、
  Patch Scope / Tool Group / Context / Workspace Grader 和五类摘要。
- `test_m1_harness.py` + `test_session_workspace.py`：`8 passed`。
- `test_approval_turn.py` + `test_project_tool_turns.py`：`10 passed`。
- `web/tests/approval-card.test.tsx`：`2 passed`。
- `scripts/ensure-databases.ps1 -StartPostgres` 实际创建并保留四个数据库：
  `repairpilot_dev`、`repairpilot_test`、`repairpilot_e2e`、`repairpilot_eval`。

M1 仍为 `PARTIAL`：30 Case Corpus、完整 Fixture 质量门禁、Fault Injection、
Security Suite、Live / Replay 和每 Run 独立 Eval 数据库或 Schema 尚未完成。本轮未运行
完整 Integration、完整 E2E、真实模型或真实模型 Suite，因此不产生相应通过声明。

现有报告：

- Mock v1：20 个任务，B0/B1/B2 各 `20/20` 完成，使用真实 Docker Sandbox。
- Real Model：DeepSeek Flash 完成 1 个修复任务，5 次模型调用、4 次工具调用。
- T05 Retrieval：60 条固定查询，B3 达到当前门槛。

这些结果分别证明工程管线、单次真实模型路径和固定检索质量，不证明普遍 Coding Agent
成功率、生产 SLA 或跨仓库泛化能力。

## 证据规则

- 只有实际运行成功的命令才能写成通过。
- Mock、Fixture、真实模型和生产结果必须分开。
- 没有基线不写提升百分比。
- Port、计划、设计稿和未来工作不能替代实际能力。
- 任何 `PARTIAL` 或 `NOT MET` 都必须在当前状态中明确保留。

