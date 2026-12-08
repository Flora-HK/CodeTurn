# CodeTurn · Session-first Coding Agent Runtime

面向本地 Git 仓库的持续交互式 Coding Agent：从一句任务开始，把对话、模型决策、工具调用、审批、变更、测试和恢复证据组织在同一条可追溯的 Session 中。

![Version](https://img.shields.io/badge/version-0.2.0-2563eb?style=flat-square)
![API](https://img.shields.io/badge/OpenAPI-19_operations-0f766e?style=flat-square)
![UI](https://img.shields.io/badge/UI-desktop_%2B_mobile-7c3aed?style=flat-square)
![Verification](https://img.shields.io/badge/current_gate-158_passed-15803d?style=flat-square)

![CodeTurn 新聊天](docs/assets/codeturn/new-chat-light.png)

> 真实 Playwright 截图；数据来自本地测试与 Demo Provider。

## 项目定位

一次性 Coding Agent 通常只返回一段代码，难以回答这些问题：

- 这次修改属于哪一轮任务？
- 模型为什么调用某个工具？
- 哪些操作需要人工批准？
- 测试到底执行了什么，结果如何保存？
- 进程重启后能否继续之前的会话？
- 工具执行失败后，如何避免重复副作用？
- 完整执行过程能否在不增加后端字段的情况下重新投影？

CodeTurn 以 **Session** 为长期聚合，以 **Turn** 为一次用户请求的执行生命周期，以 **Event** 为事实源：

```text
Session
→ Turn
→ ModelDecision
→ Tool / Observation
→ Event / Checkpoint / Artifact
```

项目适合以下场景：

- 在本机 Git 仓库中完成分析、修改和测试任务；
- 观察 Coding Agent 的决策、工具和审批过程；
- 验证 Session 排队、恢复、取消、归档和上下文压缩；
- 作为 Agent Runtime、全栈工程和可观测性作品集展示。

## 当前产品形态

当前 Web 工作台只保留一个“新聊天”入口：

- 在中央输入首条提示词后原子创建 Session、首个 Turn 和首条消息。
- 可绑定 `CODETURN_ALLOWED_WORKSPACE_ROOT` 内的 Git 仓库。
- 不选择仓库时，创建独立默认 Workspace；不依赖原仓库，也不会修改来源目录。
- 第一条提示词触发模型自动命名，失败时降级为中文首句摘要。
- 会话标题可手动重命名，并与历史列表实时同步。
- 未发送的提示词和仓库选择会作为单份草稿保存在浏览器本地。
- 旧 `CHAT` Session 继续兼容读取和操作，但新界面不再创建纯聊天会话。

## 核心能力

| 能力 | 已实现行为 |
| --- | --- |
| 新聊天 | 首条提示词、可选仓库、单份草稿恢复、原子启动 |
| Session | 列表、详情、自动命名、手动重命名、归档、重开 |
| Turn | FIFO 排队、单活动 Turn、取消、失败和终态恢复 |
| Workspace | 仓库 Snapshot、默认空 Workspace、跨 Turn 持久复用 |
| 模型 | Demo/OpenAI-compatible Provider、有界重试、确定性 Fallback、自动标题生成 |
| 工具 | `list_files`、`search_code`、`read_file`、`git_diff`、`apply_patch`、`run_tests` |
| 审批 | Patch/测试显式审批；批准后复用原 Tool Call 和参数 |
| Event | 单调 sequence、REST 查询、SSE 续传、前端投影 |
| 恢复 | Turn 租约、Checkpoint、启动恢复、未知副作用不自动重试 |
| 压缩 | Session 摘要和 Turn 工具证据双层压缩，原始证据不删除 |
| 证据 | Budget、Artifact、Changes、Tests、Tool Trace、原始 Event |
| 观测 | `X-Trace-ID`、Event 派生 Metrics、Trace 查询、运行观测页 |
| Web UI | 专注对话、内联审批、自适应证据抽屉、明暗主题、移动端 |

## 业务闭环

```mermaid
flowchart LR
    New["新聊天<br/>首条提示词"]
    Session["Session<br/>长期会话"]
    Queue["Turn<br/>QUEUED"]
    Run["Turn<br/>RUNNING"]
    Decision["ModelDecision"]
    Approval["Policy / Approval"]
    Tool["Tool / Sandbox"]
    Evidence["Observation / Artifact"]
    Event["Event Sequence"]
    Done["COMPLETED / FAILED / CANCELLED"]

    New --> Session --> Queue --> Run --> Decision
    Decision -->|"RESPOND"| Done
    Decision -->|"CALL_TOOL"| Approval --> Tool --> Evidence --> Event --> Run
    Run --> Done
    Event -. "恢复与投影" .-> Session
```

一次完整使用流程：

1. 在新聊天页输入任务，可选择一个允许根目录内的 Git 仓库。
2. 点击“开始会话”后，Session、首条 Message、首个 Turn 和初始 Event 一次提交。
3. Turn 获取运行权，模型选择直接回复或调用工具。
4. Patch 和测试进入审批；其他工具根据 Capability 和 Policy 执行。
5. 工具结果形成 Observation，必要时生成 Artifact。
6. Web 通过 REST 和 SSE 投影对话、执行摘要、Budget、Changes、Tests 和 Trace。
7. Turn 完成、失败或取消后形成终态；后续消息在同一 Session 中创建新 Turn。

## 工程亮点

### Event 是执行事实源

- Message、Turn、Tool Trace、Budget 和 Web 视图都是投影。
- Event sequence 在 Session 内单调递增并保持唯一。
- 终态 Turn 不恢复，重试总是创建新 Turn。
- 加载 500 条事件后仍可通过原始 Event 抽屉查看当前已获取的全部记录。

### 原子启动与幂等

- `POST /sessions/start` 在一个持久化事务中写入 Session、首条消息、首个 Turn 和初始 Event。
- 启动失败不会留下孤立空会话。
- 写请求要求 `Idempotency-Key`。
- 同键同载荷返回首次结果；同键不同载荷返回稳定冲突。
- Session 标题、归档、审批和 Turn 状态使用版本或 sequence 进行并发保护。

### Workspace 隔离

```text
来源仓库 / 默认 Workspace
→ 隔离 Git Snapshot
→ Session 持久 Workspace
→ Tool Call 临时 Sandbox
```

- 来源仓库不会被直接修改。
- 每个 Turn 附着同一 Session Workspace，完成后形成隔离快照 Commit。
- Sandbox 默认无网络、非 root、只读根文件系统，并限制 CPU、内存、PID、文件大小和墙钟时间。
- 路径逃逸、绝对路径、Windows Drive、UNC、ADS 和符号链接逃逸默认拒绝。

### 审批与恢复

- 模型不能自行批准工具或提升 Capability。
- `apply_patch` 和 `run_tests` 默认 `ASK`。
- 审批记录持久化，批准后复用原 `tool_call_id` 和原始参数。
- `TOOL_STARTED` 缺少终态 Observation 时视为不确定副作用，恢复不会自动重试。
- Turn 恢复依赖 Event、Checkpoint、租约和工作区元数据，不依赖进程内任务对象。

### 上下文压缩

- Session 摘要保留目标、约束、决定、未解决问题和下一步。
- Turn 证据压缩保留工具结果、测试、变更和失败信息。
- 压缩不删除原始 Event、Message 或 Artifact。
- 前端从摘要快速恢复上下文，也能按需展开回查原始记录。

## 系统架构

```mermaid
flowchart LR
    Browser["Browser"]

    subgraph Web["React Web"]
        Router["TanStack Router"]
        Query["TanStack Query"]
        SSE["fetch SSE"]
    end

    subgraph API["FastAPI /api/v1"]
        Routes["Session / Workspace / Health Routes"]
        Auth["Operator Auth"]
        Stream["Event Stream"]
    end

    subgraph App["Application"]
        Service["SessionService"]
        Runner["TurnRunner"]
        Compact["Context Compaction"]
    end

    subgraph Ports["Ports"]
        Store["SessionStore"]
        Model["ModelProvider"]
        Workspace["WorkspaceRuntime"]
        Sandbox["SandboxProvider"]
        Artifacts["ArtifactStore"]
    end

    subgraph Adapters["Adapters / Composition"]
        PG[(PostgreSQL)]
        Git["Git Snapshot"]
        Docker["Docker Sandbox"]
        Provider["Demo / OpenAI-compatible"]
    end

    Browser --> Router --> Query
    Browser --> SSE
    Query --> Routes
    SSE --> Stream
    Routes --> Auth --> Service
    Service --> Runner
    Service --> Compact
    Runner --> Model
    Runner --> Workspace
    Runner --> Sandbox
    Service --> Store
    Service --> Artifacts
    Store --> PG
    Workspace --> Git
    Sandbox --> Docker
    Model --> Provider
```

CodeTurn 使用模块化单体和轻量六边形边界：

- `domain` 不依赖 FastAPI、SQLAlchemy、Docker、httpx 或模型 SDK。
- `runtime` 只依赖 Domain 和 Ports。
- `api` 不直接导入 Adapters。
- 外部模型和 Sandbox 调用期间不持有数据库写事务。
- 一个 Turn 正在运行时，同一 Session 的其他 Turn 保持 FIFO 排队。

## 技术栈

| 层 | 技术 |
| --- | --- |
| 后端 | Python 3.14、FastAPI、Pydantic、SQLAlchemy async |
| 数据库 | PostgreSQL 18、Alembic |
| Agent Runtime | SessionService、TurnRunner、Tool Runtime、Compaction |
| Workspace | Git Snapshot、本地持久 Workspace |
| Sandbox | Docker、无网络、资源限制、一次性 Tool Call |
| 模型 | 确定性 Demo Provider、OpenAI-compatible Provider |
| 前端 | React 19、TypeScript 5.9、Vite 8 |
| 路由与状态 | TanStack Router、TanStack Query |
| UI | Tailwind CSS 4、Radix UI、Lucide |
| 测试 | pytest、Vitest、Testing Library、Playwright、axe-core |
| 工具链 | uv、pnpm、Docker Compose |

## 前端设计

界面采用“专注对话”布局：

- 左侧轻量 Session Rail，主区域只保留一个会话工作区。
- 默认证据关闭，概览、变更、测试和 Trace 放入自适应抽屉。
- 审批始终内联显示在 Composer 上方。
- 宽屏证据抽屉挤压对话区，中等宽度浮层显示，手机使用底部 Sheet。
- 首条提示词位于页面中央；发送后固定到底部 Composer。
- 支持跟随系统、浅色和深色主题。

### 新聊天与会话

| 新聊天 | 会话与证据 |
| --- | --- |
| ![新聊天](docs/assets/codeturn/new-chat-light.png) | ![会话与证据](docs/assets/codeturn/session-evidence-light.png) |

| 内联审批 | 深色主题 |
| --- | --- |
| ![内联审批](docs/assets/codeturn/approval-inline-light.png) | ![深色主题](docs/assets/codeturn/session-dark.png) |

<p align="center">
  <img src="docs/assets/codeturn/new-chat-mobile.png" alt="移动端新聊天" width="360">
</p>

### 页面范围

- `/sessions`：新聊天、单份草稿、可选仓库和最近会话。
- `/sessions/{sessionId}`：对话、执行摘要、Composer、内联审批、重命名和证据抽屉。
- `/`：恢复最近有效 Session；没有 Session 时进入新聊天。

### 响应式与可访问性

- 验收视口：1440×900、1024×768、768×1024、390×844、320×844。
- 深色和浅色均执行 axe WCAG 2 A/AA 扫描。
- 交互目标至少 44×44px。
- Dialog、Sheet 和 Tabs 基于 Radix，保留焦点管理与 Escape 关闭。
- reduced-motion 下关闭非必要过渡。
- 图标按钮带可访问名称，状态同时使用文字和颜色表达。

## 快速开始

### 环境要求

- Windows PowerShell
- Python 3.14
- [uv](https://docs.astral.sh/uv/)
- Docker Desktop
- pnpm
- Git

项目使用仓库内 `.venv` 和 `web/node_modules`，不向全局 Python 安装业务依赖。

### 一键启动日常开发

首次准备：

```powershell
.\start.cmd setup
```

之后双击 `start.cmd`，或直接运行：

```powershell
.\start.cmd
```

入口会自动检查 `.env`、Docker、Python 环境和 Sandbox 镜像，启动 PostgreSQL、执行迁移、
启动 FastAPI 与 Vite，等待 `/api/v1/health/ready` 后打开浏览器。

```powershell
.\start.cmd status
.\start.cmd stop
```

默认使用 `8000` 和 `5173`，日志与受管 PID 位于 `.run/`。常用选项：

```powershell
.\start.cmd start -Mock -NoBrowser
.\start.cmd start -ApiPort 8010 -WebPort 5183
```

`Stop` 只终止经 PID 和进程启动时间验证的 CodeTurn 进程树，不删除 PostgreSQL 数据卷。
日常启动不会重复安装依赖或构建 Sandbox；只有 `setup` 执行这些耗时操作。
Vite 会严格使用指定端口；端口被占用时启动器立即报错，不会自动漂移到其他端口。

### 手动预检与依赖准备

```powershell
.\scripts\reproduce.ps1 -Mode Check
.\scripts\reproduce.ps1 -Mode Dependencies
.\scripts\reproduce.ps1 -Mode Smoke
```

`Smoke` 运行完整的 API → Session → Turn → 多 Step Tool Loop → Event/SSE 冒烟链路；
`Baseline` 继续执行静态检查、后端测试、前端测试、构建和浏览器 E2E。脚本不会读取或
打印 `.env`、密钥或客户数据。

### 手动安装依赖与配置

```powershell
Set-Location E:\Projects\repairpilot
uv sync --all-groups
Copy-Item .env.example .env
```

至少确认以下配置：

```dotenv
CODETURN_DATABASE_URL=postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test
CODETURN_ALLOWED_WORKSPACE_ROOT=E:/Projects
CODETURN_WORKSPACE_ROOT=E:/Projects/codeturn-artifacts/workspaces
CODETURN_ARTIFACT_ROOT=E:/Projects/codeturn-artifacts/artifacts
```

README 不包含真实模型密钥或数据库密码。`.env` 不提交到 Git。

### 手动启动 PostgreSQL

```powershell
docker compose up -d --wait postgres
```

预期状态：

```powershell
docker compose ps
```

`postgres` 服务应为 `healthy`，监听 `127.0.0.1:5433`。

### 手动构建 Sandbox 并迁移数据库

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
uv run alembic upgrade head
```

Sandbox 镜像用于真实 Pytest 执行。只浏览默认 Workspace 和已配置仓库时，也建议先完成镜像构建。

### 手动启动 API

```powershell
uv run uvicorn codeturn.composition:create_api_app --factory `
  --host 127.0.0.1 --port 8000
```

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/live
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
```

Swagger UI：

- <http://127.0.0.1:8000/docs>
- <http://127.0.0.1:8000/openapi.json>

### 手动启动 Web

另开一个 PowerShell：

```powershell
pnpm --dir E:\Projects\repairpilot\web install
pnpm --dir E:\Projects\repairpilot\web dev
```

打开 <http://127.0.0.1:5173>。

### 配置模型

未配置模型时，Runtime 使用确定性 Demo Provider，可体验 Session、Turn、Event、Workspace 和审批 UI。

配置以下变量启用 OpenAI-compatible 模型：

```dotenv
CODETURN_MODEL_BASE_URL=https://your-provider.example/v1
CODETURN_MODEL_API_KEY=your-key
CODETURN_MODEL_NAME=your-model
CODETURN_MODEL_PROVIDER=auto
```

可选参数：

```dotenv
CODETURN_MODEL_TEMPERATURE=0
CODETURN_MODEL_JSON_MODE=1
CODETURN_MODEL_TIMEOUT_SECONDS=60
CODETURN_MODEL_MAX_RETRIES=2
CODETURN_MODEL_RETRY_BASE_DELAY_SECONDS=0.25
CODETURN_MODEL_RETRY_MAX_DELAY_SECONDS=4
CODETURN_MODEL_RETRY_JITTER_RATIO=0.2
CODETURN_MODEL_FALLBACK_PROVIDER=mock
```

模型请求对 429、5xx、超时、连接错误和非法响应执行有界指数退避。认证和普通 4xx
立即失败。重试只重复模型请求，不执行或重放 Tool；耗尽后可返回确定性降级响应或关闭
Fallback。可靠性指标当前为进程内快照，属于本地验证，不是生产 SLA。

自动化测试可强制使用 Demo Provider：

```dotenv
CODETURN_MODEL_PROVIDER=mock
```

修改 `.env` 后需要重启 API。

### 停止服务

前端和 API 终端分别按 `Ctrl+C`。

保留数据库数据并停止容器：

```powershell
docker compose stop postgres
```

不要使用 `docker compose down -v`，除非明确需要删除 PostgreSQL 数据卷。

## 使用示例

### 默认 Workspace

1. 打开“新聊天”。
2. 不选择仓库，输入“请检查当前工作区并给出修改建议”。
3. 点击“开始会话”。
4. CodeTurn 创建独立默认 Workspace，并立即进入会话。

### 仓库 Session

1. 点击“选择仓库”。
2. 在 Windows 文件夹选择器中选中 `E:/Projects` 内某个 Git 仓库根目录。
3. 输入任务并开始会话。
4. Patch 和测试触发审批；执行记录抽屉显示 Changes、Tests 和 Trace。

### 恢复与归档

- 刷新页面后，`/` 会恢复最近打开的 ACTIVE Session。
- Session Rail 可切换 ACTIVE 和 ARCHIVED。
- 归档保留 Workspace 和证据；重新打开后可继续发送消息。

## API 范围

当前 OpenAPI 包含 **17 个 path、19 个 operations**：

| 分组 | 主要内容 |
| --- | --- |
| Session | 创建、原子启动、列表、详情、重命名、归档、重开 |
| Message / Turn | 发送消息、取消活动 Turn |
| Approval | 提交批准或拒绝 |
| Event | Event 列表、SSE Event Stream |
| Observability | HTTP/Turn/Model/Tool/Approval/Context 指标与 Trace 查询 |
| Artifact | Artifact 列表与文本读取 |
| Workspace | 本地 Windows 仓库文件夹选择 |
| Health | live 与 ready |

完整接口：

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
GET    /api/v1/observability/metrics
GET    /api/v1/observability/traces/{trace_id}
GET    /api/v1/sessions/{session_id}/artifacts
GET    /api/v1/sessions/{session_id}/artifacts/{artifact_id}
POST   /api/v1/workspaces/pick-repository
GET    /api/v1/health/live
GET    /api/v1/health/ready
```

通用约束：

- API 前缀：`/api/v1`
- 认证：`Authorization: Bearer <operator-token>`
- 回环地址开发模式允许空操作员令牌
- 写请求要求 `Idempotency-Key`
- 会话并发更新使用 `expected_session_version`
- Turn 操作使用 `expected_turn_version`
- 稳定错误码通过统一 `error.code` / `error.message` 返回

## 目录结构

```text
repairpilot/
├── src/codeturn/
│   ├── api/                    # FastAPI 路由、认证、投影和 SSE
│   ├── application/            # SessionService、排队、审批、标题和投影
│   ├── domain/                 # Session、Turn、Event、Workspace 等领域模型
│   ├── runtime/                # TurnRunner、Tool Runtime、Context/Evidence 压缩
│   ├── ports/                  # 模型、Workspace、Sandbox、Artifact 和 Picker 接口
│   ├── adapters/               # PostgreSQL、Git、Docker、模型、文件夹选择器
│   ├── observability.py        # Trace、HTTP Metrics 和 Event 指标投影
│   ├── config/                 # Pydantic Settings
│   ├── cli/                    # codeturn CLI
│   └── composition.py          # 应用装配根
├── migrations/                 # Alembic 迁移
├── tests/
│   ├── unit/                   # 领域、Runtime、API 单元测试
│   ├── contract/               # API、OpenAPI、Agent 协议
│   ├── component/              # Session、Turn、工具、审批和压缩
│   └── integration/            # PostgreSQL、Git、Docker、SSE、API
├── web/
│   ├── src/                    # React 工作台
│   ├── tests/                  # Vitest 与 Playwright
│   └── test-results/           # 本地 Playwright 输出，不作为权威截图目录
├── evaluation/                 # 20 个确定性 Python 修复任务与报告
├── docs/
│   ├── adr/                    # 架构决策
│   ├── engineering/            # 架构、协议、Sandbox、测试与路线图
│   ├── superpowers/            # 已批准设计和实施计划
│   ├── runbooks/               # 演示与操作手册
│   └── assets/codeturn/        # README 使用的真实截图
├── docker/sandbox/             # Sandbox 镜像
├── compose.yaml                # PostgreSQL
└── pyproject.toml
```

## 测试与质量门禁

### 开发中

```powershell
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
```

### 后端快速检查

```powershell
uv run pytest tests/unit tests/contract tests/component -q
uv run ruff check src tests
uv run ty check src/codeturn
uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
uv run lint-imports
```

### PostgreSQL、Docker 与 API 集成

```powershell
$env:CODETURN_DATABASE_URL="postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"
uv run pytest tests/integration -q -m integration
uv run alembic check
```

### 浏览器 E2E

```powershell
pnpm --dir web test:e2e
```

Playwright 自动启动：

- PostgreSQL 测试库
- FastAPI `127.0.0.1:8001`（可通过 `CODETURN_E2E_API_PORT` 覆盖，避免与其他本地项目冲突）
- Vite `127.0.0.1:5173`
- `CODETURN_MODEL_PROVIDER=mock`

E2E 覆盖：

- 新聊天 → 原子创建 Session → 首个 Turn。
- 默认 Workspace 和仓库 Workspace。
- 草稿提示词与仓库恢复。
- 自动标题事件、手动重命名和版本冲突。
- SSE、审批、归档和恢复。
- 运行指标、Trace 查询和观测页可访问性。
- 桌面、移动、浅色、深色、axe 和横向溢出。

### 当前验收基线

2026-12-05 当前分支 `task/codex/2026-12-05-t03-observability`：

| 范围 | 结果 |
| --- | --- |
| Unit + Contract + Component | 83 passed，1 skipped |
| PostgreSQL + Docker Integration | 23 passed |
| Web Vitest | 31 passed |
| Playwright Desktop + Mobile | 21 passed，3 skipped |
| Ruff / ty / Pyright | 通过 |
| import-linter | 5 contracts kept |
| Alembic | 无待生成迁移 |
| TypeScript + Vite build | 通过 |

Windows 当前用户无法创建符号链接，因此一个符号链接安全用例在支持该能力的环境执行。Playwright 的 3 个 skipped 是只运行一次的重复响应式矩阵。完整命令和实际输出摘要见
[T01 基线证据](docs/evidence/codeturn-t01-baseline_2026-12-03.md)、
[T02 可靠性证据](docs/evidence/codeturn-t02-model-reliability_2026-12-03.md) 与
[T03 观测证据](docs/evidence/codeturn-t03-observability_2026-12-05.md)。

这些数字是特定提交上的验收快照，不是永久容量或性能指标。

## 评测

Evaluation 提供 20 个确定性 Python 修复任务，覆盖：

- API 契约和状态码；
- 边界值、空输入和错误回退；
- 日期、小数、分页和字符串归一化；
- 多文件依赖、稳定去重和已有测试回归；
- 真实 Workspace Patch、Pytest 和 Event 证据链。

运行 Mock 评测：

```powershell
uv run codeturn eval --suite v1
```

报告写入 `evaluation/reports/`。Mock 评测需要 Docker Sandbox；真实模型评测必须单独配置、显式运行，并记录模型、成本、Token 和失败分类。

## 当前边界与生产化缺口

CodeTurn 当前定位是**可运行、可恢复、可通过自动化验收的本地 Coding Agent 演示基线**，不是生产就绪平台。

明确边界：

- 单操作员、本机、本地 Web。
- 不提供多租户、团队权限或远程工作区。
- 一个模型决策最多选择一个 Action；一个 Turn 在预算内可循环多个 Model–Tool Step。
- MCP、Skill 管理和 Repository 向量检索只有 Port 契约。
- 不包含 MCP Server、Skill 市场或向量数据库。
- 不提供后台常驻 Shell。
- 不自动创建 PR，也不直接修改来源仓库。
- Windows 原生仓库选择器仅在回环地址可用。
- 未验证生产部署、备份恢复、密钥轮换、HA、容量和长时间稳定性。
- 真实模型调用依赖外部 Provider；自动标题失败会降级为首句摘要。
- HTTP 请求指标保存在进程内，尚未接入 Prometheus、OpenTelemetry 或生产告警。

## 项目文档

根目录 `README.md` 是项目总览和启动入口。

- [文档索引](docs/README.md)
- [开发手册](docs/development.md)
- [Runtime 目标设计](docs/superpowers/specs/2026-11-29-interactive-coding-agent-runtime-design.md)
- [统一新聊天与仓库选择设计](docs/superpowers/specs/2026-11-30-unified-new-chat-title-and-repository-picker-design.md)
- [Codex-inspired UI 设计](docs/superpowers/specs/2026-11-30-codeturn-codex-inspired-ui-design.md)
- [架构约束](docs/engineering/architecture.md)
- [验证证据](docs/evidence/README.md)
- [Agent Protocol](docs/engineering/agent-protocol.md)
- [Tool / Workspace / Sandbox](docs/engineering/tools-and-sandbox.md)
- [开发任务分级与工作流](docs/engineering/development-workflow.md)
- [测试与评测](docs/engineering/testing-and-evaluation.md)
- [路线图](docs/engineering/roadmap.md)
- [ADR](docs/adr/)
