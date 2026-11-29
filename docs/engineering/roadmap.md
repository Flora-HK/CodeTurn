# RepairPilot 路线图

> 状态：V1 已完成；V1.5 进行中
> 原则：长期扩展，单阶段收束

## 当前状态

当前已完成工程骨架、领域与协议、Mock Agent Loop、Tool Registry、真实文件工具、
Patch/Git、隔离 Workspace、Docker Sandbox、确定性 Context Compaction 以及
PostgreSQL Event/Checkpoint/Resume、CLI Run、FastAPI Run/Event/Artifact API、
认证、幂等、协作取消、独立 Artifact Root、通用 OpenAI-compatible Provider、
20 个确定性任务和 B0/B1/B2 基线评测。V1 Core Harness 已完成。

V1.5 已完成“异步启动 + 持久 Event SSE”基础闭环：新增 `202` 启动入口、受控进程内
Task、公开 Event 流、断点续传和安全关闭策略；审批后端已支持批准、拒绝、脱敏预览和
跨进程恢复；React 只读控制台已支持 Run 列表、时间线、Tool Trace 和证据查看。
浏览器写操作与交互式重跑仍待完成。

完整版本架构见 [分版本迭代架构设计](../superpowers/specs/2026-11-25-versioned-agent-architecture-design.md)。

任务进入实现前按 [development-workflow.md](development-workflow.md) 评估等级：

- L0 直接实施并做相关检查。
- L1 使用轻量变更说明和 3～6 个任务。
- L2 先完成设计或 ADR，并在同一文档内列出 5～8 个实施任务。

## 版本总览

| 版本 | 目标 | 里程碑 |
|---|---|---|
| V1 | 可运行的 Core Harness | 已完成 Python Mini 仓库修复闭环 |
| V1.5 | 可操作的控制面 | 完成浏览器中的观察、审批、取消和恢复 |
| V2 | 可扩展 Harness | Provider、Hooks、Skills、MCP 和检索可插拔 |
| V3 | 可靠 Agent | Subagent、Goal Loop、并发、故障和规模化评测 |

## V1：可运行的 Core Harness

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

## V1.5：可操作的控制面

目标：让运行过程可观察、可操作、可恢复。

包含：

- SSE 事件流（基础链路已完成）。
- Web 控制台（只读基础已完成）。
- Run 时间线（只读已完成）。
- Tool Trace（只读已完成）。
- Patch 与测试结果查看（只读已完成）。
- 人工审批（后端已完成）。
- 审批与取消/恢复的交互控制面。
- SSE 断线后的完整状态恢复。
- 桌面与移动端基础布局。

尚未完成：浏览器创建/审批/取消/恢复操作、交互式重跑、跨浏览器发布验收。

## V2：可扩展 Harness

目标：证明新增模型、工具、协议和检索不需要修改核心 Agent Loop。

包含：

- Hook 机制。
- 基础 Skill 加载。
- MCP 工具接入。
- 更多 Provider。
- 代码检索 Embedding 与 Rerank。
- 扩展契约和版本兼容测试。

## V3：可靠 Agent

包含：

- Subagent。
- Goal Loop。
- 后台任务。
- 并发 Run、租约和资源配额。
- 50～100 个任务评测。
- 故障注入和安全强化。
- 可选多语言与远程执行。

引入候选能力前必须回答：

1. 它解决哪个已复现失败？
2. 它增加的延迟、成本和故障面是什么？
3. 如何做对照评测？
4. 关闭能力后旧路径是否完全可用？

## 后续独立项目：TicketFlow Agent

TicketFlow 不在本仓库实现。

RepairPilot V1.5 完成并验证 Harness 核心后，再回到 `E:\Projects\ticket-dispatch`：

- 增强工单派发系统后端能力。
- 复用或借鉴本项目的 Runtime、权限、Trace 和评测方法。
- 把 Agent 接入真实工单业务流程。
- 保持工单的 RBAC、状态机、幂等、事务和审计边界。

## 阶段完成规则

- 当前阶段目标未完成时，不启动下一阶段。
- 新增平台能力不能以“以后可能用到”为理由进入当前范围。
- 版本发布或用户明确要求时才创建阶段/发布报告和标签。
- 阶段结束更新本文件的状态、未完成项和已知风险；普通 L0/L1 改动只更新当前进度。
