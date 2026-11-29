# ADR-0004：进程内异步 Run 生命周期与持久 Event SSE

> 状态：Accepted
> 日期：2026-11-28
> 基线：`v1.09-v1-release`

## Context

V1 的 `POST /api/v1/agent/runs` 只有在 Run 到达终态或 `WAITING_APPROVAL` 后才返回，
浏览器无法及时获得 Run ID，也无法在请求结束后观察仍在执行的事件。

V1.5 需要先建立可观察运行闭环，再建设浏览器控制台和人工审批。该闭环不能引入 V3 的
持久任务队列、并发调度或远程执行器，同时必须保留现有同步 API、CLI、租约、Event、
Checkpoint、取消和恢复语义。

## Decision

### 公开接口

保留 V1 同步接口，新增：

```text
POST /api/v1/agent/runs/start
Idempotency-Key: <key>
202 -> RunResponse

GET /api/v1/agent/runs/{run_id}/events/stream?after_sequence=N
Content-Type: text/event-stream
```

异步启动复用 `CreateRunRequest`、`RunResponse` 和现有 Event 公开投影。SSE 的
`id` 使用 Event `sequence`，`data` 使用 `EventResponse` JSON；不创建第二套事件契约。

### 执行生命周期

`RunService` 拆出共享的 prepare/execute 边界：

```text
claim START_RUN
-> create Workspace
-> persist CREATED Run
-> acquire lease
-> persist start result
-> schedule managed task
-> 202
```

受控 Task 调用现有 Agent Loop。Task 结束后保存 Run、清理终态 Workspace、释放租约并
注销执行记录。只允许单个执行所有者；进程内状态不是事实源。

`START_RUN` 的幂等结果是初始 Run ID。重复请求按 `run_id` 读取当前 Run，再返回最新
公开投影；准备阶段尚未产生 Run 时，重复请求仍返回现有 `IN_PROGRESS` 冲突。

### 状态机和失败收口

为执行协调器增加显式基础设施失败转换：

```text
CREATED -> FAILED
RUNNING -> FAILED
WAITING_APPROVAL -> FAILED
```

正常 Agent Loop 继续使用既有状态转换。Task 的未处理异常必须尽力追加稳定
`RUN_FAILED(INTERNAL_ERROR)`，不能留下永久非终态 Run。

### SSE

SSE 从 PostgreSQL 按 `after_sequence` 读取 Event，只发送公开投影：

- Event 序号严格递增，不重复、不跳序。
- 无新事件时周期发送 heartbeat 注释。
- Run 已终态且最后一次 Event 排空后关闭连接。
- 数据库读取在响应建立后失败时关闭连接，客户端使用 REST 降级。
- Future browser 使用带 `Authorization` header 的 `fetch()` 流，不使用会把 Token
  放入 URL 的原生 `EventSource`。

### 关闭与恢复

应用关闭时先向活动 Run 发出协作取消信号，并等待有限宽限期。

- 到达安全点时按现有取消语义进入 `CANCELLED`，随后清理终态 Workspace。
- 宽限期后仍未结束则取消协程，但不销毁 Workspace，释放可释放资源，让执行租约自然
  过期；Run 保留未完成状态，由现有恢复流程继续。

该行为是 V1.5 的进程内执行边界，不代表 V3 的持久后台任务。

## Consequences

- 浏览器可在 Run 执行期间获得 ID，并通过 REST + SSE 观察。
- 同步 API、CLI 和评测继续共享 Application/Runtime 逻辑。
- 新增公开 API、执行 Task 生命周期和失败转换，需要完整 L2 门禁。
- 不使用数据库迁移，不新增依赖；幂等结果继续保存在现有
  `agent_idempotency_keys.result_json`。
- 进程重启后的自动接管不在本切片内，未完成 Run 仍依赖租约过期和显式恢复。

## Implementation Tasks

1. 增加并测试执行协调器需要的失败状态转换。
2. 实现受控 Task manager、异常收口和关闭策略。
3. 抽取 RunService prepare/execute，新增异步 start 与 `START_RUN` 幂等。
4. 增加 `POST /agent/runs/start` 的 202 契约和认证校验。
5. 增加持久 Event SSE、heartbeat、续传和终态关闭。
6. 增加 Unit、Contract、Component，以及真实 PostgreSQL/Docker Integration。
7. 更新 OpenAPI、协议、架构、进度和开发手册；不创建阶段报告或标签。

## Verification

实现完成后至少运行：

```powershell
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run alembic check
uv run pytest tests/unit tests/contract tests/component -q
docker build -t repairpilot-sandbox:py314-v1 docker/sandbox
docker compose up -d postgres
uv run alembic upgrade head
uv run pytest tests/integration -q -m integration
uv run repairpilot eval --suite v1 --provider-profile mock
```

Acceptance 必须证明：起跑接口先持久化再返回；同一 Run 只有一个执行所有者；重复启动
返回同一 Run；Task 异常进入终态；SSE 与 REST 使用相同公开投影；断线续传无重复和
跳序；同步 API 和 V1 评测不回归。
