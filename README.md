# RepairPilot

RepairPilot 是一个面向小型 Python 仓库的可恢复、可审计 Coding Agent Harness。
它让模型在隔离 Workspace 内检索代码、应用补丁、运行测试，并根据真实反馈继续修复，
最终产出可追溯的 Patch、测试证据和运行记录。

> 当前版本：**V1.5 控制面基础开发中**
>
> 基线标签：`v1.09-v1-release`
>
> 项目状态：本地开发与学习用途；V1.5 已完成后端控制面与只读浏览器控制台

## 它解决什么问题

单次 Prompt 生成补丁无法证明修改正确，也难以解释失败过程。RepairPilot 将一次修复
组织成有边界的多轮循环：

```text
任务与验收标准
-> 检索和读取代码
-> 构造上下文
-> 模型生成结构化 Action
-> Tool Policy 校验
-> 在隔离 Workspace 中修改和测试
-> 根据测试反馈继续或停止
-> 输出 Patch、测试证据与 Event 记录
```

核心目标不是提供通用 Agent 平台，而是验证一套能安全执行、失败可定位、中断可恢复、
结果可通过测试和评测复核的 Coding Agent 基础机制。

## V1 能力

- **有界 Agent Loop**：最大 Step、Tool Call、Token、时间和无进展停止条件。
- **结构化行动协议**：`TOOL_CALL`、`REQUEST_APPROVAL` 和 `FINISH` 均经过 Schema
  与策略校验，不接受自由文本控制流。
- **受控工具集**：文件列表、代码搜索、受限读取、Patch、Pytest 和 Git Diff。
- **隔离 Workspace**：从受控 Git 快照创建临时仓库；来源仓库不会被直接修改。
- **Docker Sandbox**：默认禁网、非 root、只读根文件系统，并限制 CPU、内存、PID、
  文件大小和墙钟时间。
- **Event、Checkpoint 与 Resume**：Run、Event、Checkpoint、Artifact 和幂等记录
  持久化到 PostgreSQL，可从安全检查点恢复。
- **Context Compaction**：在预算压力下生成确定性结构化摘要，同时保留原始 Event。
- **CLI 与 REST API**：同步创建、查询、取消和恢复 Run，支持 Artifact 下载。
- **模型与评测**：提供确定性 Mock Provider、OpenAI-compatible Provider、20 个
  Python 修复任务，以及 B0/B1/B2 基线。
- **工程质量门禁**：Ruff、ty、Pyright、import-linter、pytest 和 Alembic。

## V1.5 当前切片

- **异步 Run 启动**：`POST /api/v1/agent/runs/start` 持久化 Run 后返回 `202`，
  执行由受控进程内 Task 托管。
- **持久 Event SSE**：`GET /api/v1/agent/runs/{run_id}/events/stream` 支持从
  `after_sequence` 续传，使用与 REST 相同的公开 Event 投影。
- **人工审批恢复**：`POST /api/v1/agent/runs/{run_id}/approval` 支持批准或拒绝；
  决定持久化后从 Event/Checkpoint 恢复，批准工具最多执行一次。
- **只读运行控制台**：React 控制台提供 Run 列表、状态筛选、详情时间线、
  Tool Trace、审批预览、Patch/测试 Artifact 查看和 SSE 断线恢复。
- **安全关闭**：先协作取消；宽限期后取消 Task，但保留 Workspace 和未完成 Run，
  依赖租约过期与现有恢复流程继续。
- 浏览器中的创建、审批、取消、恢复和重跑操作仍属于后续 V1.5 切片。

## 技术栈

| 层次 | 技术 |
|---|---|
| 语言与运行时 | Python 3.14 |
| 数据契约与配置 | Pydantic 2、pydantic-settings |
| CLI | Typer |
| HTTP API | FastAPI、Uvicorn、HTTPX |
| 数据持久化 | PostgreSQL 18、SQLModel、SQLAlchemy Async、asyncpg、Alembic |
| 隔离执行 | Docker Engine/CLI、临时 Git Workspace |
| 文件与进程 | Python `pathlib`、`subprocess`、Git CLI |
| 模型接入 | OpenAI-compatible HTTP API、DeepSeek Flash 验收配置 |
| 测试与质量 | pytest、Ruff、ty、Pyright、import-linter |

