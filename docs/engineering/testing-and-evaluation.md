# 测试与评测约束

> 状态：v1
> 目的：用确定性测试、契约测试和离线评测替代主观判断

## 1. 测试分层

### Unit

覆盖：

- 状态转换。
- 停止条件。
- Action 解析。
- 工具参数校验。
- 权限决策。
- 上下文压缩规则。
- 检查点序列化。
- 错误分类。

Unit 测试不得依赖网络、真实模型、Docker 或开发数据库。

### Contract

覆盖：

- Model Provider 请求与响应映射。
- Tool Schema。
- Event Schema。
- Checkpoint Schema。
- FastAPI OpenAPI。

契约变化必须体现在 Schema 快照或显式版本变更中。

### Component

使用 Mock Model、Mock Tools 和内存 Event Store 运行完整 Agent Loop：

```text
Action -> Policy -> Tool -> Observation
-> Context -> Next Action -> Finish
```

### Integration

覆盖：

- PostgreSQL Event Store。
- Docker Workspace。
- 路径越界和符号链接。
- 命令超时与进程终止。
- 中断恢复。
- Artifact 写入与清理。

### End-to-End

使用一个真实 Python Mini 仓库完成任务：

1. 给出失败测试。
2. Agent 检索和读取代码。
3. Agent 修改文件。
4. Agent 运行测试。
5. 测试通过并输出 Patch。

### Evaluation

不在默认普通 CI 中调用付费模型。评测单独运行并保存模型、版本、温度、成本和数据集版本。

## 2. 质量门禁

验证范围由 [development-workflow.md](development-workflow.md) 的任务等级决定：

- L0 只运行与改动直接相关的检查。
- L1 运行受影响测试和快速门禁。
- L2 运行完整静态检查、测试分层检查和对应的真实服务门禁。

项目代码建立后，基础命令统一写入 `pyproject.toml` 和 CI：

