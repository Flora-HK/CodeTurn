# RepairPilot 开发手册

本文件面向开发者、本地操作员和评测维护者，说明安装、配置、启动、运行、测试与
质量门禁。产品定位、核心能力和最短启动路径请先阅读根目录 [README](../README.md)。

> 当前开发基线：V1 Core Harness
>
> 发布标签：`v1.09-v1-release`
>
> 后续版本：V1.5 后端控制面与只读控制台已实现，操作型 UI 仍在开发

## 1. 环境要求

- Python 3.14。
- uv，用于依赖同步、命令执行和锁定依赖。
- Docker Engine 或 Docker Desktop，用于 PostgreSQL 和一次性 Sandbox。
- Git CLI。
- 本地可用端口 `5433` 和 `8000`。

项目要求所有 Python 命令通过 uv 和项目 `.venv` 执行，不使用全局 Python 或 pip。

```powershell
Set-Location E:\Projects\repairpilot
uv sync --all-groups
uv run repairpilot version
uv run repairpilot doctor
```

`doctor` 只显示环境、监听地址和 API Token 是否配置，不输出 Token 内容。

## 2. 技术栈

| 层次 | 技术 |
|---|---|
| 语言 | Python 3.14 |
| 数据契约 | Pydantic 2、pydantic-settings |
| HTTP | HTTPX、FastAPI、Uvicorn |
| 持久化 | PostgreSQL 18、asyncpg |
| ORM 与迁移 | SQLModel、SQLAlchemy Async、Alembic |
| 隔离执行 | Docker Engine/CLI、临时 Git Workspace |
| 文件与进程 | Python `pathlib`、`subprocess`、Git CLI |
| CLI | Typer |
| 模型 | 确定性 Mock、OpenAI-compatible Provider |
| 测试 | pytest |
| 质量检查 | Ruff、ty、Pyright、import-linter |

Domain 与 Runtime 不依赖 FastAPI、SQLAlchemy、SQLModel、Docker 或 HTTPX。API 不
直接调用 Provider、Sandbox 或数据库 Adapter；具体基础设施由
`src/repairpilot/composition.py` 装配。

## 3. 源码结构

```text
src/repairpilot/
├── domain/          # Run、Action、Event、状态、不变量和稳定错误码
├── ports/           # Model、Workspace、Sandbox、Store 等外部边界协议
├── runtime/         # Agent Loop、Context、Compaction、Parser 和 Stop Policy
├── application/     # Run、恢复、取消、幂等和执行用例
├── adapters/        # PostgreSQL、Docker、Git、文件系统、模型和 Artifact
├── api/             # FastAPI 路由、认证、错误映射和公开投影
├── cli/             # Typer CLI
├── evaluation/      # 任务加载、Fixture、基线、Runner 和报告
├── observability/   # 日志和敏感信息脱敏
└── config/          # 强类型 Settings
```

完整边界与依赖方向见 [工程架构](engineering/architecture.md)。

## 4. 本地配置

配置从 `REPAIRPILOT_` 前缀的环境变量或仓库根目录 `.env` 读取。可从
`.env.example` 复制本地起点：

```powershell
Copy-Item .env.example .env
```

不要提交 `.env`，也不要在日志、截图或文档中暴露 API Key、Token 或真实凭据。

### 4.1 本地 Run 必需配置

```text
REPAIRPILOT_ALLOWED_WORKSPACE_ROOT
REPAIRPILOT_WORKSPACE_ROOT
REPAIRPILOT_ARTIFACT_ROOT
REPAIRPILOT_DATABASE_URL
```

- `ALLOWED_WORKSPACE_ROOT` 是可信本地仓库的父目录。
- `WORKSPACE_ROOT` 保存每次 Run 的临时 Git Workspace。
- `ARTIFACT_ROOT` 保存持久 Artifact 内容。
- `ARTIFACT_ROOT` 必须与 `WORKSPACE_ROOT` 分离。
- Workspace 恢复要求相同的 Workspace Root 和尚未清理的快照。

### 4.2 API 配置

```text
REPAIRPILOT_ENVIRONMENT
REPAIRPILOT_HOST
REPAIRPILOT_PORT
REPAIRPILOT_API_TOKEN
```

默认监听 `127.0.0.1`。开发或测试环境的回环地址可以在未配置 Token 时运行；绑定
非回环地址时必须设置 `REPAIRPILOT_API_TOKEN`。除健康检查外的 API 请求使用：

```text
Authorization: Bearer <REPAIRPILOT_API_TOKEN>
```

### 4.3 真实模型配置

