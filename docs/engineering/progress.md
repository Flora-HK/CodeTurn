# RepairPilot 开发进度

> 本文件是唯一当前进度快照，原地更新。
> 最后更新：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> V1-01 前置基线提交：`72c89e3`

## 当前状态

- 已完成：项目仓库、长期工程约束、四版本架构、V1-01 工程骨架、V1-02
  Domain 与协议、V1-03 Mock Agent Loop、V1-04 Tool Registry、V1-05 Workspace
  与 Sandbox、V1-06 Context Compaction。
- 当前阶段：V1-06 已完成；V1-07 Event/Checkpoint/Resume 实施计划已就绪，等待执行。
- 业务代码：领域契约、状态机、完整事件联合、Checkpoint、四个 Port Protocol，
  以及确定性 Mock Provider、ActionParser、ContextBuilder、StopPolicy、EventJournal
  、单 Run Agent Loop、Tool Registry、临时 Git Workspace、六个真实 Handler、
  Docker Sandbox、路径策略、本地 Artifact、确定性 Token 估算和 Context Compaction；
  没有数据库或持久化恢复。
- 依赖环境：项目 `.venv` 已通过 uv 创建，依赖已锁定。
- 测试基线：unit + contract + component 共 `225 passed, 1 skipped`；
  Docker Integration 共 `1 passed`；完整质量门禁通过。
- 完成标记：轻量标签 `v1.01-foundation`、`v1.02-domain-protocols`、
  `v1.03-mock-agent-loop`、`v1.04-tool-registry` 和
  `v1.05-workspace-sandbox`、`v1.06-context-compaction` 分别指向对应阶段最终提交。

## 当前 V1 阶段

| 阶段 | 状态 | 产物 |
|---|---|---|
| V1-01 工程骨架与质量门禁 | 已完成 | [阶段报告](../stages/v1-01-foundation.md) |
| V1-02 Domain 与协议 | 已完成 | [阶段报告](../stages/v1-02-domain-protocols.md) |
| V1-03 Mock Agent Loop | 已完成 | [阶段报告](../stages/v1-03-mock-agent-loop.md) |
| V1-04 Tool Registry | 已完成 | [阶段报告](../stages/v1-04-tool-registry.md) |
| V1-05 Workspace 与 Sandbox | 已完成 | [阶段报告](../stages/v1-05-workspace-sandbox.md) |
| V1-06 Context Compaction | 已完成 | [阶段报告](../stages/v1-06-context-compaction.md) |
| V1-07 Event/Checkpoint/Resume | 计划就绪 | [设计稿](../superpowers/specs/2026-11-28-v1-07-event-checkpoint-resume-design.md) / [实施计划](../superpowers/plans/2026-11-28-v1-07-event-checkpoint-resume.md) |
| V1-08 CLI 与基础 API | 未开始 | 等待前一阶段 |
| V1-09 评测与 V1 发布 | 未开始 | 等待前一阶段 |

## 已知风险

- Sandbox 镜像不自动安装 Workspace 第三方依赖，只覆盖 Python/pytest Mini 仓库。
- Artifact 仍是本地临时内容；数据库、EventStore/Checkpoint 持久化和恢复尚未实现。
- Token 估算为供应商无关近似；摘要只保留结构化事实，不推断隐含计划。
- 没有 Run API、CLI Run 命令、认证、审批交互或后台任务。
- Action、Event 和 Checkpoint Schema 已锁定；字段变化必须显式更新快照并审查兼容性。
- 当前只有存活检查，没有 readiness、认证或 Run API。
- JSON 日志格式与脱敏函数已建立，但请求生命周期日志尚未接入。
- PostgreSQL 的本地环境尚未在本仓库中建立。
- 第三方直接复用尚未发生；如发生必须先更新 `THIRD_PARTY_NOTICES.md`。

## 下一步

1. 用户确认 [V1-07 实施计划](../superpowers/plans/2026-11-28-v1-07-event-checkpoint-resume.md)。
2. 按 9 个任务顺序执行 TDD，每个任务独立提交。
3. 完成 PostgreSQL 恢复门禁、阶段报告和 `v1.07-event-checkpoint-resume` 标签后停止。