- Ruff。
- ty。
- Pyright。
- pytest。
- 架构依赖检查。
- OpenAPI/Schema 快照检查。
- AgentWork 本机的 Docker 集成门禁：

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
uv run pytest tests/integration -q -m integration
```

Docker Integration 必须验证原仓库不变、失败测试可见、Patch 后复测通过、Diff 与
Artifact 可追溯，并确认 Workspace 销毁清理。该测试与普通 Unit/Contract/Component
门禁分开运行。

Context Compaction 门禁额外验证：

- ASCII/非 ASCII Token 估算和 Message 开销。
- 四类触发条件、摘要白名单、长度限制和敏感信息脱敏。
- `CONTEXT_COMPACTION_STARTED -> CONTEXT_COMPACTED` Event 顺序。
- Writer 失败、压缩后仍超预算时 Provider 不被调用。
- 摘要重建后仍包含任务、测试命令、最后测试证据、修改文件、错误和下一步。

V1-07 持久化与恢复门禁：

```powershell
docker compose up -d postgres
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run alembic upgrade head
uv run pytest tests/integration/database -q -m integration
```

必须验证真实 PostgreSQL 上的 Run/Event/Checkpoint/Artifact 往返、乐观版本、租约竞争、
Workspace 重连、`RUN_RESUMED` 连续事件和不重复已完成工具。

V1-08 CLI/API 门禁额外验证：

- OpenAPI 路径、认证、错误信封、幂等头和乐观版本。
- Event/Artifact 公开投影不包含 Patch 正文、Prompt、存储引用或宿主路径。
- Workspace 终态销毁后 Artifact 仍可下载。
- 真实 PostgreSQL、真实 Docker Sandbox 和 TestClient 完成 API 修复闭环。
- `uv run lint-imports` 继续保证 API 不直接导入 Adapter。

V1-09 发布门禁：

- 20 个 Fixture 初始测试失败，参考 Patch 后通过。
- Mock B0/B1/B2 共 60 个 case 在真实 Docker 中全部完成。
- 真实 OpenAI-compatible 模型至少完成一个修复任务。
- Provider 请求不记录 Key、Prompt 或完整响应。
- 报告包含模型、温度、状态、Token、成本或 `null`、延迟、失败码和受控 trace。

V1.5 控制面基础门禁：

- `POST /agent/runs/start` 先持久化 Run 并获得租约，再返回 `202`。
- 同一 `START_RUN` 幂等键只启动一个执行所有者，并返回同一 Run 的最新投影。
- 后台 Task 异常以 `INTERNAL_ERROR` 进入 `FAILED`，不能永久停留在非终态。
- 关闭时先发协作取消；宽限期后取消 Task，但保留 Workspace 和未完成 Run。
- SSE 与 REST 使用同一公开 Event 投影，按 `sequence` 不重复、不跳序地续传。
- SSE heartbeat、终态最终排空和 OpenAPI `text/event-stream` 契约有自动化测试。
- 使用真实 PostgreSQL 和真实 Docker Sandbox 完成 `202 -> SSE -> COMPLETED ->
  START_RUN 重放`，不能用纯 Fake 替代真实服务 Integration。

V1.5 审批门禁：

- `REQUEST_APPROVAL` 和 ASK Tool Call 均经过 Registry；无预览、非法参数或未知工具
  不能进入等待。
- 公开 Run/Event 只暴露限长脱敏预览，不泄漏 Patch 正文、Prompt 或宿主路径。
- request ID 不匹配、版本过期、重复批准均不得产生第二次副作用。
- 批准后原工具只执行一次；拒绝后不执行目标工具，只追加 DENIED Observation。
- API 进程重启后可从 PostgreSQL、Event/Checkpoint 继续审批，真实 Docker 中测试通过。
- `TOOL_STARTED` 无终态 Observation 时继续拒绝自动重试。

V1.5 只读控制台门禁：

- OpenAPI 生成 TypeScript 类型无漂移。
- Run 列表契约覆盖状态筛选、游标分页和无效游标。
- `pnpm lint`、`pnpm test`、`pnpm build` 通过。
- Playwright 在桌面与移动视口完成 Run 列表、详情时间线和 Evidence 交互。
- axe WCAG A/AA 扫描无违规；键盘焦点、可访问名称和语义结构通过。
- SSE 断开后从最后 sequence 重连，终态或查询失败有明确 UI 状态。

没有最新输出，不得声称对应验证通过。业务行为、Bug 修复和易错契约优先使用测试驱动；
纯文案、样式和无行为重构不要求机械式红绿循环。涉及公开接口或架构边界的 L2 变化必须
先更新设计或 ADR。

## 3. 不采用的机械指标

- 不设置统一文件行数上限。
- 不要求所有模块达到相同 Coverage。
- 不以测试数量代替关键路径覆盖。
- 不接受没有断言的“冒烟截图”作为完成证据。

文件或函数复杂度异常时，由职责、测试和审查判断是否拆分。

## 4. V1 评测集

第一版建立 20 个确定性 Python 修复任务。

每个任务包含：

- 初始仓库或 Fixture。
- 用户问题。
- 失败测试。
- 验收测试。
- 允许修改范围。
- 参考 Patch，不进入模型上下文。
- 最大 Step、时间和成本预算。

任务覆盖：

- 单元逻辑错误。
- 异常处理。
- 边界条件。
- API 行为。
- 数据转换。
- 简单重构后回归。

## 5. 基线

至少比较：

- B0：固定脚本或单次代码搜索，不进行多轮 Agent Loop。
- B1：单 Prompt 一次生成 Patch。
- B2：RepairPilot Agent Loop。

测试必须使用相同模型、温度、仓库快照和预算。Mock 结果用于确定性回归，真实模型结果单独报告。

## 6. 指标

- 任务完成率。
- 测试通过率。
- Patch 可应用率。
- 修改文件正确率。
- 平均模型调用数。
- 平均工具调用数。
- 非法工具调用率。
- 路径或命令策略拦截率。
- 重复副作用次数。
- 压缩后恢复成功率。
- 检查点恢复成功率。
- p50/p95 延迟。
- 单任务 Token 和成本。

## 7. 失败分析

报告必须区分：

- 模型规划失败。
- 检索缺失。
- 上下文压缩丢失信息。
- 工具参数错误。
- Patch 不可应用。
- 测试反馈理解失败。
- 死循环或无进展。
- 沙箱或环境错误。
- 预算耗尽。

项目完成不要求所有指标超过所有基线，但必须如实报告结果并提供失败案例。

## 8. Definition of Done

| 等级 | 完成标准 |
|---|---|
| L0 | 修改正确、相关检查通过、没有无关改动 |
| L1 | 实际改变的行为有测试、相关文档已更新、没有契约回归 |
| L2 | 设计已落实、完整验证通过、真实服务证据可复现、公开 Schema 与文档同步 |

版本发布还必须记录未完成项和已知风险，并保证所有强结论都有可复现证据。
