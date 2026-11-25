# RepairPilot 分版本迭代架构设计

> 状态：v1，等待用户评审
> 日期：2026-11-25
> 适用范围：RepairPilot 全部版本
> 目标：用四个可独立发布的版本形成较完善的 Coding Agent Harness

## 1. 最终目标

RepairPilot 面向 Python 小型仓库，完成从失败测试到可验证补丁的 Agent 闭环。

最终系统需要同时具备：

- 可运行的 Agent Loop。
- 可扩展的工具和模型。
- 可恢复的执行状态。
- 可观察、可操作的控制面。
- 隔离且可审计的 Workspace。
- 可重复的任务评测。
- 通过实际评测证明的扩展能力。

目标不是复刻 Claude Code、nanobot 或 OpenHands，而是构建一个理解并验证这些项目关键机制的独立实现。

## 2. 四个实质版本

| 版本 | 定位 | 核心问题 | 预计有效开发时间 |
|---|---|---|---:|
| V1 | Core Harness | Agent 能否自主完成一次可验证修复并安全恢复 | 6～8 周 |
| V1.5 | Operable Harness | 用户能否观察、审批、取消、恢复和回放运行 | 3～4 周 |
| V2 | Extensible Harness | 新模型、工具、检索和协议能否不修改核心 Loop | 4～6 周 |
| V3 | Reliable Agent | 复杂上下文、Subagent、并发和故障下是否仍可靠 | 4～6 周 |

总计约 17～24 个有效开发周。

每个版本必须能独立运行、测试和演示。后续版本不能成为前一版本运行的必要条件。

## 3. 跨版本基础架构

```text
CLI / Web Console
        |
        v
Application Services
        |
        v
Agent Runtime
  - Loop
  - Context Builder
  - Context Compactor
  - Action Parser
  - Stop Policy
        |
        +----> Domain Contracts
        |
        +----> Ports
                 |
                 +----> Model Provider
                 +----> Workspace Provider
                 +----> Sandbox Provider
                 +----> Event Store
```

基础设施：

- 模块化单体。
- Domain 和 Runtime 不依赖 FastAPI、SQLAlchemy 或 Docker。
- PostgreSQL 保存 Run、Event、Checkpoint 和 Artifact 元数据。
- Docker 提供隔离 Workspace。
- 所有高风险扩展通过 feature flag 和 Port 接入。

## 4. V1：Core Harness

### 4.1 目标

证明 Agent 能够：

- 理解失败测试与用户问题。
- 搜索和读取代码。
- 调用补丁与测试工具。
- 根据测试结果继续修复。
- 在预算内停止。
- 从检查点恢复而不会重复副作用。

### 4.2 功能范围

必须实现：

- 单 Agent Loop。
- 结构化 Action 和明确停止条件。
- Mock Provider 和 OpenAI-compatible Provider。
- Tool Registry 与参数 Schema。
- `list_files`、`search_code`、`read_file`、`apply_patch`、`run_tests`、`git_diff`。
- Docker Workspace 和路径/命令权限。
- Context Builder。
- 基础 Context Compaction。
- Event Log、Step 和 Checkpoint。
- CLI 主入口。
- FastAPI 基础运行与查询接口。
- 20 个 Python 修复任务、Mock 回归和真实模型评测入口。

### 4.3 技术栈

| 层 | 技术 |
|---|---|
| 语言 | Python 3.14 |
| 数据契约 | Pydantic 2、pydantic-settings |
| HTTP | httpx |
| API | FastAPI、Uvicorn |
| 数据库 | PostgreSQL |
| ORM/迁移 | SQLModel、SQLAlchemy、Alembic |
| 沙箱 | Docker Engine/CLI、隔离临时 Workspace |
| 进程和文件 | Python `subprocess`、`pathlib`、Git CLI |
| 测试 | pytest |
| 质量 | Ruff、ty、Pyright、import-linter |
| CLI | Typer |

### 4.4 架构重点

- `runtime/loop.py` 只负责状态推进，不负责数据库和 Docker。
- `tool_dispatcher.py` 统一完成 Schema、权限、执行和 Observation。
- `context_compactor.py` 产生显式压缩事件。
- `checkpoint.py` 保存恢复所需的最小状态。
- `EventStore` 支持追加 Event 和读取最新 Checkpoint。
- CLI 与 API 共享同一个 Application Service。

### 4.5 学习与复用来源

| 来源 | 学习内容 | 复用策略 |
|---|---|---|
| learn-claude-code | Agent Loop、工具错误回填、权限、上下文压缩、检查点 | MIT；可复用小型首尾机制，登记来源 |
| nanobot | Provider、Tool Registry、Session、Execution Policy 分层 | MIT；优先参考接口与测试，不整体引入框架 |
| hello-agents | ReAct、Plan、Reflection、Loop 和停止条件 | CC BY-NC-SA；学习概念并重新实现 |
| all-in-rag | 上下文检索、结果筛选和评测方法 | CC BY-NC-SA；只重实现通用方法 |
| OpenHands | Workspace、Sandbox、运行状态和事件边界 | MIT；学习边界设计，不复刻平台 |

