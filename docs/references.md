# 参考项目与复用边界

> 本页保留外部思想来源、许可证和复用约束；不复制上游完整实现。

## 核心参考

| 项目 | 许可证 | 主要参考 |
|---|---|---|
| [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code/tree/448c75bb596917ad196cc1fb7558f459c5c50fdd) | MIT | Agent Loop、Tool Registry、权限、Context、Checkpoint |
| [nanobot](https://github.com/HKUDS/nanobot) | MIT | Provider、Tool Policy、Session、错误映射和测试工程 |
| [hello-agents](https://github.com/datawhalechina/hello-agents) | CC BY-NC-SA 4.0 | Agent/Harness 概念、RAG、评估和多 Agent 对照 |
| [OpenHands](https://github.com/OpenHands/OpenHands) | MIT | 控制面、Workspace、Sandbox、Event 和控制台 |
| [all-in-rag](https://github.com/datawhalechina/all-in-rag) | CC BY-NC-SA 4.0 | 检索、Rerank、引用、拒答和检索评测 |

## 补充参考

| 项目 | 许可证 | 主要参考 |
|---|---|---|
| [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) | MIT | Human-in-the-loop、RunState、Trace、Guardrail |
| [SWE-agent](https://github.com/SWE-agent/SWE-agent) | MIT | ACI、真实仓库任务、SWE-bench 风格评测和失败分析 |
| [Aider](https://github.com/Aider-AI/aider) | Apache-2.0 | Repository Map、Edit Format、Git 工作流和 Token 取舍 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | MIT | Durable Execution、Checkpoint 和 Interrupt/Resume 对照 |
| [PydanticAI](https://github.com/pydantic/pydantic-ai) | MIT | 强类型 Agent、Tool 和测试设计 |
| [smolagents](https://github.com/huggingface/smolagents) | Apache-2.0 | 极简 Agent Loop、CodeAgent 和 ToolCallingAgent 对照 |
| [SQL Agent](https://github.com/renshengkuduan-go/sql-agent) | Apache-2.0 | 权限感知检索、证据优先推进、执行前重新校验、结果记忆准入和分项评测 |

说明：用户提供的 On-call Agent 截图未找到可公开核验的对应仓库，只作为
Trigger/Ticket、记忆准入和动作授权的机制资料；不把截图中的项目名称、指标或个人责任
写成 CodeTurn 事实。

## learn-claude-code 长期设计参考

固定参考：

- 仓库：[shareAI-lab/learn-claude-code](https://github.com/shareAI-lab/learn-claude-code)
- 固定提交：`448c75bb596917ad196cc1fb7558f459c5c50fdd`
- 许可证：MIT，Copyright (c) 2024 shareAI Lab
- 定位：MIT 许可的 Agent Harness 教学实现，不是 Claude Code 官方源码。

后续 Agent Runtime、Tool Calling、权限、Hook 和 Context Compaction 设计必须优先对照以下
章节，并在设计中记录 `采用 / 改写 / 不采用` 及理由：

| 章节 | 可借鉴设计 | CodeTurn 采用边界 |
|---|---|---|
| [s01 Agent Loop](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/s01_agent_loop/code.py) | Model → Tool → Observation → Model 的稳定循环 | 保留现有 Event、预算、取消、租约和终态语义，不退回内存消息循环 |
| [s02 Tool Use](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/s02_tool_use/code.py) | Provider 原生 `tool_use/tool_result`、JSON Schema、多 Tool Call、Registry 分发 | 领域层使用 Provider-neutral 内容块；OpenAI 兼容层使用 `tool_calls/tool_call_id`；Call/Result 必须始终成对 |
| [s03 Permission](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/s03_permission/code.py) | 硬拒绝 → 上下文规则 → 显式审批的分层闸门 | 采用分层顺序，不复制字符串 deny-list；继续使用现有 Capability、Policy、Workspace 和审批事实 |
| [s04 Hooks](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/s04_hooks/code.py) | UserPromptSubmit、PreToolUse、PostToolUse、Stop 扩展点 | 只在有具体需求时引入；扩展必须可审计、可重放、幂等，不能绕过 Policy 或 Event |
| [s08 Context Compact](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/s08_context_compact/code.py) | 大结果转存、历史裁剪、旧结果缩短、摘要、当前请求单独保留 | 采用无损优先的分层压缩和 Tool Pair 边界保护；Token/数据库测量替代教学字符阈值 |
| [Tool Pair 测试](https://github.com/shareAI-lab/learn-claude-code/blob/448c75bb596917ad196cc1fb7558f459c5c50fdd/tests/test_compaction_tool_pairs.py) | 裁剪、摘要和 reactive compact 不得产生孤立 Tool Result | 作为 Function Calling 与 B02 的强制回归测试类别 |

长期设计原则：

1. 模型决定行动，Harness 执行并强制权限、边界和审计。
2. Tool Call 与 Tool Result 必须共享稳定 ID，并在保存、压缩、恢复和重放中保持配对。
3. 一个模型响应可以包含多个 Tool Call；副作用操作默认按原顺序串行，只有明确无副作用的
   操作才允许在 Policy 批准后并行。
4. 未知工具、非法参数和 Tool 执行失败应形成结构化错误 Observation，让模型修正，而不是
   伪造成功或静默重试。
5. 大输出先落 Artifact，模型上下文只保留有界预览、摘要和引用。
6. 压缩优先使用确定性、可恢复操作；只有仍超限时才调用模型摘要。
7. 本轮用户目标、早期约束、已确认决定和未完成状态必须独立保留。
8. Hook、Skill、MCP 和 Provider 扩展不能提升 Capability、跳过审批或创建第二套执行事实源。

不采用：

- 不复制教学级正则 deny-list、无沙箱 Bash 或任意 Python Hook 回调作为生产安全边界。
- 不因借鉴 Agent Loop 而弱化现有 Event、Checkpoint、Lease、Workspace、Sandbox、幂等和恢复。
- 不在当前允许范围外引入 Subagent、Agent Teams、Task System、Cron、Workflow Runtime 或
  MCP/Skill 实现；这些章节只作为后续阶段的设计资料。
- 不把上游 README、测试数量或示例能力写成 CodeTurn 的已有能力或验证结果。
- 复制上游源代码或实质部分时必须保留 MIT 版权与许可声明，固定提交，更新
  `THIRD_PARTY_NOTICES.md` 并补充行为测试。

## ydflow 工程参考

以下项目仅做只读核对，不运行其完整测试，也不转化为 CodeTurn 的生产事实：

| 项目 | 核对 commit | 参考 |
|---|---|---|
| [Trail](https://github.com/ydflow/Trail) | `2414d9bf00bba71459fca693594461dd5d1e487e` | Checkpoint 完整性、能力注册、证据链和分层评测 |
| [ResearchTrail](https://github.com/ydflow/research-trail) | `d06c7f927d9d77407c9456fff8f396c88fb0e177` | 持久化、恢复状态和 generation fence |
| [Incident Response Agent](https://github.com/ydflow/incident-response-agent) | `82e0d04adbf99f9793deeb60cc5dcddf0bf7a4ef` | Evidence-first、fail-closed 审批和只读 Replay |

许可证核对：

- Trail 和 ResearchTrail 快照中未看到根目录许可证文件，只吸收概念、接口形态和测试方法。
- Incident Response Agent 为 MIT，NOTICE 声明运行时基础来自 MiniClaw；仍不复制完整实现。
- 所有直接代码复用都必须固定 commit、核对 LICENSE/NOTICE、更新
  `THIRD_PARTY_NOTICES.md` 并补行为测试。

## 借鉴原则

CodeTurn 优先独立实现：

- Agent Loop 和停止条件。
- Session/Turn 状态机。
- Event、Checkpoint 和恢复契约。
- Tool Policy 和审批。
- Context Compaction。
- Patch 与测试反馈循环。
- Repository 检索评测。

这些是项目的核心学习价值和差异化，不复制完整框架。

## 复用等级

1. **概念级**：重写实现，在设计或代码注释中注明来源。
2. **接口与测试级**：参考机制，不复制大段实现。
3. **小范围代码级**：仅限 MIT/Apache 的独立小模块，固定 commit、保留许可证和测试。
4. **禁止**：复制 CC BY-NC-SA 项目代码/正文、完整 Agent 平台、完整状态机或不明许可证代码。

## 不采用

- 不围绕 OpenHands、nanobot、LangGraph 或 Aider 包一层 UI 替代自己的 Runtime。
- 不引入 Trail 的金融领域模型、Electron IPC 或数据源。
- 不引入 Incident Agent 的故障领域和模拟处置执行器。
- 不以多 Agent 或 RAG 替代单 Agent 的可靠执行闭环。
- 不把外部项目 README、测试数字或发布状态写成 CodeTurn 的验证事实。