Mock Provider 不需要模型凭据。使用 `openai-compatible` Profile 时需要：

```text
REPAIRPILOT_MODEL_BASE_URL
REPAIRPILOT_MODEL_API_KEY
REPAIRPILOT_MODEL_NAME
REPAIRPILOT_MODEL_THINKING
REPAIRPILOT_MODEL_JSON_MODE
```

可选配置：

```text
REPAIRPILOT_MODEL_TEMPERATURE
REPAIRPILOT_MODEL_TIMEOUT_SECONDS
REPAIRPILOT_MODEL_INPUT_COST_PER_MILLION_USD
REPAIRPILOT_MODEL_OUTPUT_COST_PER_MILLION_USD
```

DeepSeek Flash 的 V1 验收配置使用 JSON Mode，并显式关闭 Thinking Mode。其他
OpenAI-compatible 服务可能对 JSON、thinking 和 usage 字段有不同支持。

## 5. 启动本地服务

构建 Sandbox 镜像：

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
```

启动 PostgreSQL：

```powershell
docker compose up -d postgres
uv run alembic upgrade head
```

Alembic、CLI 和 API 都从 `.env` 加载配置。进程环境变量优先于 `.env`，可临时覆盖
`REPAIRPILOT_DATABASE_URL` 以连接其他数据库。

数据库连接串在配置中使用 `SecretStr`，不进入日志或公开 API。

## 6. 通过 CLI 运行

### 6.1 本地仓库

`--local-path` 必须相对于 `REPAIRPILOT_ALLOWED_WORKSPACE_ROOT`。目标目录必须是 Git
仓库；RepairPilot 从指定 Commit 或当前 `HEAD` 创建临时快照，不复制未提交改动。

```powershell
uv run repairpilot run `
  --task "Fix the failing test" `
  --local-path relative-repository `
  --test-command pytest `
  --test-command -q
```

默认使用 Mock Provider。真实模型运行显式指定 Profile：

```powershell
uv run repairpilot run `
  --task "Fix the failing null guard" `
  --local-path relative-repository `
  --test-command pytest `
  --provider-profile openai-compatible
```

Run 创建和执行为同步操作。进入终态后会清理临时 Workspace，但 Artifact Root 中的
Patch、测试日志和 Diff 仍保留。

### 6.2 查询与控制

```powershell
uv run repairpilot status RUN_ID
uv run repairpilot events RUN_ID
uv run repairpilot events RUN_ID --after-sequence 20
uv run repairpilot artifacts RUN_ID
uv run repairpilot artifact RUN_ID ARTIFACT_ID --output patch.diff
uv run repairpilot cancel RUN_ID --expected-version VERSION
uv run repairpilot resume RUN_ID --expected-version VERSION
```

取消是安全点协作停止，不会强杀正在执行的模型请求或 Docker 命令。恢复只适用于存在
合法 Checkpoint 的未完成 Run；终态 Run 不能恢复。取消和恢复使用
`Idempotency-Key`；未显式传入时，CLI 会生成并输出一个键。

## 7. 启动 API

```powershell
uv run uvicorn repairpilot.composition:create_api_app --factory --host 127.0.0.1 --port 8000
```

健康检查：

```text
GET http://127.0.0.1:8000/api/v1/health/live
GET http://127.0.0.1:8000/api/v1/health/ready
```

`live` 检查进程存活；`ready` 额外检查数据库和必要配置。健康检查免认证，其他 API
遵循 Bearer Token、`Idempotency-Key`、乐观版本和稳定错误信封。

API 契约以代码生成的 OpenAPI 和 `tests/contract/api/openapi-v1.json` 为最终事实源。

V1.5 提供进程内异步启动和持久 Event SSE：

```text
POST /api/v1/agent/runs/start
GET  /api/v1/agent/runs/{run_id}/events/stream?after_sequence=N
```

启动接口在 Run 已持久化并取得租约后返回 `202`。SSE 从 PostgreSQL Event 读取公开
投影，使用 Event `sequence` 作为 `id`；Run 终态且事件排空后连接关闭。浏览器后续
应使用带 `Authorization` header 的 `fetch()` 流读取，不把 Token 放入 URL。

没有持久任务队列或浏览器控制台。服务关闭时先请求协作取消；超过宽限期
后取消进程内 Task，但保留 Workspace 和未完成 Run，依赖租约过期与显式恢复。

当 Run 进入 `WAITING_APPROVAL` 时，`RunResponse.pending_approval` 提供审批请求 ID、
工具名、脱敏参数预览和期望版本。审批接口：

```text
POST /api/v1/agent/runs/{run_id}/approval
Idempotency-Key: <key>

