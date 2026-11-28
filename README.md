# RepairPilot

RepairPilot 是一个面向 Python 小型仓库的可恢复、可审计 Coding Agent Harness。

## 当前状态

当前完成 **V1-01 工程骨架与质量门禁**、**V1-02 Domain 与协议**、
**V1-03 Mock Agent Loop**、**V1-04 Tool Registry** 和
**V1-05 Workspace 与 Sandbox**、**V1-06 Context Compaction** 和
**V1-07 Event/Checkpoint/Resume**、**V1-08 CLI 与基础 API** 和
**V1-09 评测与 V1 发布**。当前提供：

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
- 可信 `repo_ref` 映射、独立临时 Git Workspace 和安全清理。
- 六个真实工具 Handler：文件列表、搜索、读取、Patch、测试和 Git Diff。
- 路径穿越、绝对路径、隐藏/敏感文件和符号链接防护。
- 禁网、非 root、只读根文件系统和有资源上限的一次性 Docker Sandbox。
- 有界命令 Artifact、稳定 Sandbox 错误码和真实 Docker Component/Integration 测试。
- 确定性 Token 估算、四类压缩触发条件、结构化摘要和摘要 Artifact。
- `CONTEXT_COMPACTION_STARTED/COMPACTED` 显式事件、输入预算保护和恢复信息测试。
- PostgreSQL Run、Event、Checkpoint 和 Artifact 元数据持久化。
- 执行租约、Workspace 重连、Event 重放和单 Run 中断恢复。
- 共享 Application `RunService`、CLI Run 命令和 FastAPI Run/Event/Artifact API。
- Bearer Token、`Idempotency-Key`、乐观版本、readiness 和稳定错误信封。
- 安全检查点协作取消、同步 Run 创建和公开响应白名单。
- 独立持久 Artifact Root；Workspace 终态清理后仍可下载 Artifact。
- PostgreSQL 幂等记录和真实 API -> Docker -> PostgreSQL 集成闭环。
- 通用 OpenAI-compatible Provider、DeepSeek Flash 真实模型修复闭环。
- 20 个确定性 Python 修复任务和 B0/B1/B2 基线评测。
- 自动 Patch Artifact、逐任务 JSON/Markdown 报告和失败分类。
- Ruff、ty、Pyright、import-linter、pytest 和 CI 门禁。

**V1 Core Harness 已完成**：Mock 评测确定性通过，真实 OpenAI-compatible 模型至少完成
一个修复任务。V1 仍不是生产级远程 Agent 平台；审批交互、SSE、浏览器控制台和后台任务
属于 V1.5。

## 环境与安装

需要 uv 和 Python 3.14：

```powershell
Set-Location E:\Projects\repairpilot
uv sync --all-groups
```

配置从 `REPAIRPILOT_` 前缀的环境变量或 `.env` 读取。可复制
`.env.example` 作为本地起点。默认监听 `127.0.0.1`；生产环境或非回环监听
必须设置 `REPAIRPILOT_API_TOKEN`。

运行 Run 还需要：

```text
REPAIRPILOT_ALLOWED_WORKSPACE_ROOT
REPAIRPILOT_WORKSPACE_ROOT
REPAIRPILOT_ARTIFACT_ROOT
REPAIRPILOT_DATABASE_URL
REPAIRPILOT_MODEL_BASE_URL
REPAIRPILOT_MODEL_API_KEY
REPAIRPILOT_MODEL_NAME
REPAIRPILOT_MODEL_THINKING
REPAIRPILOT_MODEL_JSON_MODE
```

`ARTIFACT_ROOT` 必须与 `WORKSPACE_ROOT` 分离。

本地持久化数据库：

```powershell
docker compose up -d postgres
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run alembic upgrade head
```

数据库 URL 使用 `SecretStr` 配置，不进入日志或公开 API。

## 运行

```powershell
uv run repairpilot version
uv run repairpilot --version
uv run repairpilot doctor
uv run repairpilot run --task "fix the failing test" --local-path fixture-repo --test-command pytest
uv run repairpilot status RUN_ID
uv run repairpilot events RUN_ID
uv run repairpilot artifacts RUN_ID
uv run repairpilot artifact RUN_ID ARTIFACT_ID --output patch.diff
uv run repairpilot cancel RUN_ID --expected-version VERSION
uv run repairpilot resume RUN_ID --expected-version VERSION
uv run repairpilot eval --suite v1 --provider-profile mock
uv run repairpilot eval --suite v1 --task null-guard --baseline b2 --provider-profile openai-compatible
```

`doctor` 只显示环境和 Token 是否已配置，不输出 Token 内容。

构建本地 Sandbox 镜像：

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
```

启动 API：

```powershell
uv run uvicorn repairpilot.composition:create_api_app --factory --host 127.0.0.1 --port 8000
```

存活检查：

```text
GET http://127.0.0.1:8000/api/v1/health/live
GET http://127.0.0.1:8000/api/v1/health/ready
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
uv run alembic check
uv run pytest tests/unit tests/contract tests/component -q
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run pytest tests/integration -q -m integration
uv run repairpilot eval --suite v1 --provider-profile mock
git diff --check
```

## 文档入口

- [文档索引](docs/README.md)
- [V1-01 阶段报告](docs/stages/v1-01-foundation.md)
- [V1-02 阶段报告](docs/stages/v1-02-domain-protocols.md)
- [V1-03 阶段报告](docs/stages/v1-03-mock-agent-loop.md)
- [V1-04 阶段报告](docs/stages/v1-04-tool-registry.md)
- [V1-05 阶段报告](docs/stages/v1-05-workspace-sandbox.md)
- [V1-06 阶段报告](docs/stages/v1-06-context-compaction.md)
- [V1-07 阶段报告](docs/stages/v1-07-event-checkpoint-resume.md)
- [V1-08 阶段报告](docs/stages/v1-08-cli-and-api.md)
- [V1-09 阶段报告](docs/stages/v1-09-evaluation-and-release.md)
- [V1 发布报告](docs/evaluation/v1-release-report.md)
- [V1-02 Domain 与协议设计](docs/superpowers/specs/2026-11-27-v1-02-domain-protocols-design.md)
- [V1-03 Mock Agent Loop 设计](docs/superpowers/specs/2026-11-27-v1-03-mock-agent-loop-design.md)
- [V1-04 Tool Registry 设计](docs/superpowers/specs/2026-11-27-v1-04-tool-registry-design.md)
- [V1-05 Workspace 与 Sandbox 设计](docs/superpowers/specs/2026-11-27-v1-05-workspace-sandbox-design.md)
- [V1-06 Context Compaction 设计](docs/superpowers/specs/2026-11-27-v1-06-context-compaction-design.md)
- [V1-07 Event、Checkpoint 与 Resume 设计](docs/superpowers/specs/2026-11-28-v1-07-event-checkpoint-resume-design.md)
- [V1-08 CLI 与基础 API 设计](docs/superpowers/specs/2026-11-28-v1-08-cli-and-api-design.md)
- [V1-09 评测与 V1 发布设计](docs/superpowers/specs/2026-11-28-v1-09-evaluation-and-release-design.md)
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
