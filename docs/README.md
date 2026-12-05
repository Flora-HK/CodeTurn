# CodeTurn 文档索引

CodeTurn 正在从 RepairPilot V1.5 实现基线迁移为以 Session 为核心的交互式
Coding Agent Runtime。主分支只保留当前设计、仍然有效的约束、日常开发信息和可复现证据。

## 当前设计

| 文档 | 职责 |
|---|---|
| [CodeTurn Runtime 设计](superpowers/specs/2026-11-29-interactive-coding-agent-runtime-design.md) | 当前唯一目标架构、领域模型、上下文、Workspace、API、UI 和验收标准 |
| [T05 Repository RAG 设计](superpowers/specs/2026-12-05-t05-repository-rag-design.md) | Repository Map、BM25、双 Dense、RRF、Rerank、引用、可靠性和 T05 验收 |
| [开发任务分级与工作流](engineering/development-workflow.md) | L0/L1/L2、风险驱动测试、切片验收和文档规则 |
| [当前进度](engineering/progress.md) | 当前实现状态、下一步和已知风险 |
| [路线图](engineering/roadmap.md) | CodeTurn 后续能力顺序和版本边界 |

## 工程约束

| 文档 | 职责 |
|---|---|
| [architecture.md](engineering/architecture.md) | 模块依赖方向和长期架构不变量 |
| [agent-protocol.md](engineering/agent-protocol.md) | 当前实现中的 Action、Event、Context 和 Checkpoint 基线 |
| [tools-and-sandbox.md](engineering/tools-and-sandbox.md) | Tool Registry、权限、Workspace 和 Sandbox 规则 |
| [testing-and-evaluation.md](engineering/testing-and-evaluation.md) | 测试分层、验证档位和评测协议 |
| [development.md](development.md) | 当前可运行基线的安装、启动和质量门禁命令 |
| [reference-learning-and-reuse.md](engineering/reference-learning-and-reuse.md) | 五个参考项目的学习范围、许可证和代码复用流程 |
| [reference-project-catalog_v1_2026-11-28.md](engineering/reference-project-catalog_v1_2026-11-28.md) | 参考项目机制、适用范围和禁止照搬范围 |

## 架构决策

- [ADR-0001：模块化单体与轻量六边形边界](adr/0001-modular-monolith.md)
- [ADR-0002：专用持久化 Port 支持执行恢复](adr/0002-persistent-run-recovery.md)
- [ADR-0003：Artifact 内容独立于 Workspace 生命周期](adr/0003-persistent-artifact-root.md)
- [ADR-0004：进程内异步执行与持久 Event SSE](adr/0004-process-local-run-lifecycle-and-sse.md)
- [ADR-0005：持久审批决策与安全检查点恢复](adr/0005-persistent-approval-resume.md)
- [ADR-0006：独立 Web 前端与控制面基础](adr/0006-read-only-console-foundation.md)

ADR 中出现的 `Run` 术语属于当前实现基线。CodeTurn 实施时由 Session/Turn 设计取代，
但 Event、Checkpoint、Artifact、租约、审批和 SSE 等机制仍然有效。

## 验证证据

- [CodeTurn 验证证据目录](evidence/README.md)：当前 commit 的复现入口、测试结果和已知阻塞。
- [V1 发布报告](evaluation/v1-release-report.md)：RepairPilot V1 的确定性任务、真实模型和
  Integration 基线。

## 历史记录

旧 V1/V1.5 的逐阶段设计、实施计划和阶段报告已从主分支删除，避免与 CodeTurn 目标架构
争夺事实源。需要追溯时使用 Git 标签和提交历史：

```text
v1.01-foundation
...
v1.09-v1-release
```

## 文档规则

- 当前产品设计只维护 CodeTurn Runtime 设计。
- 普通功能不创建独立计划或阶段报告。
- 公开契约以代码生成的 OpenAPI、Schema Snapshot 和契约测试为准。
- 同一事实只保留一个正式来源，其他文档使用链接。
- README、进度和演示材料在可展示切片或里程碑完成时更新。
