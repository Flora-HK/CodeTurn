# CodeTurn 路线图

## 已完成：V1.5 Session Runtime

- Session/Turn/Step 核心模型。
- Project Workspace 与跨 Turn 复用。
- Chat、仓库分析、代码审核、Patch 和测试。
- 审批、取消、租约、Checkpoint、SSE 和恢复。
- Session 摘要 + Turn 证据双层压缩。
- 本地 Session 工作台。
- MCP、Skill、Repository Search Port。
- 20 个 Python 修复任务迁移到新评测链。
- LLM Provider 有界重试、错误分类、确定性 Fallback 和进程内可靠性指标。
- 请求级 Trace ID、Event 派生 Metrics、Trace 查询 API 与运行观测页。
- 稳定 Step 证据、Event 派生执行计划、预算门禁、无进展停止与 Checkpoint 恢复闭环。
- T05 Repository RAG：Repository Map、结构化切分、BM25、双 Dense、RRF、BGE Rerank、
  `search_repository`、文件/行级引用、Event/Metrics/Trace/UI 证据和 60 条 B0–B3 评测。

## 演进原则

- 单 Agent 是当前产品核心；先提升其代码理解、上下文、安全、证据和评测质量。
- 多 Agent、Router–Worker、持久 Ticket 和并行 Worktree 是后续架构演进，不是单 Agent
  能力不足时的替代方案。
- 不以功能数量、简历辨识度或已有规划自动提高多 Agent 优先级。
- 单 Agent 就绪门禁未通过时，不启动 T10-A/B/C/D 实现。

## 阶段一：单 Agent 优秀可靠基座

1. 固化 T04 结果，补真实进程强杀后的恢复测试和证据。
2. **[已完成]** Repository Map、BM25、双 Dense、RRF、BGE Rerank、文件/行级引用和有界
   代码检索；B3 实测 Recall@10 `0.836364`、MRR@10 `0.643074`。
3. 改进多轮上下文压缩，稳定保留目标、约束、决定、修改文件、测试状态和未完成事项。
4. 增加仓库内容与外部文本的提示注入防护，保持 Tool Policy 和审批边界不可被覆盖。
5. 扩展确定性评测：多 Step、第二步失败、重复调用、预算耗尽、取消、重启和注入案例。
6. 完善 Turn Plan、恢复证据和预算的 UI 展示；补充真实模型报告，但不进入普通 CI。

退出条件：

- 单 Agent 可从 Event、Checkpoint、Trace 和 Artifact 解释一次完整任务。
- Repository Map/BM25/双 Dense/RRF/Rerank 有固定样本、引用正确性和失败分类
  （T05 已通过：引用 `100%`、禁止路径泄漏 `0`、无结果伪造 `0`、确定性重放 `100%`）。
- 至少覆盖多 Step、恢复、安全和预算失败，不只验证正常回答。
- 代码检索、上下文、安全、评测和本地复跑均有可检查证据。

## 阶段二：单 Agent 能力扩展

1. 接入一个真实 MCP ToolProvider，并验证权限、超时和生命周期。
2. 接入一个版本化 Skill Context Source。
3. **[已完成]** 根据 T05 检索评测接入双 Dense、RRF 和 BGE Rerank；真实模型报告见
   `docs/evidence/t05-repository-rag.md`。
4. 增加更多语言和更大仓库的 Sandbox 评测。

该阶段仍以单 Agent 工具和上下文质量为边界，不引入多 Agent 协作。

## 阶段三：多 Agent 编排

只有在阶段一退出条件全部满足后，才按以下顺序建设：

1. T10-A 持久 Ticket、Assignment、Report、Router 与单 Worker。
2. T10-B Explorer、Verifier、Implementer 和 Worktree 隔离。
3. T10-C Trigger、Thread、Subscription 与订阅直通。
4. T10-D 异步 Job、全双工交互与 Watchdog。

每阶段完成后重新评估用户价值和实现成本，不因上一阶段完成而自动启动下一阶段。

## 暂不做

- 在单 Agent 就绪门禁之前实现多 Agent、Router–Worker 或 T10。
- 多 Agent 自由点对点协作。
- 多租户和团队权限。
- 任意宿主机 Shell 或后台常驻进程。
- 自动提交用户仓库或自动创建 PR。
- 远程执行集群、插件市场、向量数据库默认依赖。
