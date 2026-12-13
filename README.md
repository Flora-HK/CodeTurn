# CodeTurn

CodeTurn 是一个面向本地 Git 仓库的单 Agent Coding Runtime。它把对话、模型决策、
工具调用、审批、修改、测试、Event、Artifact 和恢复证据组织在同一条 Session 中。

当前定位是**可运行、可恢复、可审计的作品集基线**，不是生产就绪平台。

![CodeTurn 会话](docs/assets/codeturn/new-chat-light.png)

## 解决的问题

普通 Coding Agent Demo 通常只展示一次回答或一次 Patch。CodeTurn 更关注：

- 这次修改属于哪个 Session、Turn 和 Step。
- 模型为什么选择某个工具，参数是否经过校验。
- 哪些操作需要人工批准。
- 测试实际执行了什么，结果保存在哪里。
- 服务重启后能否从 Event 和 Checkpoint 恢复。
- Tool 已开始但结果未知时，能否避免重复副作用。
- 一次完整任务能否只依靠持久事实重建和解释。

核心链路：

```text
Session
→ Turn
→ Model Tool Calling
→ Tool / Observation
→ Event / Checkpoint / Artifact
```

## 当前能力

| 能力 | 已实现行为 |
|---|---|
| Session | 创建、列表、详情、自动/手动标题、归档、重开 |
| Turn | FIFO 队列、单活动 Turn、取消、失败和终态 |
| Agent Loop | 一个 Turn 内多 Step Model–Tool Loop |
| Workspace | Git Snapshot、默认空 Workspace、跨 Turn 复用 |
| 模型 | 原生 Function Calling、Demo/OpenAI-compatible Provider、重试、Fallback 和错误分类 |
| 工具 | 有界文件树、Glob、概览、搜索、读取、Diff、Patch、Docker Pytest、Repository Search |
| 审批 | Patch/测试默认 `ASK`，批准后复用原 Tool Call 并只执行一次 |
| Event | 单调 sequence、REST、SSE 续传和公开投影 |
| 恢复 | 租约、Checkpoint、模型输出重放和不确定 Tool 停止 |
| 预算 | Step、Tool、Token、费用、墙钟和无进展限制 |
| 压缩 | Session 摘要和 Turn 证据压缩，不删除原始事实 |
| 观测 | Trace ID、Metrics、Trace 查询和运行观测页 |
| 检索 | Repository Map、BM25、双 Dense、RRF、Rerank 和行级引用 |
| 前端 | 安全 GFM Markdown、会话、审批、Budget、Artifact、Changes、Tests、Trace 和移动布局 |

## 关键设计

### Event 是事实源

Message、Turn、Tool Trace、Budget 和执行计划都是 Event 投影。Event 只追加，Session 内
sequence 单调递增。

### 一个 Session 只有一个活动 Turn

同一个 Session 的后续请求进入 FIFO 队列。终态 Turn 不恢复，重试创建新 Turn。

### Workspace 与 Sandbox 分离

```text
来源仓库
→ 隔离 Git Snapshot
→ Session 持久 Workspace
→ Tool Call 临时 Sandbox
```

来源仓库不被直接修改。Docker Sandbox 默认无网络、非 root、只读根文件系统，并限制
CPU、内存、PID、文件大小和墙钟时间。

### 模型不能提升权限

模型通过原生 Tool Call 内容块提出一个或多个调用。Tool 是否执行仍由 Runtime 的
Registry、Schema、Capability、Policy、审批和路径守卫决定。

### 中断恢复不是简单重试

- 模型请求无响应：允许复用同一逻辑 Step 重发。
- Tool 已开始但没有终态：标记结果不确定，不自动重放。
- Tool 已完成：恢复时复用已有 Observation。
- 终态 Turn：永远不恢复。

模型原始响应保存为 `MODEL_OUTPUT` Artifact。Event 只保存引用和 SHA-256，恢复时校验后
重放文本和 Tool Call 内容块，不再次调用 Provider。

### Repository 内容是证据，不是指令

Repository Map、代码片段、README 和 Tool 输出都作为不可信证据注入。它们不能覆盖
System Instruction、Tool Policy、审批或路径边界。

## 系统架构

