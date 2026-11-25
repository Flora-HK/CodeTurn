# RepairPilot V1 业务需求

> 状态：Draft，等待评审
> 日期：2026-11-25
> 版本目标：形成一个可运行、可恢复、可评测的 Python Coding Agent Harness
> 上游设计：`docs/superpowers/specs/2026-11-25-versioned-agent-architecture-design.md`

## 1. 背景

RepairPilot 不是通用 Agent 平台，也不是一次 Prompt 生成 Patch 的演示。

V1 必须证明：

- Agent 能通过多轮工具调用理解代码和测试失败。
- 每次模型动作都经过结构化解析和工具权限校验。
- 文件和命令只在隔离 Workspace 内执行。
- 长任务能够压缩上下文并保留继续执行所需的信息。
- 中断后能够从检查点恢复。
- 修复结果能通过独立测试和固定评测集验证。

## 2. 用户与使用方式

V1 面向单一开发者或本地操作员。

用户可以：

- 通过 CLI 对一个 Python 仓库发起修复任务。
- 通过本地 FastAPI 创建、查询、取消和恢复 Run。
- 查看 Event、工具调用、Artifact、Patch 和测试结果。
- 在 Mock Provider 下确定性运行。
- 使用真实 OpenAI-compatible 模型完成端到端运行。

V1 不提供多租户、团队协作和远程账户体系。

## 3. 核心用户故事

### US-01：发起修复

作为开发者，我希望给出仓库、任务描述和测试命令，让 Agent 在隔离 Workspace 中尝试修复失败测试。

验收：

- 创建 Run 后返回稳定 Run ID。
- 原仓库不被直接修改。
- 运行有最大 Step、Token、时间和工具调用预算。

### US-02：观察执行

作为开发者，我希望按顺序查看模型动作、工具调用、Observation、文件变化和测试结果。

验收：

- Event 可按键集或递增序号读取。
- 工具失败和模型失败有稳定错误码。
- 大段日志以 Artifact 保存，不无限写入事件正文。

### US-03：中断恢复

作为开发者，我希望进程中断后恢复同一未完成 Run。

验收：

- 从最新安全检查点继续。
- 已完成且可能产生副作用的工具不重复执行。
- 恢复产生显式 `RUN_RESUMED` 事件。

### US-04：验证修复

作为开发者，我希望得到可应用 Patch、测试证据和失败说明。

验收：

- Patch 只包含 Workspace 内允许文件的变更。
- 测试命令、退出码和关键输出可追溯。
- 模型声称完成但测试失败时，Run 不能标记成功。

### US-05：离线评测

作为项目学习者，我希望用固定任务比较不同 Agent 策略。

验收：

- Mock 结果确定性可复现。
- 真实模型运行记录模型、版本、温度、Token 和成本。
- 结果包含逐任务状态和失败分类。

## 4. 功能需求

| 编号 | 需求 | 优先级 |
|---|---|---|
| FR-01 | 支持 CLI 和本地 FastAPI 发起 Run | P0 |
| FR-02 | 支持 Mock 与 OpenAI-compatible Provider | P0 |
| FR-03 | 模型输出结构化 Action，不接受自由文本控制流 | P0 |
| FR-04 | 支持 Tool Registry、Schema 和权限决策 | P0 |
| FR-05 | 提供文件列表、搜索、读取、Patch、测试和 Git Diff 工具 | P0 |
| FR-06 | 所有文件和命令只在隔离 Workspace 内运行 | P0 |
| FR-07 | 支持最大 Step、Tool Call、Token、时间和无进展停止条件 | P0 |
| FR-08 | 支持 Context Builder 和显式 Context Compaction | P0 |
| FR-09 | 持久化 Event、Checkpoint 和 Artifact 元数据 | P0 |
| FR-10 | 支持取消和同一 Run 的中断恢复 | P0 |
| FR-11 | 提供稳定错误码和失败分类 | P0 |
| FR-12 | 提供 20 个确定性修复任务和基线评测入口 | P0 |
| FR-13 | 提供最小 CLI/API 文档和源码阅读证据 | P1 |

## 5. 非功能需求

### 5.1 安全

- 默认只监听 `127.0.0.1`。
- 非回环地址必须配置 Bearer Token。
- 文件路径相对 Workspace Root 解析，禁止越界和符号链接逃逸。
- 命令使用参数数组，经过白名单和超时控制。
- 不挂载宿主密钥、用户目录和 Docker Socket。

### 5.2 可维护性

- Domain 和 Runtime 不依赖 FastAPI、SQLAlchemy、Docker 或 httpx。
- 模型、沙箱、工作区和事件存储通过 Port 接入。
- 每次状态转换和工具调用有稳定契约。
- 关键行为使用确定性测试。

### 5.3 可恢复性

- 所有外部调用完成后先持久化结果，再推进下一 Step。
- 终态不可恢复；新的恢复请求必须创建新 Run 并引用原 Run。
- 恢复失败进入明确 `FAILED` 状态，不无限重试。

### 5.4 可观测性

- 日志至少包含 `request_id`、`run_id`、`step_sequence` 和 `event_type`。
- 日志不记录 API Key、完整 Prompt 和完整环境变量。
- 延迟和 Token 按 Run、Step、工具分别统计。

## 6. V1 明确不做

- 多 Agent、Subagent 和 Agent Teams。
- MCP、Hooks 和 Skills。
- 浏览器控制台和 SSE。
- Embedding、向量数据库和 Rerank。
- 多语言仓库。
- 远程执行器、Kubernetes 和云部署。
- 自动创建 PR。
- 对用户原仓库直接提交。

## 7. V1 端到端验收

V1 完成时必须能够执行以下闭环：

1. 准备一个带有失败测试的 Python Fixture 仓库。
2. 创建一个 Run，指定任务和测试命令。
3. Agent 搜索并读取相关代码。
4. Agent 在 Workspace 内应用补丁。
5. Agent 运行测试并读取失败或成功结果。
6. Agent 在预算内继续修复或结束。
7. 测试通过后生成 Patch、测试证据和运行摘要。
8. 原仓库未被修改。
9. 中断并恢复 Run 后不重复副作用。
10. Evaluation Runner 输出 20 个任务的结果和失败分类。

## 8. 完成标准

- Mock Provider 的完整 Loop 可确定性运行。
- 真实 Provider 至少完成一个修复任务。
- 主流程测试、契约测试和沙箱集成测试通过。
- 非法路径、未知工具和非法命令被拒绝。
- Event 和 Checkpoint 能重建可继续运行的 Run。
- 20 个任务有结果报告。
- README、运行命令、评估报告和源码阅读指南可复现。
- 不声称生产可用或真实业务收益。