架构采用模块化单体和轻量六边形边界。`domain` 与 `runtime` 不依赖 FastAPI、
SQLAlchemy、SQLModel、Docker 或 HTTPX；模型、Workspace、Sandbox 和持久化通过
Port 接入，具体实现由 Composition Root 装配。

## 快速开始

前置条件：

- Python 3.14 与 [uv](https://docs.astral.sh/uv/)
- Docker Engine 或 Docker Desktop
- 本机可用端口 `5433`（PostgreSQL）和 `8000`（API）

安装依赖并检查 CLI：

```powershell
Set-Location E:\Projects\repairpilot
uv sync --all-groups
uv run repairpilot version
uv run repairpilot doctor
```

配置仓库根目录、Workspace 和 Artifact 目录：

```powershell
Copy-Item .env.example .env
```

按本机目录修改 `.env` 中的路径。`REPAIRPILOT_ALLOWED_WORKSPACE_ROOT` 必须包含待
修复仓库，`REPAIRPILOT_WORKSPACE_ROOT` 与 `REPAIRPILOT_ARTIFACT_ROOT` 必须分离。
不要把 Token、API Key 或其他秘密写入仓库。

启动 PostgreSQL 和 Sandbox，并执行迁移：

```powershell
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker compose up -d postgres
uv run alembic upgrade head
```

Alembic、CLI 和 API 都从 `.env` 加载 `REPAIRPILOT_DATABASE_URL`。如需临时连接其他
数据库，可在 PowerShell 中设置同名环境变量；进程环境变量优先于 `.env`。

启动 API：

```powershell
uv run uvicorn repairpilot.composition:create_api_app --factory --host 127.0.0.1 --port 8000
```

启动只读控制台：

```powershell
Set-Location web
pnpm install
pnpm types:api
pnpm dev
```

控制台开发地址为 `http://127.0.0.1:5173`，Vite 将 `/api` 代理到本地 `8000`。

健康检查：

```text
GET http://127.0.0.1:8000/api/v1/health/live
GET http://127.0.0.1:8000/api/v1/health/ready
```

也可以直接通过 CLI 发起一次同步 Run。`--local-path` 是相对于
`REPAIRPILOT_ALLOWED_WORKSPACE_ROOT` 的 Git 仓库路径：

```powershell
uv run repairpilot run `
  --task "Fix the failing test" `
  --local-path relative-repository `
  --test-command pytest `
  --test-command -q
```

这会创建临时 Workspace、执行 Agent Loop，并在 Run 进入终态后销毁 Workspace。
完整配置、状态查询、Artifact 下载、取消恢复和真实模型评测见
[开发手册](docs/development.md)。

## 配置入口

运行配置统一使用 `REPAIRPILOT_` 前缀。最小本地开发需要：

```text
REPAIRPILOT_ALLOWED_WORKSPACE_ROOT
REPAIRPILOT_WORKSPACE_ROOT
REPAIRPILOT_ARTIFACT_ROOT
REPAIRPILOT_DATABASE_URL
```

真实 OpenAI-compatible 模型还需要：

```text
REPAIRPILOT_MODEL_BASE_URL
REPAIRPILOT_MODEL_API_KEY
REPAIRPILOT_MODEL_NAME
REPAIRPILOT_MODEL_THINKING
REPAIRPILOT_MODEL_JSON_MODE
```

本地回环地址可在开发模式不配置 API Token。绑定非回环地址时必须配置
`REPAIRPILOT_API_TOKEN`。日志和公开响应不会返回 API Key、完整 Prompt 或宿主路径。

## 验证基线

V1 发布时通过以下门禁：

| 门禁 | 基线 |
|---|---|
| Unit + Contract + Component | `321 passed, 1 skipped` |
| Integration（真实 PostgreSQL + Docker） | `24 passed` |
| Mock Evaluation | `60/60 COMPLETED` |
| DeepSeek Flash 真实模型验收 | `1/1 COMPLETED` |
| Ruff、ty、Pyright、import-linter、Alembic | 全部通过 |

当前 V1.5 只读控制台切片复验：Python Unit/Contract/Component `363 passed, 1 skipped`，
真实 Integration `27 passed`，前端 Vitest `5 passed`，Playwright `2 passed`，
Mock Evaluation `60/60 COMPLETED`。

Windows 当前用户无法创建符号链接，因此相关测试在本机跳过，Linux CI 会执行。
复现命令和评测报告见 [测试与评测](docs/engineering/testing-and-evaluation.md) 与
[V1 发布报告](docs/evaluation/v1-release-report.md)。

## 安全与边界

- 默认只监听 `127.0.0.1`；非回环监听必须启用 Bearer Token。
- Agent 只能操作隔离 Workspace，不允许路径越界、符号链接逃逸或宿主机命令执行。
- 工具调用必须经过注册表、参数 Schema 和权限策略。
- Docker Sandbox 默认禁网、非 root、丢弃 Capability，并设置资源上限。
- V1.5 已有只读浏览器控制台，但创建、审批、取消、恢复、重跑等浏览器操作尚未实现。
- V1 不包含多 Agent、MCP、Hooks、Skills、远程执行器、自动创建 PR 或直接提交用户仓库。

完整权限与沙箱说明见 [工具与沙箱](docs/engineering/tools-and-sandbox.md)。

## 已知限制

- 真实模型评测只完成了一个 DeepSeek Flash 任务，不能外推为通用修复能力。
- Mock B1/B2 使用固定动作，只用于确定性回归，不代表智能水平比较。
- Sandbox 不自动安装 Workspace 的第三方依赖，当前主要覆盖 Python/pytest 小型仓库。
- Workspace 恢复要求相同本地 Workspace Root 且临时快照尚未清理。
- Artifact 内容与数据库元数据不在同一事务中，崩溃时可能留下孤儿文件。
- 取消是安全点协作停止，不会强杀正在执行的模型请求或 Docker 命令。
- API 创建 Run 是同步请求；长任务后台化不属于 V1。

## Agent 开发任务分级

Agent 开始任务时必须检查当前分支和工作区，并判断本次任务属于哪一级：

| 等级 | 用途 | 工作流 |
|---|---|---|
| L0 小改动 | 文档、文案、样式、注释、无契约影响的简单配置和局部无行为修复 | 直接修改，只做相关检查，不写设计/计划/阶段报告 |
| L1 一般功能 | 单模块或局部前后端能力，不改变核心契约 | 一份轻量变更说明、3～6 个步骤、针对性测试和快速门禁 |
| L2 核心变更 | 状态机、Event/Schema、公开 API、数据库、Sandbox、安全或跨模块契约 | 设计或 ADR + 5～8 个任务 + 完整门禁和真实服务验证 |

公开契约、数据一致性、安全和跨模块变化优先升级为 L2。Agent 必须写出所选等级和理由；
实施中发现范围扩大时立即重新评估。完整规则见
[开发任务分级与工作流](docs/engineering/development-workflow.md)。

## 文档

- [开发手册](docs/development.md)：安装、配置、运行、API、评测和完整质量门禁
- [开发任务分级与工作流](docs/engineering/development-workflow.md)：L0/L1/L2 和验证档位
- [文档索引](docs/README.md)：工程约束、ADR、设计与阶段报告
- [工程架构](docs/engineering/architecture.md)：模块边界、依赖方向和核心不变量
- [Agent 协议](docs/engineering/agent-protocol.md)：Run、Action、Event、Context 和恢复
- [工具与沙箱](docs/engineering/tools-and-sandbox.md)：Tool Registry、权限和隔离策略
- [测试与评测](docs/engineering/testing-and-evaluation.md)：测试分层、评测协议和完成标准
- [路线图](docs/engineering/roadmap.md)：V1、V1.5、V2 和 V3 的范围
- [V1.5 开发指导](docs/superpowers/specs/2026-11-28-v1-5-development-guide-design.md)
- [当前进度](docs/engineering/progress.md)：已完成能力、验证基线和已知风险
- [V1 发布报告](docs/evaluation/v1-release-report.md)：发布结论和真实模型结果

## 设计原则

- 模块化单体优先，避免过早微服务化。
- Agent 核心与模型、数据库、Docker 和 FastAPI 解耦。
- 状态转换、工具权限和事件契约优先于功能数量。
- 所有强结论必须能指回代码、测试、Trace 或评测报告。
- 新能力先证明它解决可复现问题，再进入核心路径。