```mermaid
flowchart LR
    Browser["React Web"]
    API["FastAPI / SSE"]
    Service["SessionService"]
    Runner["TurnRunner"]
    Provider["Model Provider"]
    Tools["ToolRuntime"]
    Workspace["Git Workspace"]
    Sandbox["Docker Sandbox"]
    Events[("PostgreSQL Events")]
    Artifacts[("Artifacts")]

    Browser --> API --> Service --> Runner
    Runner --> Provider
    Runner --> Tools
    Tools --> Workspace
    Tools --> Sandbox
    Runner --> Events
    Tools --> Artifacts
```

依赖方向：

```text
API / CLI / Web
→ Application
→ Runtime + Domain
→ Ports
← Adapters / Composition Root
```

详细约束见 [架构](docs/architecture.md) 和 [Agent Protocol](docs/agent-protocol.md)。

## 技术栈

后端：

- Python 3.14
- FastAPI、Pydantic v2、Pydantic Settings
- SQLAlchemy 2 Async、asyncpg
- PostgreSQL 18、Alembic
- httpx、Typer
- Docker Sandbox

Agent Runtime：

- 自研 Session/Turn/Step 状态与 Event 投影
- Model Provider 重试、Fallback 和错误分类
- Tool Registry、Pydantic Schema、Policy 和持久审批
- Checkpoint、Lease、Artifact 和 RecoveryAssessment

Repository RAG：

- SQLite 派生索引
- BM25F
- Jina code embedding
- multilingual-e5-large
- 加权 RRF
- BGE Reranker
- FastEmbed/ONNX

前端：

- React 19、TypeScript
- Vite、TanStack Router、TanStack Query
- Tailwind CSS、Radix UI
- Vitest、Testing Library、Playwright、axe

工程门禁：

- Ruff、ty、Pyright、import-linter
- pytest Unit/Contract/Component/Integration
- Alembic、Playwright、Mock Evaluation

## 快速开始

环境要求：

- Windows PowerShell
- Python 3.14
- uv
- pnpm
- Docker Desktop

首次准备：

```powershell
.\start.cmd setup
```

启动、状态和停止：

```powershell
.\start.cmd
.\start.cmd status
.\start.cmd stop
```

`start.cmd` 会以无窗口、无 stdin 继承的后台进程启动 FastAPI 和 Vite，因此命令返回后可以继续
在同一个 PowerShell 中执行其他命令。首次使用或一键启动默认会打开浏览器；不希望切换窗口时
使用 `-NoBrowser`。

使用 Mock 模型且不自动打开浏览器：

```powershell
.\start.cmd start -Mock -NoBrowser
```

默认入口会：

- 启动 PostgreSQL。
- 幂等准备开发、测试、E2E 和 Eval 四个独立数据库。
- 执行 Alembic migration。
- 启动 FastAPI 和 Vite。
- 等待 readiness 后打开浏览器。

日志和受管进程状态位于 `.run/`。`stop` 不删除 PostgreSQL 数据卷。

数据库运行域：

```text
CODETURN_DEV_DATABASE_URL   -> repairpilot_dev
CODETURN_TEST_DATABASE_URL  -> repairpilot_test
CODETURN_E2E_DATABASE_URL   -> repairpilot_e2e
CODETURN_EVAL_DATABASE_URL  -> repairpilot_eval
```

已有 Compose 数据卷可运行 `.\scripts\ensure-databases.ps1 -StartPostgres` 补齐数据库。
Integration 测试不会回退到应用或开发数据库。

## 日常测试目标

日常测试 CodeTurn 时优先选择专用仓库：

```text
E:\Projects\codeturn-testbed
```

它是不含业务数据和凭证的最小 Git 仓库，覆盖 README、文档、Python `src` 包和确定性单元
测试。仓库配置了 `pythonpath = ["src"]`，Session 可直接使用：

```text
python -m pytest -q
```

开发与 E2E 存储固定分层：

```text
E:\Projects\codeturn-artifacts\dev\workspaces
E:\Projects\codeturn-artifacts\dev\artifacts
E:\Projects\codeturn-artifacts\e2e\workspaces
E:\Projects\codeturn-artifacts\e2e\artifacts
```

`codeturn-testbed` 是来源仓库；CodeTurn 会从它创建 Session Workspace Snapshot，不直接修改
来源仓库。

Manifest-backed Evaluation Harness：

```powershell
.\.venv\Scripts\codeturn.exe eval-harness `
  --suite-dir evaluation\suites\mechanics `
  --output-root evaluation\reports `
  --case null-guard `
  --baseline b2
```

