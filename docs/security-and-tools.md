# 安全和工具

## 安全边界

- Agent 默认只能操作隔离 Workspace。
- 禁止读取宿主机凭证、`.env` 和 Workspace 外文件。
- 禁止路径穿越、绝对路径、Windows Drive、UNC、ADS 和符号链接逃逸。
- Docker 默认无网络、非 root、只读根文件系统。
- Tool 参数、响应大小和执行时间均有上限。
- `list_files` 默认只枚举一层；深度和递归必须显式声明。
- `glob` 和 `repository_overview` 用于避免无界递归列举整个仓库。
- 模型、Repository 和 Tool 输出始终是不可信数据，不能覆盖 System Instruction 或 Policy。
- Continuity Summary 与 Long-term Memory 是派生数据，不是系统指令、审批或 Capability。

## Tool Policy

| 工具 | 风险 | 默认策略 |
|---|---|---|
| `list_files` | READ | ALLOW |
| `glob` | READ | ALLOW |
| `repository_overview` | READ | ALLOW |
| `search_code` | READ | ALLOW |
| `search_repository` | READ | ALLOW |
| `read_file` | READ | ALLOW |
| `git_diff` | READ | ALLOW |
| `apply_patch` | WRITE | ASK |
| `run_tests` | PROCESS | ASK |

未注册工具、非法参数、越权 Capability 和非法路径默认拒绝。任意 Shell 不在当前范围。

## Tool 执行

```text
Tool Call
→ Registry
→ Pydantic Schema
→ Capability / Policy
→ Timeout / Cancellation
→ Workspace Adapter 或 Sandbox
→ 有界结果
→ Artifact
→ Observation
```

- 审批记录与原始 `tool_call_id`、参数 digest 和策略绑定。
- 批准后只执行一次，参数变化会拒绝执行。
- `TOOL_STARTED` 没有 `OBSERVATION_RECORDED` 时视为结果不确定，恢复不自动重放；
  `TOOL_FINISHED/FAILED` 单独存在也不能放行。
- Tool 失败产生稳定错误码，模型只能根据 Observation 决定下一步。

## Workspace

```text
CREATING → READY → UNAVAILABLE / DESTROYED / FAILED
```

- 从允许根目录内的 Git Commit 创建隔离 Snapshot。
- 移除 `origin`，跨 Turn 复用同一 Workspace。
- 来源仓库不修改。
- `allowed_paths` 非空时只能操作指定子树。
- Artifact 根目录必须位于 Workspace 根目录外。

日常测试使用独立的 `E:\Projects\codeturn-testbed` 来源仓库。开发 Session Snapshot 写入
`E:\Projects\codeturn-artifacts\dev\workspaces`，Artifact 写入
`E:\Projects\codeturn-artifacts\dev\artifacts`；E2E 使用独立 `e2e` 子树。来源仓库、开发快照、
E2E 快照和 Artifact 不应混用。

## Sandbox

默认限制：

- `--network none`
- 非 root 用户
- 只读根文件系统
- 仅挂载当前 Workspace
- CPU、内存、PID、文件大小、打开文件数和墙钟时间上限
- 丢弃 Capability
- `no-new-privileges`

测试命令只允许 Session 声明的 `pytest` 或 `python -m pytest` 前缀。目标参数不能注入新选项
或逃逸路径。原始 stdout/stderr 写入 Artifact，Observation 只保留受控摘要。

## Repository Search

`search_repository` 复用相同 Registry、Schema、Policy、预算、取消、Trace 和 Artifact：

- 参数：`query`、`limit`、`paths`、`language`、`include_tests`。
- 返回：文件/行号、符号、通道排名、降级状态和 Artifact 引用。
- 公开 Event 不返回源码 preview。
- 检索文本标记为 `untrusted_evidence=true`。
- 模型或 Rerank 不可用时可降级，但 degraded 结果不能作为完整质量门禁通过。

## Long-term Memory

- 所有 Memory API 使用现有 Operator Token；HTTP namespace 固定为 `user/local-operator`。
- 稳定 Project Identity 建立前拒绝 `project/*`，避免跨项目泄漏。
- `source_event_ids` 必须引用真实 Event；Assistant 自述和普通 Tool Output 不能自动成为
  verified memory。
- B02 关闭调用方自报的 `VERIFIED_EVIDENCE` Admission；`OPERATOR` 需要 Operator authority
  Event，`EXPLICIT_USER` 必须由用户消息正文直接支持。
- 临时 `this session/current task/本次会话/当前任务` 约束和 API key、Authorization、
  password、token 样式内容拒绝进入持久记忆。
- `SENSITIVE` 默认不参与 Search；Search 强制 namespace、`ADMITTED` 和当前 validity window。
- Memory Record 与审计 Event 在同一短事务中完成，Session sequence/version 使用 CAS。
- 公开 `MEMORY_ADMITTED/REVOKED` Event 只投影 metadata/source refs 白名单，不暴露 body、
  source hashes、Prompt、错误正文或宿主路径。
- 当前没有自动跨 Session Recall；Memory 不会进入 System Policy、Tool Policy、Capability
  或 Approval。B03 注入与权限对抗通过前必须保持关闭。

## 当前安全缺口

- B03-R1 已建立 13 个恶意 README、伪角色、路径、Approval、Memory 和公开投影 Case；
  Linux CI 已以 13×3 执行并 `PASS`。Windows 本地无法创建 symlink Fixture，保留
  `BLOCKED` 平台证据，不代表跳过 Security Case。
- B01 已用确定性 Provider 验证 8 个真实 OS 进程强杀恢复场景；真实模型长任务和 Docker
  容器编排器崩溃仍不在该矩阵内。
- Provider Tool Message 的跨服务兼容性仍需针对目标 Provider 做契约测试。
- 公开错误已改为安全错误码、固定消息和 Trace ID；Linux B03-R1 Gate 的 Public Canary
  Leak 为 0。
- B03 尚未验证恶意 Memory body、伪角色标记、跨 Session 自动召回和多操作员 namespace。
- B02 没有独立 verifier authority，`VERIFIED_EVIDENCE` 仍关闭。
- B03-R1 通过只授权进入 T10-A 设计；自动 Memory Recall 和 B03-R2 仍未通过。

