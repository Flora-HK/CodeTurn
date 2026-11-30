# CodeTurn Repository Rules

## 每次任务开始

1. 阅读当前任务直接相关的设计、代码、测试和约束；只有跨模块或架构任务才需要通读
   `README.md` 与 `docs/README.md`。
2. 检查 `git status --short` 和当前分支。
3. 按 `development-workflow.md` 判断 L0、L1 或 L2，一句话说明等级与风险。
4. 未获得用户批准，不扩张范围；发现 L2 风险时立即升级流程。

## 事实源

- `docs/engineering/` 保存仍然有效的工程约束和当前实现基线。
- CodeTurn 的目标架构以
  `docs/superpowers/specs/2026-11-29-interactive-coding-agent-runtime-design.md`
  为唯一设计事实源。
- 旧 V1/V1.5 过程设计和阶段报告已从主分支删除；需要追溯时使用 Git 标签与提交历史。
- `docs/engineering/development-workflow.md` 是任务分级和开发流程的唯一事实源。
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

- L0 小改动直接实施，只运行相关检查，不写设计、计划或状态报告。
- L1 功能按一个可演示的纵向切片交付。在对话中说明目标、验收和行为测试，不单独创建
  变更说明；不强制为每个内部子任务执行 TDD。
- L2 核心变更先写一份设计或 ADR，用户确认后实施；实现计划按切片组织，不按每个小文件
  或每个 DTO 切分成独立 TDD 周期。
- 一个切片只增加一个主要能力维度；提前发现后续依赖时记录到路线图或 ADR。
- 完整分级、升级条件和验证档位以 `development-workflow.md` 为准。
- 默认用简短说明交代改动内容与原因、关键代码路径、实际验证证据和主要风险，不增加学习确认步骤。
- 仅当用户明确要求“严格讲解”或“学习模式”时，才展开原理、失败场景、提问或练习。

## 测试与质量

- 高风险不变量使用测试先行：Session/Turn 状态、Event、Checkpoint、权限、上下文压缩、
  Workspace 副作用和恢复语义。
- 普通功能、Adapter 接线、简单 API 映射和组件实现允许先实现、在同一纵向切片内补测试。
- 实施计划中的小任务是开发步骤，不是必须逐个执行红绿循环的测试单元。
- Model Provider、Tool Schema、API 和 Event 必须有契约测试。
- 真实模型、Docker 和 PostgreSQL 测试与普通单元测试分开。
- 不用真实模型作为普通 CI 的前置条件。
- 快速检查在开发中运行；完整静态检查、真实服务和 E2E 在切片或里程碑结束时集中运行。
- 未运行对应验证命令，不得声称测试通过或任务完成。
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
- README 和进度文档在可演示切片或里程碑完成时更新，不为每个内部小任务制造状态文档。
- 不复制 `E:\Projects\ticket-dispatch` 或 MindBridge 的实现作为本项目核心代码。
