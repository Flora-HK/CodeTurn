# RepairPilot 开发进度

> 本文件是唯一当前进度快照，原地更新。
> 最后更新：2026-11-27
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> V1-01 前置基线提交：`72c89e3`

## 当前状态

- 已完成：项目仓库、长期工程约束、四版本架构、V1-01 工程骨架、V1-02
  Domain 与协议、V1-03 Mock Agent Loop、V1-04 Tool Registry。
- 当前阶段：V1-05 Workspace 与 Sandbox；设计已确认，实施计划已就绪，等待执行。
- 业务代码：领域契约、状态机、完整事件联合、Checkpoint、四个 Port Protocol，
  以及确定性 Mock Provider、ActionParser、ContextBuilder、StopPolicy、EventJournal
  、单 Run Agent Loop、六工具 Schema、Tool Catalog、Policy 和 Registry；没有真实
  Tool Handler、Sandbox、数据库或 Docker 实现。
- 依赖环境：项目 `.venv` 已通过 uv 创建，依赖已锁定。
- 测试基线：unit + contract + component 共 `103 passed`；完整质量门禁通过。
- 完成标记：轻量标签 `v1.01-foundation`、`v1.02-domain-protocols`、
  `v1.03-mock-agent-loop` 和 `v1.04-tool-registry` 分别指向对应阶段最终提交。

## 当前 V1 阶段

| 阶段 | 状态 | 产物 |
|---|---|---|
| V1-01 工程骨架与质量门禁 | 已完成 | [阶段报告](../stages/v1-01-foundation.md) |
| V1-02 Domain 与协议 | 已完成 | [阶段报告](../stages/v1-02-domain-protocols.md) |
| V1-03 Mock Agent Loop | 已完成 | [阶段报告](../stages/v1-03-mock-agent-loop.md) |
| V1-04 Tool Registry | 已完成 | [阶段报告](../stages/v1-04-tool-registry.md) |
| V1-05 Workspace 与 Sandbox | 计划就绪 | [设计稿](../superpowers/specs/2026-11-27-v1-05-workspace-sandbox-design.md) / [实施计划](../superpowers/plans/2026-11-27-v1-05-workspace-sandbox.md) |
| V1-06 Context Compaction | 未开始 | 等待前一阶段 |
| V1-07 Event/Checkpoint/Resume | 未开始 | 等待前一阶段 |
| V1-08 CLI 与基础 API | 未开始 | 等待前一阶段 |
| V1-09 评测与 V1 发布 | 未开始 | 等待前一阶段 |

## 已知风险

- Tool Registry 已完成，但 Handler 只有测试实现；真实文件、Git 和测试进程尚未实现。
- Workspace/Sandbox Adapter、数据库、Docker、Checkpoint 持久化和恢复尚未实现。
- ContextBuilder 只做有界拼接，不做 Token 估算、检索或 Context Compaction。
- 没有 Run API、CLI Run 命令、认证、审批交互或后台任务。
- Action、Event 和 Checkpoint Schema 已锁定；字段变化必须显式更新快照并审查兼容性。
- 当前只有存活检查，没有 readiness、认证或 Run API。
- JSON 日志格式与脱敏函数已建立，但请求生命周期日志尚未接入。
- Docker 沙箱和 PostgreSQL 的本地环境尚未在本仓库中建立。
- 第三方直接复用尚未发生；如发生必须先更新 `THIRD_PARTY_NOTICES.md`。

## 下一步

1. 用户确认 [V1-05 实施计划](../superpowers/plans/2026-11-27-v1-05-workspace-sandbox.md)。
2. 按计划顺序逐任务执行 TDD，每个任务独立提交。
3. 完成阶段门禁、报告和 `v1.05-workspace-sandbox` 标签后停止。
