# RepairPilot Repository Rules

## 每次任务开始

1. 阅读 `README.md`、`docs/README.md`、`docs/engineering/development-workflow.md`，
   以及任务直接相关的架构、协议、测试或当前设计。
2. 检查 `git status --short` 和当前分支。
3. 按 `development-workflow.md` 判断 L0、L1 或 L2，并声明等级、理由和本次范围。
4. 未获得用户批准，不扩张范围；发现 L2 风险时立即升级工作流。

## 事实源

- `docs/engineering/` 是长期工程约束的事实源。
- `docs/superpowers/specs/` 保存当前设计与决策，不保存多份平行副本。
- `docs/engineering/development-workflow.md` 是任务分级和开发流程的唯一事实源。
- V1 的 `docs/superpowers/plans/`、`specs/` 和 `stages/` 保留为历史记录；新任务默认
  不创建平行计划和阶段报告。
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

## 任务分级与开发流程

- L0 小改动直接实施，只做相关检查，不写设计、计划、阶段报告或标签。
- L1 一般功能使用一份轻量变更说明和 3～6 个任务；只测试实际改变的行为，不创建平行计划
  或阶段报告。
- L2 核心变更先写设计或 ADR，设计内直接列 5～8 个实施任务；用户确认后实施并运行完整
  门禁。
- 一个发布阶段只增加一个主要能力维度；提前发现后续依赖时记录到路线图或 ADR。
- 完整分级、升级条件和验证档位以 `development-workflow.md` 为准。

## 测试与质量

- 新增业务行为、Bug 修复和易错边界优先先写或同步测试；纯文案、样式和无行为重构不强制
  机械式红绿循环。
- 核心领域、状态机、权限和上下文压缩必须有确定性单元测试。
- Model Provider、Tool Schema、API 和 Event 必须有契约测试。
- 真实模型、Docker 和 PostgreSQL 测试与普通单元测试分开。
- 不用真实模型作为普通 CI 的前置条件。
- 验证范围按 L0/L1/L2 选择；未运行对应验证命令，不得声称测试通过或任务完成。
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
- 不复制同一设计、任务清单、门禁命令或验收结论到多份文档；使用单一事实源和链接。
- 不复制 `E:\Projects\ticket-dispatch` 或 MindBridge 的实现作为本项目核心代码。
