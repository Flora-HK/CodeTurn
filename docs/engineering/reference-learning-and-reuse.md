# 开源项目学习与复用约束

> 状态：v1
> 目的：确保后续开发持续吸收成熟项目经验，同时避免许可证风险和大型代码复制

项目地址、适用版本和新增参考项目见
[reference-project-catalog_v1_2026-11-28.md](reference-project-catalog_v1_2026-11-28.md)。

## 1. 参考项目与许可证

| 项目 | 许可证 | 允许程度 |
|---|---|---|
| learn-claude-code | MIT | 可学习、修改和小范围复用；保留许可证与版权声明 |
| nanobot | MIT | 可学习、修改和小范围复用；保留许可证与版权声明 |
| OpenHands | MIT | 可学习和小范围复用；不复制完整平台 |
| hello-agents | CC BY-NC-SA 4.0 | 以学习为主；不直接复制代码、正文和图片 |
| all-in-rag | CC BY-NC-SA 4.0 | 以学习和独立重实现为主；不直接复制课程内容 |

许可证可能随上游版本变化。直接复用前必须重新核对固定 commit 中的 LICENSE 和 NOTICE。

## 2. 学习内容映射

### learn-claude-code

重点：

- Agent Loop 与所有停止条件。
- 工具注册、错误回填和结果截断。
- 三种权限模式。
- Context Compaction。
- Todo、任务持久化和检查点。
- Hooks、Skills、MCP、Subagent、Agent Teams 和 Goal Loop。

使用版本：

- V1：Loop、权限、上下文压缩、检查点。
- V1.5：审批交互和运行状态。
- V2：Hooks、Skills、MCP。
- V3：Subagent、Goal Loop、后台任务。

### nanobot

重点：

- Channel、MessageBus、AgentRunner 与 Session 的职责分离。
- Provider 注册、路由和错误映射。
- Tool Registry、JSON Schema 和 Execution Policy。
- Context 预算、Memory 和长运行进程边界。
- pytest、Ruff、类型检查和覆盖率实践。

使用版本：

- V1：Provider、Tool Registry 和 Policy 分层。
- V1.5：Session 与运行状态映射。
- V2：Provider Registry 和 MCP 生命周期。
- V3：后台任务、并发和长运行边界。

### hello-agents

重点：

- Agent、Chatbot、Workflow、Harness 的区别。
- ReAct、Plan-and-Solve 和 Reflection。
- Memory、RAG 和上下文工程。
- 单 Agent、Multi-Agent、Handoff 和 Subagent 边界。
- BFCL、GAIA 和 LLM-as-Judge 等评估方法。

使用版本：

- V1：Loop 与基础范式。
- V2：Memory、Tool 和协议概念。
- V3：多 Agent 对照和评测视角。

该项目内容不得直接复制进本仓库；应重写最小实现并注明思想来源。

### all-in-rag

重点：

- 文档切分、元数据和检索。
- 稠密/稀疏检索、查询改写和 Rerank。
- 引用、拒答和证据边界。
- Recall@K、MRR、NDCG 和失败归因。

使用版本：

- V1：只学习上下文选择和结果裁剪。
- V2：实现代码 BM25、引用和可选 Embedding/Rerank。
- V3：扩大检索评测和失败归因。

该项目内容不得直接复制进本仓库；算法和评测方法应独立实现。

### OpenHands

重点：

- Agent 控制平面与执行平面的边界。
- Workspace、Sandbox、事件流、运行状态和自动化。
- 前端如何展示会话、终端、文件和日志。
- 沙箱资源限制和远程执行边界。

使用版本：

- V1：Workspace 与 Sandbox 边界。
- V1.5：事件流、运行状态和控制台。
- V3：并发、远程执行和自动化。

不复制 OpenHands 的大型 React、Electron、Helm 或 ACP 实现。

## 3. 复用等级

### Level 0：只学习概念

适用于：

- 非商业教材和课程内容。
- 大型架构思想。
- 无法隔离依赖的组件。

要求：

- 重新编写代码。
- 在 ADR 或设计中注明思想来源。

### Level 1：参考接口和测试

适用于：

- Provider、Tool、Policy 和 Event 的接口设计。
- 测试用例和失败分类。

要求：

- 不复制大段实现。
- 用本项目语言和契约重新建模。

### Level 2：小范围复用

仅适用于 MIT 项目中的独立、小型、依赖清晰的代码。

要求：

- 固定上游 commit。
- 记录源文件路径和许可证。
- 保留版权声明。
- 写明本项目的修改。
- 添加来源与行为测试。

### Level 3：禁止

- 直接复制 CC BY-NC-SA 项目的代码或正文。
- 复制完整 Agent 框架并围绕其包一层 UI。
- 复制带不明许可证的仓库。
- 复制 MindBridge 或 TicketFlow 的实现作为本项目核心。

## 4. 直接复用流程

1. 固定上游仓库和 commit。
2. 阅读 LICENSE、NOTICE 和文件头。
3. 确认依赖许可证兼容。
4. 只复制解决问题所需的最小代码。
5. 放入明确的 `third_party/` 路径或标注文件来源。
6. 保留原始许可证。
7. 更新根目录 `THIRD_PARTY_NOTICES.md`。
8. 添加适配测试和回归测试。
9. 在提交信息中说明来源和修改范围。

## 5. 每个阶段的学习产出

每个版本开始前必须完成参考项目对照，并写入当前设计或实施计划：

| 产出 | 内容 |
|---|---|
| 机制对照表 | 本项目需要什么，参考项目如何解决 |
| 差异说明 | 为什么不直接复制，或为什么只复用某一部分 |
| 复用清单 | 固定 commit、源路径、许可证和修改 |
| 评测映射 | 学习到的机制由哪个测试或指标验证 |

未完成参考对照，不进入该版本实现。
