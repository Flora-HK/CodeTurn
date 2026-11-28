# V1-08 CLI 与基础 API 阶段报告

> 完成日期：2026-11-28
> 当前分支：`task/root/2026-11-25-repairpilot-bootstrap`
> 阶段设计：`docs/superpowers/specs/2026-11-28-v1-08-cli-and-api-design.md`
> 实施计划：`docs/superpowers/plans/2026-11-28-v1-08-cli-and-api.md`
> 完成标记：`v1.08-cli-and-api`

## 1. 阶段结果

V1-08 建立了 CLI、HTTP API 与同一 Application Service 的公开执行入口：

```text
CLI / FastAPI
-> RunService
-> Workspace + AgentLoop + Runtime
-> PostgreSQL Run/Event/Checkpoint/Artifact/Idempotency
-> persistent Artifact Root
```

本阶段交付：

- 共享 `RunService`：同步创建、查询、Event/Artifact 读取、取消和恢复。
- `ActiveRunControl` 与 `CancellationSignal` 协作取消。
- PostgreSQL `agent_idempotency_keys`、请求 SHA-256、重放与冲突处理。
- `WorkspaceRuntime` 初始执行与恢复执行的租约、心跳和终态清理。
- 公开 Run/Event/Artifact DTO 与 payload 白名单。
- Bearer Token、常量时间比较、readiness 和稳定错误信封。
- Run、Event、取消、恢复和 Artifact 下载路由。
- CLI `run/status/events/artifacts/artifact/cancel/resume`。
- Composition Root 与 Uvicorn/CLI 统一装配。
- 独立 Artifact Root，Workspace 销毁后仍可下载。
- 真实 PostgreSQL + Git Workspace + Docker Sandbox + API 集成闭环。

## 2. 主要提交

| Commit | 内容 |
|---|---|
| `70924bb` | V1-08 设计与 ADR-0003 |
| `15a20c5` | 10 个任务的实施计划 |
| `325bf71` | 独立持久 Artifact Root |
| `5e3fa7f` | PostgreSQL 幂等记录 |
| `b88c332` | Runtime 安全检查点取消 |
| `25b7e47` | Run 创建与查询 Application Service |
| `b0a0dcb` | Run 取消与恢复用例 |
| `ee5b450` | API 认证、错误、投影与 readiness |
| `c55e6f6` | Run/Event/Artifact 路由和 OpenAPI 快照 |
| `a4b5408` | Composition Root 与 CLI |
| `ce6f0a6` | PostgreSQL/Docker API 集成 |

## 3. 实现结构

```text
src/repairpilot/
├── application/
│   ├── runs.py             # RunService、幂等、取消、恢复、查询
│   ├── execution.py        # Execution Factory、活动控制、恢复契约
│   └── idempotency.py      # 规范请求哈希
├── api/
│   ├── routes/runs.py      # Run/Event/取消/恢复
│   ├── routes/artifacts.py # Artifact 列表与下载
│   ├── auth.py             # Bearer Token
│   ├── errors.py           # 稳定错误信封
│   ├── projections.py      # 公开投影
│   └── schemas.py          # HTTP DTO
├── adapters/database/
│   └── idempotency_store.py
└── composition.py          # 生产 Adapter/Runtime 装配
```

API 不直接导入 Adapter。HTTP/CLI 只调用 Application Service；Domain/Runtime 仍不依赖
FastAPI、SQLAlchemy、SQLModel、Docker 或 httpx。

## 4. 运行说明

运行配置至少需要：

```text
REPAIRPILOT_ALLOWED_WORKSPACE_ROOT
REPAIRPILOT_WORKSPACE_ROOT
REPAIRPILOT_ARTIFACT_ROOT
REPAIRPILOT_DATABASE_URL
```

启动 API：

```powershell
uv run uvicorn repairpilot.composition:create_api_app --factory --host 127.0.0.1 --port 8000
```

CLI：

```powershell
uv run repairpilot run --task "fix the failing test" --local-path fixture-repo --test-command pytest
uv run repairpilot status RUN_ID
uv run repairpilot events RUN_ID
uv run repairpilot artifacts RUN_ID
uv run repairpilot artifact RUN_ID ARTIFACT_ID --output patch.diff
uv run repairpilot cancel RUN_ID --expected-version VERSION
uv run repairpilot resume RUN_ID --expected-version VERSION
```

## 5. 实际行为

### 5.1 同步 Run

创建请求同步执行。Workspace 在 Run 进入终态后销毁；`WAITING_APPROVAL` 等非终态保留
Workspace。Run 创建、取消和恢复需要 `Idempotency-Key`，取消和恢复还要求
`expected_run_version`。

### 5.2 取消

