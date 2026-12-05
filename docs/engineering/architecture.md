# CodeTurn 架构约束

> 状态：CodeTurn V1.5 已实现
> 唯一目标设计：`docs/superpowers/specs/2026-11-29-interactive-coding-agent-runtime-design.md`

CodeTurn 是模块化单体。依赖方向：

```text
API / CLI / Web
→ Application
→ Runtime + Domain
→ Ports
← Adapters / Composition Root
```

## 模块

- `domain`：Session、Turn、Message、Decision、Event、Checkpoint、Context、Workspace、
  Repository Map/Chunk/Search。
- `runtime`：TurnRunner、ContextPipeline、ToolRuntime、Compaction。
- `application`：SessionService、排队、审批、取消、恢复、投影。
- `ports`：模型、摘要、Workspace、Sandbox、Artifact、租约和扩展接口。
- `adapters`：PostgreSQL、Git、Docker、模型、文件工具、Repository 索引和 Artifact。
- `api`：Session REST/SSE 和公开投影。
- `web`：对话式 Session 工作台。

## 不变量

1. Session 是长期聚合；Turn 是一次用户请求的执行生命周期。
2. 一个 Session 同时只有一个活动 Turn，其余按 FIFO 排队。
3. Project Session 固定绑定仓库和持久 Workspace。
4. Workspace 跟随 Session，Sandbox 跟随 Tool Call。
5. Event 只追加，Session sequence 单调递增；Message/Turn/Trace 是投影。
6. 模型、Docker 和远程 Provider 调用期间不持有数据库写事务。
7. 未注册工具、非法参数、越权 Capability 和路径逃逸默认拒绝。
8. 终态 Turn 不可恢复；重试创建新 Turn。
9. 原始 Message、Event 和 Artifact 不因压缩删除。
10. 模型不能提升权限或绕过 Runtime 审批。
11. Repository 索引是 Workspace 的派生缓存；Repository Map 和检索片段始终是非可信证据，
    不能覆盖指令、策略或审批规则。

## 事务

- 创建 Session 和初始 Event。
- 用户 Message + QUEUED Turn + Events。
- Event + Message/Turn/Session 投影。
- 审批决定、Observation、Checkpoint 和终态收口。

外部调用在事务之间执行。恢复依赖 Event、Checkpoint、租约和工作区元数据，不依赖进程内
任务对象。
