# 当前状态

> 更新时间：2026-12-10  
> 状态：单 Agent Runtime 作品集基线  
> 结论：T01–T05 的基础能力和本地门禁可运行；S1 单 Agent 可靠性门禁仍为 PARTIAL。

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
- Context Evidence Ledger v2 切片 C：Summary v2、Event 全量继承压缩、禁止摘要的摘要、
  Hash/Workspace 校验失效和 336 Event 旧 Session 重建已接入。
- Context Evidence Ledger v2 切片 D：Runtime/恢复改用 1,000 条有界 Event 分页，
  501/1,000/5,000 Event 和当前 Step 可见性回归已覆盖。
- 20 个确定性修复任务与 60 条固定检索查询。

## 当前验证

2026-12-10 本地后端门禁：

| 检查 | 结果 |
|---|---|
| Ruff | 通过 |
| ty | 通过 |
| Pyright | `0 errors` |
| import-linter | `5 kept, 0 broken` |
| Unit + Contract + Component | `207 passed, 1 skipped` |
| Integration | `37 passed` |
| 真实模型“你好” Smoke | `COMPLETED`，1 请求 / 0 Tool / 0 Fallback |
| B01 OS 强杀矩阵 | `8 passed` |
| Web lint / test / build | 通过，`35 passed` |
| Web E2E | `21 passed, 3 skipped` |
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
- 多 Agent、Router–Worker、T10、多租户和远程集群不在当前范围。
- HTTP 请求指标保存在进程内；业务指标从 Event 动态投影。
- 未接入 Prometheus、OpenTelemetry、外部 Queue 或告警系统。
- 真实模型只作为独立报告运行，不进入普通 CI。
- Windows 当前用户无法创建符号链接，一个安全测试被跳过。

## S1 未满足项

1. Context Compaction 只重点处理最近约 40 条消息，二次压缩可能丢失早期目标、约束和决定。
2. Turn 内部多处 Event 读取使用默认 500 条上限，长会话可能看不到最新 Event。
3. 提示注入防护只有基础角色隔离，缺少恶意 README、Markdown、分隔符和角色伪造评测。
4. 多 Step、第二步失败、预算、取消和重启评测分散，尚未形成统一失败归因报告。
5. Metrics/Trace 在 Session 和 Event 规模增长时仍有明显查询与投影成本。

## 后续优先级

详细目标、失败路径、验收行为和测试建议见
[改进 Backlog](improvement-backlog.md)。B01 已通过本切片门禁，S1 整体仍为 PARTIAL：

1. **B02**：长期任务 Context Compaction 和 Event 分页。
2. **B03**：提示注入与 Tool 安全对抗。
3. **B04**：统一失败评测和模型质量归因。
4. **B05**：基于测量证据的 Metrics、查询和索引优化。
5. **B06**：S1 通过后再考虑真实 MCP 与 Skill。

## 暂不建设

- 多 Agent 自由协作。
- Router–Worker、持久 Ticket 和并行 Worktree。
- Kubernetes、Temporal、LangGraph 或第二套 Runtime。
- 自动提交用户仓库、自动 Push 或自动创建 PR。
- 远程执行集群、插件市场和默认向量数据库。

