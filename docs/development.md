# CodeTurn 开发手册

## 环境

- Python 3.14.3
- 项目环境：仓库内 `.venv`
- PostgreSQL：Compose 服务 `postgres`，默认本机 `5433`
- Docker Sandbox 镜像：`repairpilot-sandbox:py314-v1`
- Web：`web/`，pnpm

所有 Python 命令在仓库根目录运行。

本地复现入口：

```powershell
.\scripts\reproduce.ps1 -Mode Check
.\scripts\reproduce.ps1 -Mode Dependencies
.\scripts\reproduce.ps1 -Mode Smoke
```

`Baseline` 模式继续运行完整静态门禁、后端测试、前端测试与构建。脚本只输出依赖状态，
不输出 `.env`、密钥或客户数据。

## 配置

复制 `.env.example` 为 `.env`。关键变量：

| 变量 | 说明 |
|---|---|
| `CODETURN_DATABASE_URL` | PostgreSQL asyncpg URL |
| `CODETURN_ALLOWED_WORKSPACE_ROOT` | 可绑定仓库的允许根目录 |
| `CODETURN_WORKSPACE_ROOT` | 持久 Session Workspace 根目录 |
| `CODETURN_ARTIFACT_ROOT` | Artifact 根目录，必须位于 Workspace 根目录外 |
| `CODETURN_API_TOKEN` | 非回环监听时的 Bearer Token |
| `CODETURN_MODEL_*` | OpenAI-compatible Provider 配置 |
| `CODETURN_MODEL_MAX_RETRIES` | 首次调用后的最大重试次数 |
| `CODETURN_MODEL_RETRY_*` | 指数退避上限、初始延迟和抖动比例 |
| `CODETURN_MODEL_FALLBACK_PROVIDER` | `mock` 使用确定性降级响应，`none` 关闭 |

## 数据库

```powershell
docker compose up -d postgres
uv run alembic upgrade head
uv run alembic check
```

旧 RepairPilot 表在 Session 核心迁移中改名为 `legacy_repairpilot_*`，新运行时不会读取。

## 服务

```powershell
uv run uvicorn codeturn.composition:create_api_app --factory `
  --host 127.0.0.1 --port 8000
```

```powershell
pnpm --dir web dev
```

健康检查：

```text
GET /api/v1/health/live
GET /api/v1/health/ready
```

本地观测：

```text
GET /api/v1/observability/metrics
GET /api/v1/observability/traces/{trace_id}
```

请求可携带 `X-Trace-ID: <uuid>`。浏览器工作台可从“运行观测”进入指标与 trace 查询页。
Playwright 默认用 8001 启动隔离 API，避免与其他本地项目占用 8000 端口冲突。

## 常用测试

```powershell
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
pnpm --dir web test
pnpm --dir web test:e2e
```

静态门禁：

```powershell
uv run ruff check src tests
uv run ty check src/codeturn
uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
uv run lint-imports
```

## 评测

```powershell
uv run codeturn eval --suite v1
```

Mock 评测使用确定性动作和真实 Docker Sandbox。报告写入 `evaluation/reports/`。

## 演示

按[CodeTurn V1.5 演示手册](runbooks/codeturn-v1-5-demo.md)执行完整投屏流程。