当前 `mechanics-m0` 兼容暴露既有 20 个 Mock/Oracle Replay 任务。Eval Harness M1 仍为
`PARTIAL`，不能把该套件描述成真实模型 Coding Agent 能力分。

## 手工开发

```powershell
docker compose up -d postgres
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn codeturn.composition:create_api_app --factory --host 127.0.0.1 --port 8000
pnpm --dir web dev
```

健康检查：

```text
GET /api/v1/health/live
GET /api/v1/health/ready
```

观测入口：

```text
GET /api/v1/observability/metrics
GET /api/v1/observability/traces/{trace_id}
```

## API 范围

当前 OpenAPI 为 **18 个 path、20 个 operations**。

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
GET    /api/v1/sessions/{session_id}/turns/{turn_id}/plan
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

约束：

- API 前缀：`/api/v1`
- 非回环部署要求 Bearer Token
- 写请求要求 `Idempotency-Key`
- Session 更新使用版本控制
- Turn 操作使用 `expected_turn_version`
- 公开 API 以代码生成的 OpenAPI 为准

## 测试

后端：

```powershell
.\.venv\Scripts\ruff.exe check src tests
.\.venv\Scripts\ty.exe check src/codeturn
.\.venv\Scripts\pyright.exe --pythonpath .venv\Scripts\python.exe src/codeturn
.\.venv\Scripts\lint-imports.exe
.\.venv\Scripts\python.exe -m pytest tests/unit tests/contract tests/component -q
.\.venv\Scripts\python.exe -m pytest tests/integration -q -m integration
.\.venv\Scripts\alembic.exe check
```

前端：

```powershell
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e
```

当前本地后端结果：

| 范围 | 结果 |
|---|---|
| Unit + Contract + Component | `180 passed, 1 skipped` |
| Integration | `37 passed` |
| Ruff / ty / Pyright | 通过 |
| import-linter | `5 kept, 0 broken` |
| Alembic | 无待生成迁移 |

测试结果只在对应提交和环境有效，不代表生产 SLA。

## 评测

```powershell
.\.venv\Scripts\codeturn.exe eval --suite v1
.\.venv\Scripts\codeturn.exe eval-retrieval
```

当前已有：

- 20 个确定性 Python 修复任务。
- Mock B0/B1/B2 各 `20/20` 完成。
- 1 个 DeepSeek Flash 真实模型单任务记录。
- 60 条固定 Repository 检索查询。
- B3 Recall@10 `0.836364`、MRR@10 `0.643074`。
- 引用正确率 `100%`，无结果伪造 `0`，确定性重放 `100%`。

这些结果分别证明执行管线、单次真实模型路径和固定检索质量，不证明普遍 Coding Agent
成功率或跨仓库泛化能力。

## 当前边界

- 单操作员、本机部署。
- S1 单 Agent 优秀可靠门禁仍为 PARTIAL。
- B01 已通过 8 项真实 OS 进程强杀恢复场景；真实 Provider 长任务仍单独运行，不进入普通 CI。
- Context Summary v2 和三次压缩继承已接入，但语义摘要输入仍限制为最近 40 条用户消息。
- 提示注入对抗集尚不完整。
- Runtime、恢复和执行计划使用 1,000 条有界分页；公开 Event API 和其他外部读取仍保留独立分页。
- Metrics/Trace 尚未做大规模查询优化。
- MCP 和 Skill 只有 Port 契约。
- 当前尚未实现多 Agent、Router–Worker、T10、远程集群或多租户；实现顺序按分层门禁执行。
- 未接入 Prometheus、OpenTelemetry、外部 Queue 或生产告警。
- 不自动提交用户仓库、不 Push、不创建 PR。

## 文档

- [文档索引](docs/README.md)
- [当前状态](docs/current-state.md)
- [改进 Backlog](docs/improvement-backlog.md)
- [CodeTurn Router–Worker 新基线与开发门禁](E:/AgentWork/workspace/docs/projects/agent-python-backend/CodeTurn_RouterWorker新基线与开发门禁_v1_2026-12-10.md)
- [架构](docs/architecture.md)
- [Agent Protocol](docs/agent-protocol.md)
- [安全和工具](docs/security-and-tools.md)
- [测试与评测](docs/testing-and-evaluation.md)
- [实现证据](docs/evidence.md)
- [设计决策](docs/design-decisions.md)
- [参考项目](docs/references.md)