活动 Run 只接受协作取消信号。Loop 在模型/工具调用前和安全点检查信号，当前调用完成后
才停止。取消先保存 Checkpoint，再追加唯一的 `RUN_CANCELLED`。无本地活动执行的
RUNNING Run 必须先取得执行租约才能取消。

### 5.3 Artifact

内容路径为 `<artifact_root>/<run_id>/<artifact_id>.bin`，数据库元数据继续保存
SHA-256、大小和相对 `storage_ref`。下载前验证 Run 归属、长度和内容哈希；公开响应
不包含存储引用、宿主路径或 Workspace ID。

### 5.4 API 安全

- `/health/live`、`/health/ready` 免认证。
- 配置 Token 时，其他端点要求精确 Bearer Token。
- development/test 回环地址可在未配置 Token 时运行。
- Event payload 按白名单投影，Patch 正文、完整 Prompt 和工具完整输出不进入事件响应。
- 错误信封只返回稳定码、受控消息和 Request ID。

## 6. 实际验证

| 命令 | 实际结果 |
|---|---|
| `docker build -t repairpilot-sandbox:py314-v1 docker/sandbox` | 成功 |
| `docker compose up -d postgres` | 成功 |
| `uv run alembic upgrade head` | 成功 |
| `uv run alembic check` | No new upgrade operations detected |
| `uv run ruff format --check .` | 通过 |
| `uv run ruff check .` | 通过 |
| `uv run ty check --python .venv --project . src` | 通过 |
| `uv run pyright` | `0 errors, 0 warnings, 0 informations` |
| `uv run lint-imports` | 5 个契约全部 KEPT |
| `uv run pytest tests/unit tests/contract tests/component -q` | `295 passed, 1 skipped` |
| `uv run pytest tests/integration -q -m integration` | `22 passed` |
| `git diff --check` | 通过 |

符号链接测试仍因当前 Windows 用户权限跳过；Linux CI 会实际执行。

API 集成使用真实 TestClient、PostgreSQL、Git Workspace 和 Docker Sandbox，完成：

1. 读取失败实现。
2. 应用 Patch。
3. Docker 内运行 pytest。
4. Finish 并通过完成验证。
5. 销毁 Workspace。
6. 从持久 Artifact Root 下载日志。
7. 确认来源仓库未变化。

## 7. 与计划偏差

- `DockerSandboxProvider` 改为直接调用异步 `ArtifactStore.put()`，确保 Sandbox 输出
  真正写入 PostgreSQL 元数据，而不只写本地文件。
- 为本地单元/组件测试增加 `LocalArtifactStore`；生产 Composition 始终使用
  `PostgresArtifactStore`。
- API 的 `provider_profile` 增加可信注册校验，默认仅允许 `mock`。
- 增加 `SERVICE_NOT_READY`、`ARTIFACT_NOT_FOUND` 等公开错误码。

## 8. 已知限制

- 标准进程只注册空 Scripted Mock Provider；真实可用模型和 Fixture 数据集属于 V1-09。
- CLI/API 是同步请求，没有后台任务、SSE、断线流或浏览器控制面。
- 取消不会强杀正在执行的模型或 Docker 命令，只保证下一安全点停止。
- 幂等强语义面向单 worker；跨进程未完成记录返回冲突，不重复执行。
- Artifact Root 暂不提供保留期、删除、配额和远程对象存储。
- Workspace 恢复仍要求同一本地 Workspace Root 和未清理快照。
- Artifact 文件与数据库元数据不是同一事务，仍可能产生孤儿文件。
- 审批后继续尚未实现；`WAITING_APPROVAL` 只保留协议语义。

## 9. 源码阅读顺序

1. `src/repairpilot/composition.py`
2. `src/repairpilot/application/runs.py`
3. `src/repairpilot/application/execution.py`
4. `src/repairpilot/runtime/cancellation.py`
5. `src/repairpilot/api/routes/runs.py`
6. `src/repairpilot/api/routes/artifacts.py`
7. `src/repairpilot/api/projections.py`
8. `src/repairpilot/adapters/database/idempotency_store.py`
9. `src/repairpilot/adapters/artifacts/local.py`
10. `tests/integration/api/test_run_api.py`

## 10. 手动失败实验

移除 `validate_idempotency_key` 的 ASCII 检查并运行：

```powershell
uv run pytest tests/unit/application/test_idempotency.py -q
```

预期非法幂等键测试失败；恢复检查后应通过。

把 `RunService` 终态 Workspace cleanup 移到非终态路径并运行：

```powershell
uv run pytest tests/component/application/test_run_service.py::test_nonterminal_run_retains_workspace -q
```

预期 WAITING_APPROVAL 工作区保留测试失败；恢复分支后应通过。
