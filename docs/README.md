# CodeTurn 文档索引

主文档只保留当前实现、核心约束、验证结果和面试需要的设计决策。历史实施计划和逐阶段
设计通过 Git 历史追溯，不再占用默认上下文。

## 当前文档

| 文档 | 内容 |
|---|---|
| [当前状态](current-state.md) | 已实现能力、验证结果、S1 缺口和后续优先级 |
| [改进 Backlog](improvement-backlog.md) | 按优先级组织的工程缺口、作品集短板和验收目标 |
| [架构](architecture.md) | 模块、调用链、不变量、事务和持久化边界 |
| [Agent Protocol](agent-protocol.md) | Turn、Step、Event、Tool、预算、恢复和压缩 |
| [安全和工具](security-and-tools.md) | Tool Policy、Workspace、Sandbox 和当前安全缺口 |
| [测试与评测](testing-and-evaluation.md) | 测试分层、门禁命令、Mock、真实模型和检索门槛 |
| [实现证据](evidence.md) | T01–T05 和当前提交的可检查结果 |
| [设计决策](design-decisions.md) | 合并后的关键架构决策与拒绝方案 |
| [参考项目](references.md) | 外部来源、许可证、固定 commit 和复用边界 |

## 阅读规则

- 日常任务只读取直接相关的代码、测试和一份协议或安全文档。
- 跨模块任务再读取架构与当前状态。
- 对外演示或里程碑整理时读取证据与设计决策。
- 不重新创建平行计划、阶段报告或重复 ADR。
- 公开 API 以代码生成的 OpenAPI 和契约测试为准。

## 当前结论

- T01–T05 已形成可运行的单 Agent Runtime 基线。
- B01 真实 OS 进程强杀恢复矩阵已通过。
- S1 单 Agent 优秀可靠门禁仍为 PARTIAL。
- 当前最高优先级缺口是长对话压缩与 Event 完整性、注入评测和大规模 Metrics/Trace。
- [Router–Worker 开发门禁](E:/AgentWork/workspace/docs/projects/agent-python-backend/CodeTurn_RouterWorker新基线与开发门禁_v1_2026-12-10.md)：B02/B03 后进入 T10-A 单 Worker，B04/B05 后才考虑并行 Worker。
- 当前是本地作品集基线，不是生产就绪平台。
