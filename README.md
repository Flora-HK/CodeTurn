# RepairPilot

RepairPilot 是一个面向 Python 小型仓库的可恢复、可审计 Coding Agent Harness。

## 当前状态

当前完成 **V1-01 工程骨架与质量门禁**、**V1-02 Domain 与协议**、
**V1-03 Mock Agent Loop** 和 **V1-04 Tool Registry**。当前提供：

- 可安装的 Python 3.14 `src/` 工程。
- 强类型运行配置。
- 可注入配置的 FastAPI 应用工厂。
- `GET /api/v1/health/live` 健康检查。
- `X-Request-ID` 与敏感请求头脱敏日志工具。
- Typer 基础 CLI。
- 冻结的 Run、Budget、Action、Event、Workspace、Artifact、Observation 和
  Checkpoint 领域契约。
- Run 与 Workspace 显式状态转换、稳定错误码和预算硬上限校验。
- 覆盖 21 种事件的判别联合，以及 Action、Event、Checkpoint JSON Schema 快照。
- `ModelProvider`、`WorkspaceProvider`、`SandboxProvider`、`EventStore`
  四个最小 Port Protocol。
- 确定性 Scripted Mock Provider、严格 ActionParser、有界 ContextBuilder 和
  单 Run 事件驱动 Agent Loop。
- Mock Tool 执行与完成验证注入边界，以及预算、时间、无进展和错误停止策略。
- Tool Call -> Observation -> 下一轮 Context -> Finish 的离线 Component 闭环。
- `REQUEST_APPROVAL` 审批暂停语义和稳定循环错误码。
- 六个工具的参数/结果 Schema、白名单目录、风险等级和默认权限。
- Tool Registry 的预检/执行分离、可信 AUTO、参数校验和结果大小检查。
- 未知工具、非法参数和 DENY 的可恢复失败 Observation。
- Ruff、ty、Pyright、import-linter、pytest 和 CI 门禁。

当前 **没有** 真实文件搜索/读取、Patch、Git、测试进程、Workspace/Sandbox Adapter、
数据库或 Docker 实现，不能用来执行真实修复任务。Tool Handler 和完成验证函数只用于
确定性 Runtime 测试。

## 环境与安装

需要 uv 和 Python 3.14：

```powershell
Set-Location E:\Projects\repairpilot
uv sync --all-groups
```

配置从 `REPAIRPILOT_` 前缀的环境变量或 `.env` 读取。可复制
`.env.example` 作为本地起点。默认监听 `127.0.0.1`；生产环境或非回环监听
必须设置 `REPAIRPILOT_API_TOKEN`。

## 运行

```powershell
uv run repairpilot version
uv run repairpilot --version
uv run repairpilot doctor
```

`doctor` 只显示环境和 Token 是否已配置，不输出 Token 内容。

启动 API：

```powershell
uv run uvicorn repairpilot.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

存活检查：

```text
GET http://127.0.0.1:8000/api/v1/health/live
```

响应为 `{"status":"ok"}`。

## 质量门禁

```powershell
uv sync --all-groups
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run pytest tests/unit tests/contract tests/component -q
git diff --check
```

## 文档入口

- [文档索引](docs/README.md)
- [V1-01 阶段报告](docs/stages/v1-01-foundation.md)
- [V1-02 阶段报告](docs/stages/v1-02-domain-protocols.md)
- [V1-03 阶段报告](docs/stages/v1-03-mock-agent-loop.md)
- [V1-04 阶段报告](docs/stages/v1-04-tool-registry.md)
- [V1-02 Domain 与协议设计](docs/superpowers/specs/2026-11-27-v1-02-domain-protocols-design.md)
- [V1-03 Mock Agent Loop 设计](docs/superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md)
- [V1-04 Tool Registry 设计](docs/superpowers/specs/2026-11-27-v1-04-tool-registry-design.md)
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