{
  "approval_request_id": "<pending_approval.approval_request_id>",
  "decision": "APPROVE",
  "expected_run_version": 5,
  "reason": "operator approved"
}
```

接口返回 `202`。批准后只执行一次原工具并继续 Agent Loop；拒绝后追加 DENIED
Observation，不执行目标工具。决定持久化后即使 API 进程重启，也会从 Event 和
Checkpoint 恢复。`TOOL_STARTED` 后没有终态 Observation 的 Run 仍拒绝自动重试。

### 7.1 只读控制台

```powershell
Set-Location web
pnpm install
pnpm types:api
pnpm dev
```

前端使用 React 19、TypeScript、Vite、TanStack Router/Query、Tailwind、Radix 和
Lucide。`/api` 由 Vite 代理到 `127.0.0.1:8000`。Operator Token 只保存在当前标签页
的 `sessionStorage`，SSE 使用带 Bearer header 的 `fetch()` 流。

```powershell
pnpm lint
pnpm test
pnpm build
pnpm test:e2e
```

`pnpm test:e2e` 使用 Playwright 检查桌面与移动端，并执行 axe WCAG A/AA 扫描。

## 8. 评测

确定性 Mock 全量评测使用真实 Docker Sandbox：

```powershell
uv run repairpilot eval --suite v1 --provider-profile mock
```

单任务真实模型评测：

```powershell
uv run repairpilot eval `
  --suite v1 `
  --task null-guard `
  --baseline b2 `
  --provider-profile openai-compatible
```

数据集位于 `evaluation/tasks/`，稳定报告位于 `evaluation/reports/`。V1 基线：

| 门禁 | 结果 |
|---|---:|
| B0 Fixed Oracle | 20/20 COMPLETED |
| B1 Single Prompt | 20/20 COMPLETED |
| B2 RepairPilot Loop | 20/20 COMPLETED |
| DeepSeek Flash 单任务 | 1/1 COMPLETED |

B0 是 Oracle 管线基线；Mock B1/B2 使用固定动作，不代表真实模型智能能力。

## 9. 质量门禁

先按 [开发任务分级](engineering/development-workflow.md) 选择验证范围，不需要每个小改动
都运行完整门禁。

L0/L1 快速检查：

```powershell
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pytest <本次受影响测试路径> -q
git diff --check
```

涉及类型边界或模块依赖时，再运行 `uv run pyright` 和 `uv run lint-imports`。纯文档
改动的 L0 至少检查链接和 `git diff --check`。

L2 核心变更、版本发布或用户明确要求时运行完整门禁：

```powershell
uv sync --all-groups
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run alembic check
uv run pytest tests/unit tests/contract tests/component -q
```

Docker 与 PostgreSQL 集成测试：

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker compose up -d postgres
$env:REPAIRPILOT_DATABASE_URL = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run alembic upgrade head
uv run pytest tests/integration -q -m integration
git diff --check
```

最终 Mock 评测：

```powershell
uv run repairpilot eval --suite v1 --provider-profile mock
```

测试分层、真实服务要求、评测指标和完成标准见
[测试与评测](engineering/testing-and-evaluation.md)。

## 10. 当前边界

- V1 只面向 Python 小型仓库，不提供多语言执行。
- 不提供多 Agent、MCP、Hooks、Skills 或远程执行器。
- Sandbox 不自动安装 Workspace 第三方依赖。
- V1.5 异步启动仍是进程内 Task，没有 V3 持久后台任务或并发调度。
- 已有只读浏览器控制台；操作型 UI 尚未实现。
- Artifact 内容与数据库元数据不在同一事务中。
- 真实模型只完成一个验收任务，不能外推普遍修复能力。

版本规划见 [路线图](engineering/roadmap.md)，当前进度和风险见
[开发进度](engineering/progress.md)。

## 11. 文档与阅读路径

- [文档索引](README.md)
- [工程架构](engineering/architecture.md)
- [Agent 协议](engineering/agent-protocol.md)
- [工具与沙箱](engineering/tools-and-sandbox.md)
- [测试与评测](engineering/testing-and-evaluation.md)
- [路线图](engineering/roadmap.md)
- [当前进度](engineering/progress.md)

建议源码阅读顺序：

1. `src/repairpilot/domain/`
2. `src/repairpilot/ports/`
3. `src/repairpilot/runtime/loop.py`
4. `src/repairpilot/application/runs.py`
5. `src/repairpilot/composition.py`
6. `src/repairpilot/api/` 和 `src/repairpilot/cli/`
7. `tests/contract` 与 `tests/integration`
