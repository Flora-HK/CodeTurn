# RepairPilot 工程架构约束

> 状态：v0，架构设计中
> 适用范围：所有后续版本
> 变更要求：修改核心依赖方向、状态模型、存储模型或沙箱模型时新增 ADR

## 1. 产品边界

RepairPilot 是一个面向 Python 小型仓库的 Coding Agent Harness。

V1 的核心工作是让 Agent 在一个隔离 Workspace 内完成：

```text
问题理解 -> 代码检索 -> 上下文构造 -> 计划
-> 工具调用 -> 补丁修改 -> 测试反馈
-> 继续修复或停止 -> 输出证据
```

V1 不承担：

- 通用 Agent 平台。
- 多语言代码代理。
- 多 Agent 自由协作。
- 任意 MCP 插件市场。
- Electron 或完整 IDE。
- 生产级远程执行基础设施。

## 2. 架构风格

采用模块化单体和轻量六边形边界。

```text
API / CLI
    -> Application Services
        -> Runtime
            -> Domain Contracts
            -> Ports
    -> Adapters
        -> Model Provider
        -> Sandbox
        -> Event Store
        -> Workspace
```

### 2.1 依赖方向

- `domain` 只依赖 Python 标准库和纯数据校验库。
- `runtime` 可以依赖 `domain` 和 `ports`。
- `application` 可以依赖 `domain`、`runtime` 和 `ports`。
- `api` 和 `cli` 只依赖 `application`，可以依赖自身协议层。
- `adapters` 实现 `ports`，不能反向依赖 `api`。
- 任何基础设施对象不得泄漏进 `domain`。

违反依赖方向属于阻断性问题，应由架构测试或代码审查阻止。

### 2.2 只在易变边界定义 Port

V1-08 将易变的外部边界明确为：

- `ModelProvider`
- `SandboxProvider`
- `WorkspaceRuntime`
- `EventStore`
- `RunStore`
- `LeaseStore`
- `ArtifactStore`
- `IdempotencyStore`

模型边界使用通用 OpenAI-compatible Adapter；评测器复用 Workspace、Sandbox、Tool
Registry 和 AgentLoop，不复制生产 Loop。评测数据与报告是独立版本化产物。

`WorkspaceRuntime` 负责 Workspace 创建、销毁和恢复附着，取代早期只有
create/destroy 的 `WorkspaceProvider`。Run 投影、执行租约和 Artifact 持久化使用
独立 Port，避免把不同事务边界塞入 EventStore。HTTP 和 CLI 共享 Application
`RunService`；`composition.py` 是唯一 Adapter/Runtime 装配入口。

这些 Port 都只依赖 Domain 类型。不需要为普通纯函数、领域实体和内部服务创建抽象
接口；新增 Port 必须对应真实外部系统或独立恢复边界。

## 3. 逻辑模块

```text
src/repairpilot/
├── domain/          # Run、Step、Event、状态、错误、不变量
├── application/     # 启动、恢复、取消、审批和查询用例
├── runtime/         # Loop、Context、Action 解析、Tool 调度和停止策略
├── ports/           # 模型、沙箱、工作区和事件存储协议
├── adapters/        # 具体模型、数据库、Docker、Git、文件系统
├── api/             # FastAPI 路由和协议映射
├── cli/             # 运行、调试和评测入口
├── observability/   # 日志、Trace、指标和事件映射
└── config/          # 强类型配置与 feature flag
```

模块职责：

- `domain` 不执行 I/O。
- `runtime` 不直接访问数据库或宿主文件系统。
- `application` 负责用例级编排，不实现 Loop 细节。
- `adapters` 负责外部系统错误映射。
- `api` 保持薄层，不复制业务规则。

V1.5 的异步启动仍由 `application` 编排：Run 先持久化并取得租约，再交给受控进程内
Task 执行。`api/streaming.py` 只把持久 Event 映射为 SSE，不能成为第二事实源。
Process-local Task 不是持久任务队列；应用关闭后，未完成 Run 仍依赖租约、Checkpoint
和显式恢复。

审批决定也由 `application` 编排。`EventReplay` 从 Checkpoint 之后的原始 Action、
Policy 和审批 Event 重建待执行调用；`AgentLoop` 在批准后执行一次原工具，拒绝后只写
DENIED Observation。API 进程重启不改变该路径，Run 表不取代 Event Log 的事实源地位。

V1.5 只读控制台位于独立 `web/` React 应用，只消费公开 REST/SSE。它不读取 Python
内部对象或存储，不成为状态事实源；Vite 开发代理只解决本地同源访问。浏览器写入操作
留给后续切片，并继续使用认证、幂等和乐观版本契约。

## 4. 核心不变量

以下规则在所有版本中必须成立：

1. Agent Loop 必须有最大步数、Token、时间或成本预算中的明确限制。
2. 未知工具和非法参数不得进入工具实现。
3. 工具执行前必须经过权限和路径策略。
4. Agent 默认不得访问 Workspace 外的文件。
5. 模型调用期间不得持有数据库写事务。
6. 状态转换必须经过显式状态机，不能任意赋值。
7. 历史 Step 和 Event 不得被静默覆盖。
8. 恢复必须从持久化安全检查点继续，不能依赖进程内变量。
9. 工具结果进入上下文前必须有长度和字段边界。
10. 关闭新增 feature flag 后，旧路径必须仍可运行。

## 5. 状态与事件

系统采用：

```text
追加式 Event Log
+ 当前 Run 状态投影
+ 安全检查点
```

Event Log 是调试、审计和恢复的证据来源。Run 状态是可以从事件和检查点重建的投影。

事件和状态定义以 [agent-protocol.md](agent-protocol.md) 为准。

## 6. 事务和并发

- Run 创建、Step 追加和状态更新使用短事务。
- 跨模型或沙箱调用时不持有数据库事务。
- 工具执行使用幂等键或执行记录，恢复时不得重复产生相同副作用。
- 并发更新 Run 时使用乐观版本。
- 检查点更新与对应步骤完成记录保持可解释的一致性。

## 7. 配置和 Feature Flag

- 所有模型、沙箱、预算和安全配置使用强类型 Settings。
- 密钥只从环境或密钥系统读取。
- 新能力默认关闭，完成测试和评测后显式启用。
- 实验性 Provider、远程 Workspace 和多 Agent 不得成为核心路径硬依赖。

## 8. 扩展规则

- 第二种 Provider 出现后再完善 Provider 插件机制。
- MCP、Skills、Subagent 和 Agent Teams 只通过 ADR 和阶段计划引入。
- 新扩展必须证明它解决了当前评测中的真实失败，不以“业界流行”为理由加入。
- 扩展不得修改核心状态语义；若必须修改，先完成兼容性设计。

## 9. 文档与代码同步

修改以下内容时必须在同一变更中更新相应文档：

| 代码变化 | 同步文档 |
|---|---|
| 模块依赖方向 | `architecture.md` |
| Action、Event、状态或检查点 | `agent-protocol.md` |
| 工具权限、路径或命令规则 | `tools-and-sandbox.md` |
| 测试策略、评测指标或完成标准 | `testing-and-evaluation.md` |
| 阶段范围或后续能力 | `roadmap.md` |
| 开发流程或任务等级 | `development-workflow.md` |
| 重大架构选择 | `docs/adr/` |

文档中的运行命令和测试结论必须可从仓库直接复现。
