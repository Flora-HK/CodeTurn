# CodeTurn 验证证据

本目录只保存可复跑的工程验证快照。当前设计、架构约束和日常命令仍以
`docs/engineering/` 为事实源；这里记录特定 commit、环境、命令和实际输出摘要。

## 当前证据

| 日期 | 范围 | 状态 | 证据 |
|---|---|---|---|
| 2026-12-03 | T01 基线复现与证据门禁 | CodeTurn 已验证 | [T01 baseline](codeturn-t01-baseline_2026-12-03.md) |
| 2026-12-03 | T02 LLM 调用可靠性层 | CodeTurn 已验证 | [T02 model reliability](codeturn-t02-model-reliability_2026-12-03.md) |
| 2026-12-05 | T03 Metrics + Tracing | CodeTurn 已验证 | [T03 observability](codeturn-t03-observability_2026-12-05.md) |

## 记录要求

- 写明基线 commit、分支、执行时间和环境版本。
- 区分通过、跳过、未运行和阻塞，不把旧结果当作当前证据。
- 每条结论附可执行命令入口和相关测试文件。
- 使用 Demo/Scripted Provider 的结果不得表述为真实模型能力或生产指标。
