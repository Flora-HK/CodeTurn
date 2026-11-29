# RepairPilot 开发进度

> 本文件是唯一当前进度快照，原地更新。
> 最后更新：2026-11-29
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> V1-01 前置基线提交：`72c89e3`

## 当前状态

- 已完成：项目仓库、长期工程约束、四版本架构、V1-01 工程骨架、V1-02
  Domain 与协议、V1-03 Mock Agent Loop、V1-04 Tool Registry、V1-05 Workspace
  与 Sandbox、V1-06 Context Compaction、V1-07 Event/Checkpoint/Resume、
  V1-08 CLI 与基础 API、V1-09 评测与 V1 发布。
- 当前阶段：V1 已完成；V1.5 进行中，控制面与审批后端闭环已实现。
- 开发流程：已启用 L0/L1/L2 任务分级；新任务不再默认创建独立设计、计划和阶段报告，
  按风险和契约影响选择验证档位。
- 业务代码：领域契约、状态机、完整事件联合、Checkpoint、四个 Port Protocol，
  以及确定性 Mock Provider、ActionParser、ContextBuilder、StopPolicy、EventJournal
  、单 Run Agent Loop、Tool Registry、临时 Git Workspace、六个真实 Handler、
  Docker Sandbox、路径策略、Artifact、Context Compaction、PostgreSQL 持久化、
  执行租约、Workspace 重连、单 Run 恢复、共享 Run Application Service、CLI/API、
  认证、幂等、协作取消、独立持久 Artifact Root、OpenAI-compatible Provider、
  20 个确定性任务和 B0/B1/B2 评测报告；V1.5 进程内异步启动、START_RUN 幂等、
  安全关闭、持久 Event SSE、审批脱敏预览、批准/拒绝及跨进程恢复。
- 依赖环境：项目 `.venv` 已通过 uv 创建，依赖已锁定。
- 当前验证：unit + contract + component 共 `360 passed, 1 skipped`；
  Integration 共 `26 passed`（包含当前配置启用的真实模型验收）；
  Mock 评测 60/60；Ruff、ty、Pyright、import-linter 和 Alembic 通过。
- 完成标记：轻量标签 `v1.01-foundation`、`v1.02-domain-protocols`、
  `v1.03-mock-agent-loop`、`v1.04-tool-registry` 和
  `v1.05-workspace-sandbox`、`v1.06-context-compaction`、
  `v1.07-event-checkpoint-resume`、`v1.08-cli-and-api`、`v1.09-v1-release`
  分别指向对应阶段最终提交。

## 当前 V1 阶段

| 阶段 | 状态 | 产物 |
|---|---|---|
| V1-01 工程骨架与质量门禁 | 已完成 | [阶段报告](../stages/v1-01-foundation.md) |
| V1-02 Domain 与协议 | 已完成 | [阶段报告](../stages/v1-02-domain-protocols.md) |
| V1-03 Mock Agent Loop | 已完成 | [阶段报告](../stages/v1-03-mock-agent-loop.md) |
| V1-04 Tool Registry | 已完成 | [阶段报告](../stages/v1-04-tool-registry.md) |
| V1-05 Workspace 与 Sandbox | 已完成 | [阶段报告](../stages/v1-05-workspace-sandbox.md) |
| V1-06 Context Compaction | 已完成 | [阶段报告](../stages/v1-06-context-compaction.md) |
| V1-07 Event/Checkpoint/Resume | 已完成 | [阶段报告](../stages/v1-07-event-checkpoint-resume.md) |
| V1-08 CLI 与基础 API | 已完成 | [阶段报告](../stages/v1-08-cli-and-api.md) |
| V1-09 评测与 V1 发布 | 已完成 | [阶段报告](../stages/v1-09-evaluation-and-release.md) |

## 已知风险

- Sandbox 镜像不自动安装 Workspace 第三方依赖，只覆盖 Python/pytest Mini 仓库。
- Artifact 文件与数据库元数据不是同一事务，可能产生孤儿文件。
- Artifact Root 已有本地持久化，但尚未实现保留期、删除和远程对象存储。
- Token 估算为供应商无关近似；摘要只保留结构化事实，不推断隐含计划。
- 真实 Provider 只在配置完整时注册；模型服务差异仍需 Profile 配置。
- Mock B1/B2 使用固定动作，不代表智能能力；B0 是 Oracle 管线基线。
- 已有 SSE 和审批恢复，但没有浏览器控制台或持久后台任务。
- Action、Event 和 Checkpoint Schema 已锁定；字段变化必须显式更新快照并审查兼容性。
- 取消是协作式安全点停止，不会强杀正在执行的模型或 Docker 命令。
- 幂等强语义面向单 worker；跨进程未完成记录返回冲突，不启动第二次执行。
- 异步启动仍是进程内 Task；服务异常退出后不会自动接管，需等待租约过期并显式恢复。
- JSON 日志格式与脱敏函数已建立，但请求生命周期日志尚未接入。
- PostgreSQL 本地环境通过 `compose.yaml` 提供。
- 第三方直接复用尚未发生；如发生必须先更新 `THIRD_PARTY_NOTICES.md`。

## 下一步

1. 建立 React 控制台、Run 列表、时间线和证据查看。
2. 完成审批、取消、恢复、重跑交互及桌面/移动端浏览器验收。
3. 补齐 Playwright、axe 和 V1.5 发布门禁。
