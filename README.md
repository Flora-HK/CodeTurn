# RepairPilot

RepairPilot 是一个面向 Python 小型仓库的可恢复、可审计 Coding Agent Harness。

项目目标是让 Agent 在隔离工作区中完成一条可验证的修复链路：

```text
理解问题
-> 检索和阅读代码
-> 制定修改计划
-> 写入补丁
-> 运行测试
-> 根据失败结果继续修复
-> 输出 Patch、Trace 和评测结果
```

当前处于架构与约束阶段，尚未进入业务实现。

## 文档入口

- [文档索引](docs/README.md)
- [分版本迭代架构设计](docs/superpowers/specs/2026-11-25-versioned-agent-architecture-design.md)
- [系统工程约束](docs/engineering/architecture.md)
- [Agent 协议](docs/engineering/agent-protocol.md)
- [工具与沙箱](docs/engineering/tools-and-sandbox.md)
- [测试与评测](docs/engineering/testing-and-evaluation.md)
- [路线图](docs/engineering/roadmap.md)

## 设计原则

- 模块化单体优先，避免过早微服务化。
- Agent 核心与模型、数据库、Docker、FastAPI 解耦。
- 单版本聚焦少量能力，但保留经过验证的扩展边界。
- 工具权限、状态转换和事件契约优先于功能数量。
- 所有强结论必须能指回代码、测试、Trace 或评测报告。
