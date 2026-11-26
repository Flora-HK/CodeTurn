# RepairPilot 开发进度

> 本文件是唯一当前进度快照，原地更新。
> 最后更新：2026-11-26
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> V1-01 前置基线提交：`72c89e3`

## 当前状态

- 已完成：项目仓库、长期工程约束、四版本架构、V1-01 工程骨架。
- 当前阶段：V1-01 已完成，等待用户阅读源码并确认后进入 V1-02。
- 业务代码：只有工程骨架、配置、API 工厂、健康检查、日志、中间件和 CLI。
- 依赖环境：项目 `.venv` 已通过 uv 创建，依赖已锁定。
- 测试基线：unit + contract 共 `15 passed`；完整质量门禁通过。
- 完成标记：轻量标签 `v1.01-foundation` 指向 V1-01 最终提交。

## 当前 V1 阶段

| 阶段 | 状态 | 产物 |
|---|---|---|
| V1-01 工程骨架与质量门禁 | 已完成 | [阶段报告](../stages/v1-01-foundation.md) |
| V1-02 Domain 与协议 | 等待用户确认 | 等待用户阅读 V1-01 源码 |
| V1-03 Mock Agent Loop | 未开始 | 等待前一阶段 |
| V1-04 Tool Registry | 未开始 | 等待前一阶段 |
| V1-05 Workspace 与 Sandbox | 未开始 | 等待前一阶段 |
| V1-06 Context Compaction | 未开始 | 等待前一阶段 |
| V1-07 Event/Checkpoint/Resume | 未开始 | 等待前一阶段 |
| V1-08 CLI 与基础 API | 未开始 | 等待前一阶段 |
| V1-09 评测与 V1 发布 | 未开始 | 等待前一阶段 |

## 已知风险

- V1 API 和模型仍处于设计阶段，V1-02 实施时可能发现需要补充字段。
- 当前只有存活检查，没有 readiness、认证或 Run API。
- JSON 日志格式与脱敏函数已建立，但请求生命周期日志尚未接入。
- Docker 沙箱和 PostgreSQL 的本地环境尚未在本仓库中建立。
- 第三方直接复用尚未发生；如发生必须先更新 `THIRD_PARTY_NOTICES.md`。

## 下一步

1. 用户阅读 `docs/stages/v1-01-foundation.md` 及其推荐源码顺序。
2. 用户确认 V1-01 的工程边界、命令和阶段偏差。
3. 另行批准后才开始 V1-02 Domain 与协议。
