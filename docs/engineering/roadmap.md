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

## 后续

1. 接入一个真实 MCP ToolProvider，并验证权限和生命周期。
2. 接入一个版本化 Skill Context Source。
3. 增加 Repository Map、BM25 和可选代码检索。
4. 增加更多语言和更大仓库的 Sandbox 评测。
5. 发布前检查 CodeTurn 名称、包名、域名和商标可用性。

## 暂不做

- 多 Agent 自由协作。
- 多租户和团队权限。
- 任意宿主机 Shell 或后台常驻进程。
- 自动提交用户仓库或自动创建 PR。
- 远程执行集群、插件市场、向量数据库默认依赖。
