# RepairPilot Repository Rules

## 每次任务开始

1. 阅读 `README.md`、`docs/engineering/architecture.md`、`docs/engineering/roadmap.md`、`docs/engineering/progress.md` 和当前版本设计。
2. 检查 `git status --short` 和当前分支。
3. 在回复中声明本次只做当前阶段的什么范围。
4. 未获得用户批准，不扩张到后续阶段能力。

## 事实源

- `docs/engineering/` 是长期工程约束的事实源。
- `docs/superpowers/specs/` 保存当前设计与决策，不保存多份平行副本。
- `docs/superpowers/plans/` 只展开当前阶段的实施计划。
- 五个参考项目的学习与复用以 `docs/engineering/reference-learning-and-reuse.md` 为准。
- API 契约以代码生成的 OpenAPI 为准，不额外维护手写重复契约。
- Agent Action、Event、Tool 和 Checkpoint 契约以 `agent-protocol.md` 和契约测试为准。

## 架构边界

- 使用模块化单体和轻量六边形边界。
- `domain` 不得导入 FastAPI、SQLAlchemy、Docker、httpx 等基础设施。
- API 不得直接调用 Provider、Sandbox 或数据库 Adapter。
- Runtime 只能依赖 Port 和领域契约。
- 外部模型调用期间不得持有数据库写事务。
- 没有第二种实现时，不为普通内部类创建抽象基类。
- 不提前建设插件市场、服务总线、微服务或通用工作流编辑器。

## 开发阶段

- 只实现 `roadmap.md` 标记为当前阶段的能力。
- 一个阶段只增加一个主要能力维度。
- 新阶段开始前先写当前阶段的逐任务实施计划。
- 每个阶段必须产生可运行、可测试、可独立验收的软件。
- 提前发现后续能力依赖时，记录 ADR 或路线图，不在当前提交中顺手实现。

## 测试与质量

- 实现业务行为前先写失败测试。
- 核心领域、状态机、权限和上下文压缩必须有确定性单元测试。
- Model Provider、Tool Schema、API 和 Event 必须有契约测试。
- 真实模型、Docker 和 PostgreSQL 测试与普通单元测试分开。
- 不用真实模型作为普通 CI 的前置条件。
- 未运行最新验证命令，不得声称测试通过或阶段完成。
- 新依赖必须说明为什么标准库或已有依赖不足。
- 直接复用第三方代码前必须固定 commit、核对许可证并更新 `THIRD_PARTY_NOTICES.md`。

## 安全

- Agent 默认只能操作隔离 Workspace。
- 禁止路径越界、默认网络访问、宿主机密钥读取和无界输出。
- 未注册工具、非法参数和高风险命令默认拒绝。
- 不得在日志、Trace 或异常中记录 API Key、完整环境变量或敏感认证信息。
- 沙箱和权限规则变化必须同步更新 `tools-and-sandbox.md` 与集成测试。

## 变更规则

- 一个提交聚焦一个可说明、可回滚的改动。
- 公开 Action、Event、Tool 或 API 变化必须同时更新契约测试和相关文档。
- 不进行与当前阶段无关的大范围重构。
- 发现需要改变模块边界、存储模型或沙箱模型时先写 ADR。
- 不复制 `E:\Projects\ticket-dispatch` 或 MindBridge 的实现作为本项目核心代码。