### 4.6 退出门禁

- 主流程在 Mock Provider 下完全离线、确定性通过。
- 真实 Provider 至少完成一组端到端运行。
- 一次修复任务能从失败测试推进到测试通过。
- 杀掉 Run 后可恢复，已完成工具不重复执行。
- 所有文件修改只在临时 Workspace。
- 路径越界、非法命令和未知工具均被拒绝。
- 20 个任务均有运行结果和失败分类。

## 5. V1.5：Operable Harness

### 5.1 目标

把 V1 从 CLI Harness 变为可观察、可操作、可演示的 Agent 系统。

### 5.2 功能范围

- SSE 事件流。
- React 控制台。
- Run 列表和详情。
- Agent 时间线。
- Tool Call、Observation、错误和耗时展示。
- Patch 与 Git Diff 查看。
- 测试命令和测试结果展示。
- 人工审批。
- 取消、恢复和重跑。
- 事件回放。
- 运行中的预算和进度。
- 桌面与移动端基本适配。

### 5.3 技术栈

| 层 | 技术 |
|---|---|
| 事件流 | SSE，后续如有双向控制需求再评估 WebSocket |
| 前端 | React 19、TypeScript、Vite |
| 数据请求 | TanStack Query |
| 路由 | TanStack Router |
| UI | Tailwind CSS、Radix UI、Lucide |
| API 客户端 | OpenAPI 生成客户端 |
| 前端测试 | Vitest、Testing Library |
| 浏览器测试 | Playwright、axe |
| 后端 | 延续 V1，不更换核心 Runtime |

### 5.4 架构重点

- UI 只消费受控公开事件，不读取内部 Python 对象。
- SSE 事件与持久化 Event 使用同一映射层。
- 审批状态来源于数据库，不依赖前端内存。
- 控制面隐藏 Prompt、密钥和完整环境变量。
- 任何取消或恢复必须可追溯到 Run 和 Event。

### 5.5 学习与复用来源

| 来源 | 学习内容 | 复用策略 |
|---|---|---|
| OpenHands | Conversation、Workspace、事件流和控制面边界 | MIT；可参考状态模型和 UI 结构，不复制大型应用 |
| nanobot | Session、运行状态和错误映射 | MIT；参考数据边界和测试方式 |
| learn-claude-code | 权限交互、运行状态和任务视图 | MIT；可借鉴小型交互协议 |
| hello-agents | Memory 与 Context 的展示边界 | CC BY-NC-SA；概念学习 |
| all-in-rag | 证据展示、引用与检索结果解释 | CC BY-NC-SA；重新实现 |

### 5.6 退出门禁

- 用户可从浏览器发起、观察、审批、取消和恢复 Run。
- SSE 断线后可通过 REST 重新加载完整状态。
- Patch、测试和 Trace 可查看。
- 前端不泄漏内部 Prompt 或密钥。
- Vitest、Playwright 和 axe 通过。
- 关闭前端后，CLI 和 API 仍可独立工作。

## 6. V2：Extensible Harness

### 6.1 目标

证明新增模型、工具、检索和协议不需要修改核心 Agent Loop。

### 6.2 功能范围

- Hook 机制。
- 标准化 Skills 加载。
- MCP Client 和工具池。
- 多 Provider 注册与路由。
- Provider fallback 和错误映射。
- 代码仓库 BM25 检索。
- 可选 Embedding 和 Rerank。
- 检索引用和结果归因。
- Tool/Event/Checkpoint Schema 版本兼容。
- 扩展契约测试。
- 新工具示例和开发者文档。

### 6.3 技术栈

| 能力 | 技术 |
|---|---|
| Hooks | 进程内事件 Hook 协议，不引入事件总线 |
| Skills | Markdown/YAML 元数据与按需加载器 |
| MCP | MCP Python SDK；工具仍经过本地 Policy |
| Provider | Provider Registry、httpx、OpenAI-compatible 协议 |
| 检索 | Python BM25/字符 n-gram 基线、可选 Embedding |
| 向量扩展 | 只在评测证明需要后引入，优先轻量本地索引 |
| API | OpenAPI、版本化 Schema |
| 测试 | Contract Tests、Schema Snapshot、扩展示例测试 |

### 6.4 架构重点

- Hook 不得绕过 Tool Policy。
- Skill 只提供方法或领域知识，不能提升权限。
- MCP 工具必须被包装成统一 Tool Contract。
- 新 Provider 必须通过相同 Agent Protocol 测试。
- 检索结果进入上下文前必须筛选、引用和截断。
- 所有扩展默认关闭，回退路径完整可用。

### 6.5 学习与复用来源

