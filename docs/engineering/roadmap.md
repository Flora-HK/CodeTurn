# RepairPilot 路线图

> 状态：架构阶段
> 原则：长期扩展，单阶段收束

## 当前状态

当前只完成仓库和工程约束文档。业务代码、依赖和运行入口将在架构与功能需求确认后开始建立。

进入实现前必须先完成：

- 系统设计和数据流评审。
- 第一版功能范围评审。
- 当前阶段的逐任务实施计划。

## V1：可运行的 Code Agent Harness

目标：在一个 Python Mini 仓库中完成失败测试到修复通过的闭环。

包含：

- Agent Loop、Action 和停止条件。
- Mock Provider。
- Tool Registry。
- 文件读取、代码搜索、补丁、测试和 Git Diff 工具。
- Docker Workspace。
- 路径和命令权限。
- Context Builder 与 Context Compaction。
- Event Log 和 Checkpoint。
- CLI 运行入口。
- FastAPI 基础控制面。
- 20 个确定性任务和基线评测。

不包含：

- 多 Agent。
- MCP。
- Hooks。
- Skills。
- 远程执行器。
- Electron 或完整 IDE。
- 多语言仓库。

## V1.5：可用的控制面

目标：让运行过程可观察、可操作、可恢复。

包含：

- SSE 或 WebSocket 事件流。
- Web 控制台。
- Run 时间线。
- Tool Trace。
- Patch 与测试结果查看。
- 人工审批。
- 取消与恢复。
- Hook 机制。
- 基础 Skill 加载。

## V2：可扩展的 Agent Harness

目标：只在 V1 评测暴露明确需求后扩展。

候选：

- MCP 工具接入。
- Subagent。
- Goal Loop。
- 更多 Provider。
- 代码检索 Embedding 与 Rerank。
- 多语言 Workspace。
- 远程或 Kubernetes 执行。

引入候选能力前必须回答：

1. 它解决哪个已复现失败？
2. 它增加的延迟、成本和故障面是什么？
3. 如何做对照评测？
4. 关闭能力后旧路径是否完全可用？

## 后续独立项目：TicketFlow Agent

TicketFlow 不在本仓库实现。

RepairPilot V1 完成并验证 Harness 核心后，再回到 `E:\Projects\ticket-dispatch`：

- 增强工单派发系统后端能力。
- 复用或借鉴本项目的 Runtime、权限、Trace 和评测方法。
- 把 Agent 接入真实工单业务流程。
- 保持工单的 RBAC、状态机、幂等、事务和审计边界。

## 阶段完成规则

- 当前阶段目标未完成时，不启动下一阶段。
- 新增平台能力不能以“以后可能用到”为理由进入当前范围。
- 每个阶段结束必须更新本文件的当前状态和已知风险。
