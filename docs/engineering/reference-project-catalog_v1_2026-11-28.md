# RepairPilot 开源 Agent 参考项目目录

> 状态：v1
> 更新日期：2026-11-28
> 用途：记录值得学习的 Agent / Harness / 控制面项目及其可借鉴机制
> 复用规则：以 [reference-learning-and-reuse.md](reference-learning-and-reuse.md) 为准

## 1. 使用原则

- 选择参考项目的标准是“能否解决当前项目的真实问题”，不是项目热度或功能数量。
- 优先学习机制、边界和失败处理，不整体复制大型框架。
- 直接复用代码前必须固定 commit、核对许可证并更新 `THIRD_PARTY_NOTICES.md`。
- Star 数量不写入本文档，因为它变化快且不能代表架构质量。
- RepairPilot V1 已完成；本目录主要用于 V1.5、V2 和 V3 的设计输入。

## 2. 原有五个参考仓库

| 项目 | 地址 | 定位 | 许可证 |
|---|---|---|---|
| learn-claude-code | [shareAI-lab/learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) | 渐进式 Agent Harness 工程课程 | MIT |
| nanobot | [HKUDS/nanobot](https://github.com/HKUDS/nanobot) | 可运行、可扩展的 Python 个人 Agent 框架 | MIT |
| hello-agents | [datawhalechina/hello-agents](https://github.com/datawhalechina/hello-agents) | 系统化 Agent 教材与实战 | CC BY-NC-SA 4.0 |
| OpenHands | [OpenHands/OpenHands](https://github.com/OpenHands/OpenHands) | Agent 控制平面、多后端、Sandbox 与自动化平台 | MIT |
| all-in-rag | [datawhalechina/all-in-rag](https://github.com/datawhalechina/all-in-rag) | RAG 全栈教程、检索与评测 | CC BY-NC-SA 4.0 |

### 2.1 learn-claude-code

主要借鉴：

- 最小 Agent Loop 与所有停止条件。
- Tool Registry、参数校验、错误回填和结果截断。
- 只读、询问、自动执行和高风险拒绝等权限模式。
- Context Compaction 对任务、工具结果和状态的保留规则。
- Todo、任务持久化、检查点与中断恢复。
- Hooks、Skills、MCP、Subagent、Agent Teams 和 Goal Loop。

最适合 RepairPilot：

- V1：Loop、Tool Registry、权限、Context 和 Checkpoint 的主要参考。
- V1.5：审批交互和暂停/恢复语义。
- V2：Hooks、Skills、MCP。
- V3：Subagent、Goal Loop 和后台任务。

不照搬：

- 不为对齐课程目录而保留全部 s01～s17 功能。
- 不复制教学级单文件实现充当生产模块。
- 不在 V1.5 同时实现 Agent Teams。

### 2.2 nanobot

主要借鉴：

- Provider 注册、路由和错误映射。
- Tool Registry、Schema 校验和 Execution Policy。
- Session、Memory、Context Compaction 和运行状态边界。
- MessageBus、AgentRunner 与 Channel 的职责分离。
- pytest、Ruff、类型检查和覆盖率工程实践。
- MCP、Cron、Subagent 和多聊天平台的扩展组织方式。

最适合 RepairPilot：

- V1：Provider、Tool 和 Policy 分层。
- V1.5：Session、错误映射和运行状态。
- V2：Provider 扩展、MCP 生命周期。
- V3：长运行进程、后台任务和并发边界。

不照搬：

- Telegram、Slack、微信等多 Channel。
- 完整 WebUI/TUI。
- Dream、Cron 等与 Coding Agent 主线无关的能力。

### 2.3 hello-agents

主要借鉴：

- Agent、Chatbot、Workflow 和 Harness 的区别。
- ReAct、Plan-and-Solve、Reflection。
- Memory、RAG、Context Engineering。
- 单 Agent、Multi-Agent、Handoff 和 Subagent 边界。
- BFCL、GAIA、LLM-as-Judge 等评估方法。
- Agentic-RL 中环境、reward 和训练流程的位置。

最适合 RepairPilot：

- V1：Loop、规划和停止条件的概念框架。
- V2：Memory、Tool 和协议边界。
- V3：多 Agent 对照实验和评测设计。

不照搬：

- 不直接复制教材正文、代码和图片。
- 不在主流程同时使用 ReAct、Plan-and-Solve 和 Reflection。
- 不因教材覆盖 AutoGen、LangGraph、AgentScope 就在项目中同时接入这些框架。

### 2.4 OpenHands

主要借鉴：

- Agent 控制平面与执行平面分离。
- Conversation、Workspace、Sandbox、Event Stream 和运行状态。
- Docker Sandbox、文件、终端、浏览器和远程后端的边界。
- 操作员界面如何展示会话、日志、文件和任务进度。
- 自动化任务、ACP、多后端和部署安全。

最适合 RepairPilot：

- V1：Workspace 和 Sandbox 边界参考。
- V1.5：Run 时间线、Tool Trace 和操作员控制台。
- V3：远程执行、并发和自动化。

不照搬：

- 不复制完整 React/Electron 应用。
- 不实现 ACP、Helm、Kubernetes 和完整 Agent Server。
- 不因为 OpenHands 支持多后端就提前建设后端管理平台。

### 2.5 all-in-rag

主要借鉴：

- 文档解析、切分、元数据和索引。
- Dense/稀疏检索、查询改写和 Rerank。
- 引用、拒答和上下文证据边界。
- Recall@K、MRR、NDCG、忠实度和失败归因。
- RAG 检索评估与生成评估分离。
- Graph RAG、多模态和 Text2SQL 的适用边界。

最适合 RepairPilot：

- V1：上下文选择和工具输出裁剪的思路。
- V2：代码仓库 BM25、可选 Embedding 和 Rerank。
- V3：检索质量和 Bad Case 归因。

不照搬：

- 不把 RAG 课程中的原文和示例代码复制进项目。
- 不在 V1.5 直接引入向量数据库。
- 不把 Graph RAG 和多模态 RAG 作为当前作品的必需功能。

## 3. 额外推荐项目

以下项目用于补充 RepairPilot 在 Coding Agent、人工审批、持久化执行和评测方面的视角。

### 3.1 OpenAI Agents SDK

地址：[openai/openai-agents-python](https://github.com/openai/openai-agents-python)

本地参考：`E:\open-source-learning\openai-agents-python`

许可证：MIT。本地核验 commit：`25af629`。

值得学习：

- Tool、MCP、Hosted Tool 和 Agent-as-Tool 的统一工具视角。
- Input/Output Guardrails、工具输入校验和 tripwire。
- Human-in-the-loop：审批中断、持久化 RunState、批准/拒绝后恢复。
- Sessions：跨 Run 的会话历史管理。
- Tracing：内置 Agent 运行追踪和控制面。
- SandboxAgent：容器中执行文件、命令、Patch 和长任务。
- RunState 序列化、取消、恢复和 durable workflow 的语义。
- 本地与远程 Sandbox 客户端边界。

对 RepairPilot 的价值：

- V1.5：重点参考审批中断、RunState、Session 和 Trace 设计。
- V2：参考工具 Guardrail、MCP 和 Agent-as-Tool。
- V3：参考 Sandbox、长任务和恢复。

不照搬：

- 不把 RepairPilot Runtime 直接替换成 SDK 的 Runner。
- 不引入 OpenAI 托管能力作为本地核心路径依赖。
- 不复制全部 Sandbox、Voice 和 Realtime 功能。

### 3.2 SWE-agent

地址：[SWE-agent/SWE-agent](https://github.com/SWE-agent/SWE-agent)

许可证：MIT，复用前核对固定 commit。

值得学习：

- Agent-Computer Interface 的设计。
- 文件查看、编辑、搜索、测试和命令工具如何组合。
- Coding Agent 在真实仓库和 Issue 上的评测方法。
- SWE-bench 风格数据集、运行器、轨迹和失败分析。
- 环境、模型和 Prompt 的消融实验。
- 长任务成本、步骤和成功率统计。

对 RepairPilot 的价值：

- V1.5：优化 Tool Trace 和失败分类。
- V2：优化代码检索、编辑格式和 Patch 工作流。
- V3：建立更可信的任务评测与基线。

不照搬：

- 不直接适配完整 SWE-bench。
- 不复制其命令接口，优先保持 RepairPilot 自己的 Tool 契约。

### 3.3 Aider

地址：[Aider-AI/aider](https://github.com/Aider-AI/aider)

许可证：Apache-2.0，复用前核对固定 commit。

值得学习：

- Repository Map：将大型仓库压缩成模型可用的结构视图。
- 多种 Patch/Edit Format 及失败修复。
- Git 中心的工作流：分支、提交、Diff 和回滚。
- 用户对文件集合的显式控制。
- 测试失败后继续修复的交互模式。
- Token 预算与仓库上下文的取舍。

对 RepairPilot 的价值：

- V1.5：改善 Patch 展示和 Git 交互。
- V2：重点参考 Repository Map、编辑格式和上下文选择。
- V3：长仓库任务和成本优化。

不照搬：

- 不直接变成一个通用聊天式 CLI Code Agent。
- 不让 Git 自动提交绕过 RepairPilot 的 Run 和 Checkpoint。

### 3.4 LangGraph

地址：[langchain-ai/langgraph](https://github.com/langchain-ai/langgraph)

许可证：MIT，复用前核对固定 commit。

值得学习：

- 显式 Graph/State 与开放式 Agent Loop 的边界。
- Durable Execution、checkpoint 和恢复。
- Human-in-the-loop interrupt/resume。
- Thread、State Snapshot 和 Time Travel。
- 持久任务、重试和人工修改状态的语义。
- 何时用固定图，何时保留开放 Loop。

对 RepairPilot 的价值：

- V1.5：重点比较审批中断和恢复设计。
- V2：参考状态快照和任务分支。
- V3：如果 RepairPilot 变成固定 Workflow，可做对照实现。

不照搬：

- 不因为 LangGraph 提供 Graph 就把所有 Agent 行为改成节点图。
- 不引入 LangChain 全栈依赖。
- 不复制框架 API 作为自己的领域协议。

### 3.5 PydanticAI

地址：[pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai)

许可证：MIT，复用前核对固定 commit。

值得学习：

- 强类型 Agent、工具和依赖注入。
- Pydantic 模型驱动的输入、输出和校验。
- Agent 测试、Mock 和评估工具。
- 多 Provider 与可观测集成。
- 结构化错误和类型安全。
- Agent 与普通 Python 代码的边界。

对 RepairPilot 的价值：

- V1.5：强化类型、测试和可观测设计。
- V2：Provider 和 Tool 的契约测试。
- V3：评测与运行观测。

不照搬：

- 不用框架类替代 RepairPilot 的 Domain 和 Port。
- 不为类型优雅而增加不必要的泛型和继承。

### 3.6 smolagents

地址：[huggingface/smolagents](https://github.com/huggingface/smolagents)

许可证：Apache-2.0，复用前核对固定 commit。

值得学习：

- 极简 Agent Loop 和工具抽象。
- CodeAgent 与 ToolCallingAgent 的差异。
- 工具输出的模型可读性。
- 本地和远程代码执行器的边界。
- 小规模实验、错误注入和评测方式。

对 RepairPilot 的价值：

- V1.5：做简单、可读的 Agent 行为对照。
- V2：比较 JSON Tool Call 和代码式行动。
- V3：比较不同 Loop 的步数、成功率和成本。

不照搬：

- 不允许生成代码直接访问宿主机。
- 不把“代码执行能力”等同于“完整 Coding Agent”。

## 4. 按能力选择参考项目

| RepairPilot 能力 | 首选参考 | 次要参考 |
|---|---|---|
| Agent Loop 与停止条件 | learn-claude-code | smolagents、hello-agents |
| Tool Registry 与 Schema | nanobot | OpenAI Agents SDK、PydanticAI |
| Context Compaction | learn-claude-code | Aider、nanobot |
| 代码检索与 Repo Map | Aider | all-in-rag、SWE-agent |
| Patch 与测试循环 | SWE-agent | Aider、OpenHands |
| Sandbox 与 Workspace | OpenHands | OpenAI Agents SDK、smolagents |
| 人工审批与恢复 | OpenAI Agents SDK | LangGraph、learn-claude-code |
| Trace 与控制面 | OpenHands | OpenAI Agents SDK、nanobot |
| 评测与基线 | SWE-agent | PydanticAI、hello-agents、all-in-rag |
| Provider 与类型边界 | PydanticAI | nanobot |
| MCP 与扩展 | nanobot | learn-claude-code、OpenAI Agents SDK |

## 5. 按版本应用

### V1：已完成

V1 已依据这些机制完成核心 Harness。本目录不要求回头重写 V1，除非后续评测发现核心缺陷。

### V1.5：控制面、审批和恢复

优先阅读：

1. OpenAI Agents SDK：HITL、RunState、Trace、Guardrail。
2. LangGraph：checkpoint、interrupt、resume。
3. OpenHands：控制面和 Workspace UI。
4. Aider：Patch 和 Git 交互。
5. SWE-agent：Tool Trace 和失败分类。

建议产出：

- Approval、Interrupt 和 Resume 对照表。
- SSE 事件与 RunState 映射。
- 控制台页面和 Trace 层级设计。

### V2：扩展能力

优先阅读：

1. Aider：Repository Map 和 Edit Format。
2. nanobot：Provider、MCP 和执行策略。
3. learn-claude-code：Hooks、Skills、MCP。
4. all-in-rag：BM25、Rerank、引用和评测。
5. OpenAI Agents SDK：Tool Guardrail 和 MCP 生命周期。

建议产出：

- Tool/Provider 扩展契约。
- 检索 Bad Case 报告。
- Hook、Skill 和 MCP 的安全边界。

### V3：可靠性与高级 Agent

优先阅读：

1. SWE-agent：真实任务评测和 ACI。
2. OpenAI Agents SDK：Sandbox、持久化和长任务。
3. learn-claude-code：Subagent 和 Goal Loop。
4. LangGraph：持久执行和状态分支。
5. hello-agents：单/多 Agent 对照和评估。

建议产出：

- 50～100 个任务的可靠性报告。
- Subagent 收益/成本对照。
- Fault injection 和恢复报告。

## 6. 直接复用判断

### 优先独立实现

- Agent Loop。
- 状态机。
- Event 和 Checkpoint Schema。
- Tool Policy。
- Context Compaction。
- Patch 和测试反馈循环。

这些是 RepairPilot 的核心学习价值和作品差异点，直接复制会削弱项目可信度。

### 可以小范围复用

仅限 MIT/Apache 项目中独立、依赖清晰且带测试的小模块：

- 小型 Schema 工具。
- 纯函数工具。
- 通用日志格式化。
- 小范围测试夹具。
- 成熟的 OpenAPI 或 UI 基础配置。

复用必须记录 commit、文件来源、许可证、修改和测试。

### 禁止整体复制

- 整个 OpenHands 平台。
- 整个 nanobot 框架。
- 整个 LangGraph 状态机。
- 整套 Aider CLI。
- 整套 SWE-agent Benchmark Runner。
- 非商业教材的正文、代码和图片。

## 7. 推荐学习输出

每次深入参考一个项目时，至少产出：

1. 该项目的核心请求/运行链路图。
2. 与 RepairPilot 相同能力的差异表。
3. 可借鉴的最小机制。
4. 不采用的部分及原因。
5. 许可证和固定 commit。
6. 适用版本与预期测试。

学习结果应回写到当前阶段设计或 ADR，不复制上游 README 作为项目文档。
