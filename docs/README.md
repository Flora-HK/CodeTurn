# RepairPilot 文档索引

本目录是 RepairPilot 的项目事实源。AgentWork 只保存本项目入口索引，不再保存平行副本。

## 开发与运行

| 文档 | 职责 |
|---|---|
| [development.md](development.md) | 本地安装、配置、CLI/API 启动、评测和质量门禁 |
| [development-workflow.md](engineering/development-workflow.md) | L0/L1/L2 任务分级、文档要求和验证档位 |
| [当前开发进度](engineering/progress.md) | 已完成能力、验证基线和已知风险 |
| [V1 发布报告](evaluation/v1-release-report.md) | V1 结论、评测基线和复现入口 |

## 长期工程约束

| 文档 | 职责 |
|---|---|
| [architecture.md](engineering/architecture.md) | 模块边界、依赖方向、核心不变量和扩展原则 |
| [development-workflow.md](engineering/development-workflow.md) | 任务分级、升级条件、开发步骤和完成标准 |
| [agent-protocol.md](engineering/agent-protocol.md) | Agent Loop、Action、Event、Context 和 Checkpoint |
| [tools-and-sandbox.md](engineering/tools-and-sandbox.md) | Tool Registry、权限、Workspace 和命令执行安全 |
| [testing-and-evaluation.md](engineering/testing-and-evaluation.md) | 测试分层、评测协议、质量门禁和完成标准 |
| [roadmap.md](engineering/roadmap.md) | 当前版本、阶段目标和后续扩展边界 |
| [reference-learning-and-reuse.md](engineering/reference-learning-and-reuse.md) | 五个参考项目的学习范围、许可证和代码复用流程 |
| [reference-project-catalog_v1_2026-11-28.md](engineering/reference-project-catalog_v1_2026-11-28.md) | 原有五个项目与额外 Agent 项目的地址、机制、适用版本和禁止照搬范围 |

## 架构决策

- [ADR-0001：模块化单体与轻量六边形边界](adr/0001-modular-monolith.md)
- [ADR-0002：专用持久化 Port 支持 Run 恢复](adr/0002-persistent-run-recovery.md)
- [ADR-0003：Artifact 内容独立于 Workspace 生命周期](adr/0003-persistent-artifact-root.md)
- [ADR-0004：进程内异步 Run 生命周期与持久 Event SSE](adr/0004-process-local-run-lifecycle-and-sse.md)
- [ADR-0005：持久审批决策与安全检查点恢复](adr/0005-persistent-approval-resume.md)
- [ADR-0006：独立 Web 前端与只读运行控制台](adr/0006-read-only-console-foundation.md)

## 版本设计与历史记录

- [分版本迭代架构设计](superpowers/specs/2026-11-25-versioned-agent-architecture-design.md)
- [V1.5 开发指导](superpowers/specs/2026-11-28-v1-5-development-guide-design.md)
- [V1-02 Domain 与协议设计](superpowers/specs/2026-11-27-v1-02-domain-protocols-design.md)
- [V1-03 Mock Agent Loop 设计](superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md)
- [V1-04 Tool Registry 设计](superpowers/specs/2026-11-27-v1-04-tool-registry-design.md)
- [V1-05 Workspace 与 Sandbox 设计](superpowers/specs/2026-11-27-v1-05-workspace-sandbox-design.md)
- [V1-06 Context Compaction 设计](superpowers/specs/2026-11-27-v1-06-context-compaction-design.md)
- [V1-07 Event、Checkpoint 与 Resume 设计](superpowers/specs/2026-11-28-v1-07-event-checkpoint-resume-design.md)
- [V1-08 CLI 与基础 API 设计](superpowers/specs/2026-11-28-v1-08-cli-and-api-design.md)
- [V1-09 评测与 V1 发布设计](superpowers/specs/2026-11-28-v1-09-evaluation-and-release-design.md)
- [V1-07 Event、Checkpoint 与 Resume 阶段报告](stages/v1-07-event-checkpoint-resume.md)
- [V1-08 CLI 与基础 API 阶段报告](stages/v1-08-cli-and-api.md)
- [V1-09 评测与 V1 发布阶段报告](stages/v1-09-evaluation-and-release.md)
- [V1-05 Workspace 与 Sandbox 阶段报告](stages/v1-05-workspace-sandbox.md)
- [V1-06 Context Compaction 阶段报告](stages/v1-06-context-compaction.md)
- [第三方代码复用登记](../THIRD_PARTY_NOTICES.md)
- [V1 当前开发进度](engineering/progress.md)
- [V1 发布报告](evaluation/v1-release-report.md)

## V1 约束

| 文档 | 职责 |
|---|---|
| [requirements.md](versions/v1/requirements.md) | V1 用户场景、功能范围、非功能和验收标准 |
| [domain-model.md](versions/v1/domain-model.md) | V1 Run、Event、Workspace、Artifact 和 Checkpoint 模型 |
| [api-design.md](versions/v1/api-design.md) | V1 REST、认证、幂等、错误和 Artifact 接口 |

## 设计过程

- L0 小改动不创建额外设计或计划文档。
- L1 一般功能按需维护一份约 80 行的轻量变更说明，不另建平行计划或阶段报告。
- L2 核心变更先写设计或 ADR，并在同一文档内列出建议 5～8 个实施任务。
- `superpowers/plans/`、V1 `specs/` 和 `stages/` 保留为历史记录；新任务不默认创建
  这些平行产物。
- 设计级变化更新设计文档；普通实现差异留在代码、测试和提交中，不重复抄写。

阶段完成后，设计结论应回写到 `engineering/`；不要保留多份互相竞争的事实源。
