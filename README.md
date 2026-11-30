# CodeTurn

> A session-first, traceable coding agent runtime

CodeTurn 是一个面向本地 Git 仓库的持续交互式 Coding Agent Runtime。产品中心是
Session，而不是一次性修复 Run：

```text
Session
→ Turn
→ Step
→ ModelDecision
→ Tool / Observation
→ Event / Checkpoint / Artifact
```

首版目标架构见
[交互式 Coding Agent Runtime 设计](docs/superpowers/specs/2026-11-29-interactive-coding-agent-runtime-design.md)，
实施状态见[当前进度](docs/engineering/progress.md)。

## 已实现能力

- 统一的新聊天入口和 Workspace Session。
- 一个 Workspace Session 可绑定 Git 仓库；未选择仓库时创建独立默认 Workspace。
- 第一条提示词自动生成会话标题，并支持手动重命名。
- 本地后端可唤起 Windows 文件夹选择器选择允许根目录内的 Git 仓库。
- 同一 Session 连续多轮对话，最多一个活动 Turn，其余 FIFO 排队。
- Mock/Demo Provider 与 OpenAI-compatible Provider。
- 内置 `list_files`、`search_code`、`read_file`、`git_diff`、`apply_patch`、
  `run_tests`。
- Patch 和测试需要显式审批；批准后按原 Tool Call ID 最多执行一次。
- Session 级 SSE、断线续传、取消、审批、租约和重启恢复。
- PostgreSQL Session、Turn、Message、Event、Checkpoint、Artifact。
- Session 摘要 + Turn 工具证据双层压缩。
- 本地 React 工作台：对话流、Tool Trace、Changes、Tests、Artifacts、Budget、
  Approval、Compaction、归档和重新打开。
- MCP、Skill 和 Repository Search Port 契约；首版不包含 MCP Server、Skill 市场
  或向量数据库。

Event 是执行事实源。Message、Turn、Tool Trace、Budget 和 Web 视图均为投影。
原始仓库不会被修改；Patch 和测试只作用于隔离 Workspace。

## 快速开始

前置条件：

- Python 3.14
- uv
- Docker Engine 或 Docker Desktop
- PostgreSQL 18，或仓库提供的 Compose 服务
- pnpm

```powershell
Set-Location E:\Projects\repairpilot
uv sync --all-groups
Copy-Item .env.example .env
```

按需修改 `.env`：

```text
CODETURN_DATABASE_URL=postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test
CODETURN_ALLOWED_WORKSPACE_ROOT=E:/Projects
CODETURN_WORKSPACE_ROOT=E:/Projects/codeturn-artifacts/workspaces
CODETURN_ARTIFACT_ROOT=E:/Projects/codeturn-artifacts/artifacts
```

启动基础设施、构建 Sandbox 并迁移数据库：

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker compose up -d postgres
uv run alembic upgrade head
```

启动 API：

```powershell
uv run uvicorn codeturn.composition:create_api_app --factory `
  --host 127.0.0.1 --port 8000
```

启动 Web：

```powershell
Set-Location web
pnpm install
pnpm dev
```

打开 `http://127.0.0.1:5173`。

未配置真实模型时，Composer 使用确定性 Demo Provider。设置以下变量后启用
OpenAI-compatible 模型：

```text
CODETURN_MODEL_BASE_URL
CODETURN_MODEL_API_KEY
CODETURN_MODEL_NAME
```

普通自动化测试可设置 `CODETURN_MODEL_PROVIDER=mock` 强制使用确定性 Demo Provider。

## CLI

```powershell
uv run codeturn version
uv run codeturn doctor
uv run codeturn eval --suite v1
```

`doctor` 只输出配置是否存在，不输出密钥。

## API

```text
POST   /api/v1/sessions
POST   /api/v1/sessions/start
GET    /api/v1/sessions
GET    /api/v1/sessions/{session_id}
PATCH  /api/v1/sessions/{session_id}
POST   /api/v1/sessions/{session_id}/messages
POST   /api/v1/sessions/{session_id}/archive
POST   /api/v1/sessions/{session_id}/unarchive
POST   /api/v1/sessions/{session_id}/turns/{turn_id}/cancel
POST   /api/v1/sessions/{session_id}/approvals/{approval_id}
GET    /api/v1/sessions/{session_id}/events
GET    /api/v1/sessions/{session_id}/events/stream
GET    /api/v1/sessions/{session_id}/artifacts
GET    /api/v1/sessions/{session_id}/artifacts/{artifact_id}
POST   /api/v1/workspaces/pick-repository
```

写请求要求 `Idempotency-Key`。非回环监听要求 Bearer Token。公开响应不包含
Prompt、密钥、完整环境变量或宿主绝对路径。

## 验证

```powershell
uv run pytest tests/unit tests/contract tests/component -q
$env:CODETURN_DATABASE_URL="postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run pytest tests/integration -q -m integration
uv run ruff check src tests
uv run ty check src/codeturn
uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
uv run lint-imports
uv run alembic check
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e
```

真实模型测试与普通 CI 分离，必须显式开启并提供安全配置。

## 边界

- 单操作员、本机、本地 Web。
- 首版不做多租户、团队权限、多 Agent、后台常驻 Shell、自动 PR 或直接提交用户仓库。
- 不引入 LangChain/LangGraph 作为核心 Runtime。
- 第三方概念借鉴和直接复用受
  [参考项目学习与复用约束](docs/engineering/reference-learning-and-reuse.md)约束。