| 来源 | 学习内容 | 复用策略 |
|---|---|---|
| learn-claude-code | Hooks、Skills、MCP、渐进披露和 Schema | MIT；可小范围复用经隔离的协议实现 |
| nanobot | Provider Registry、MCP 生命周期、Execution Policy | MIT；优先借鉴并补独立测试 |
| all-in-rag | BM25、查询构建、Rerank、引用和检索评测 | CC BY-NC-SA；概念与算法学习，独立实现 |
| hello-agents | Tool、Memory、MCP 与单/多 Agent 边界 | CC BY-NC-SA；概念学习 |
| OpenHands | 客户端与远程工具/Agent 的边界 | MIT；只借鉴协议分层 |

### 6.6 退出门禁

- 新增一个 Provider 或 Tool 时无需修改 Loop。
- MCP 关闭时 V1.5 路径完全可用。
- Skills 和 Hooks 不能绕过安全策略。
- 检索有独立评测和 Bad Case 分析。
- 所有扩展契约有版本和兼容性测试。

## 7. V3：Reliable Agent

### 7.1 目标

在复杂上下文、并发、故障和更长任务中验证可靠性，并选择性引入高级 Agent 能力。

### 7.2 功能范围

- Subagent 探索和审查。
- Goal Loop 和完成验证。
- 后台长任务。
- 并发 Run 和资源配额。
- 数据库任务领取与租约。
- 更强的 Sandbox 隔离和清理。
- Prompt Injection 防护。
- Token、成本、时间和并发预算。
- 50～100 个评测任务。
- 单 Agent、Subagent、固定脚本和单 Prompt 对照。
- 故障注入、压力测试和恢复实验。
- 可选远程执行器。

### 7.3 技术栈

| 能力 | 技术 |
|---|---|
| 后台任务 | PostgreSQL 任务表与 `SKIP LOCKED` 领取，必要时再评估独立队列 |
| 并发 | 租约、幂等键、乐观版本和资源配额 |
| Subagent | 独立上下文、受限工具集、结构化结果回传 |
| Goal Loop | 验收命令、测试状态和完成判定器 |
| Sandbox | Docker 资源限制、网络禁用、非 root、Workspace 清理 |
| 安全 | 路径和命令策略、Prompt Injection 测试、敏感数据扫描 |
| 可观测性 | 结构化 Trace、指标、失败分类和运行报告 |
| 远程执行 | 只在本地沙箱评测稳定后评估 |

### 7.4 学习与复用来源

| 来源 | 学习内容 | 复用策略 |
|---|---|---|
| learn-claude-code | Subagent、Agent Teams、Goal Loop、后台与持久任务 | MIT；优先复用小型机制，不复制完整团队运行时 |
| nanobot | 长运行进程、Session、任务边界和 Provider 扩展 | MIT；参考工程边界 |
| OpenHands | Docker Sandbox、自动化、远程执行和控制面 | MIT；只借鉴边界，不建设大型后端平台 |
| hello-agents | 单/多 Agent 对照、BFCL/GAIA、评测方法 | CC BY-NC-SA；重实现评估与实验 |
| all-in-rag | 大规模检索、引用、评估和失败归因 | CC BY-NC-SA；重实现评测管线 |

### 7.5 退出门禁

- Subagent 只有在对照实验证明收益后启用。
- 并发 Run 不重复执行同一任务或工具副作用。
- 长任务可取消、恢复和清理。
- 50～100 个任务报告可复现。
- 所有安全策略通过故障和对抗测试。
- 多 Agent 无收益时保留为实验特性或删除。
- 项目文档明确本地评测结论，不声称生产上线。

## 8. 版本兼容原则

- 每个版本必须保留上一版本的核心路径。
- 新能力默认关闭。
- Event、Action、Tool 和 Checkpoint Schema 版本化。
- V2/V3 可读取旧版本的未完成 Run，或明确拒绝并给出迁移方式。
- 控制面只依赖公开协议，不直接依赖运行时内部状态。
- 任何破坏性变更必须有 ADR 和迁移测试。

## 9. 参考项目和许可证

许可证事实与复用流程以 [reference-learning-and-reuse.md](../../engineering/reference-learning-and-reuse.md) 为准。

概述：

- `learn-claude-code`、`nanobot`、`OpenHands`：MIT，可在保留许可证和版权声明的前提下小范围复用。
- `hello-agents`、`all-in-rag`：CC BY-NC-SA 4.0，不直接复制代码、正文或图片，优先独立重实现。
- 不复制 MindBridge 的实现代码。
- 所有直接复用必须记录固定 commit、源文件、许可证、修改内容和归属。

## 10. 功能准入规则

任何功能进入下一版本前必须回答：

1. 它解决哪个已复现的问题？
2. 属于哪个 Port 或扩展边界？
3. 它是否会修改核心 Loop 和状态语义？
4. 如何测试失败路径？
5. 如何关闭并回退？
6. 增加了多少延迟、Token、成本和故障面？
7. 哪个评测或对照组可以证明它值得保留？

不能回答的问题不进入实现。

## 11. 当前阶段

当前只完成架构与约束阶段。

下一步应先评审本设计，再单独编写 V1 的逐任务实施计划。V1 计划获批准前，不生成业务代码和依赖。
