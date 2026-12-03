# CodeTurn T01 基线复现与证据门禁

> 执行时间：2026-12-03（Baseline 全量门禁）
>
> 基线 commit：`86c37fc03f0cc64198fba8fdc45e38f2cc36b00b`
>
> 分支：`task/codex/2026-12-03-t01-baseline`
>
> 范围：CodeTurn only；不包含工单系统、T02、T10、Super-agent 或多 Agent 实现

## 1. 一键入口

本地命令统一从仓库根目录执行：

```powershell
# 只读预检：工具链、Compose 配置和 Docker daemon
.\scripts\reproduce.ps1 -Mode Check

# 安装依赖、启动 PostgreSQL、构建 Sandbox、执行迁移
.\scripts\reproduce.ps1 -Mode Dependencies

# 上述准备后执行完整 Tool Request Path 冒烟测试
.\scripts\reproduce.ps1 -Mode Smoke

# 执行静态检查、后端测试、前端测试、构建和浏览器 E2E
.\scripts\reproduce.ps1 -Mode Baseline
```

入口不读取或打印 `.env`、API Key 或客户数据。未设置
`CODETURN_DATABASE_URL` 时，脚本只把测试库默认 URL 注入当前进程。

TDD 记录：入口不存在时，`test_reproduce_script_preflight_is_executable` 因
`reproduce.ps1` 缺失而失败；新增最小入口后同一测试通过。

## 2. 请求调用链

```mermaid
flowchart LR
    Client["TestClient / Browser"]
    API["FastAPI Session API"]
    Service["SessionService"]
    Store["PostgreSQL Session / Event Store"]
    Runner["TurnRunner._run_loop"]
    Model["ScriptedModelProvider"]
    Tools["ToolRuntime"]
    Workspace["Isolated Git Workspace"]
    Projection["REST / SSE Projection"]

    Client -->|"POST /sessions"| API
    API --> Service
    Service --> Store
    Client -->|"POST /sessions/{id}/messages"| API
    API --> Service
    Service -->|"QUEUED Turn"| Store
    Store --> Runner
    Runner -->|"MODEL_REQUESTED"| Store
    Runner --> Model
    Model -->|"CALL_TOOL"| Runner
    Runner -->|"TOOL_STARTED"| Store
    Runner --> Tools
    Tools --> Workspace
    Tools -->|"TOOL_FINISHED / OBSERVATION_RECORDED"| Store
    Runner -->|"next Step, <= max_steps"| Model
    Runner -->|"TURN_COMPLETED"| Store
    Store -->|"GET /events/stream"| Projection
    Projection --> Client
```

当前 `TurnRunner` 支持一个 Turn 内的多 Step Model–Tool Loop，受
`max_steps`、预算和取消约束。模型的一个决策只选择一个 Action，不表示一个 Turn
只能调用一次 Tool。

验证测试：

- [API → Session → Turn → Tool Loop → SSE](../../tests/integration/api/test_t01_request_path.py)
- [一键入口行为测试](../../tests/integration/tooling/test_reproduce_entrypoint.py)

完整路径使用两次只读 Tool Call：`list_files` → `read_file` → `RESPOND`。同一 Turn
通过 SSE 收到 3 次 `MODEL_REQUESTED`、2 次 `TOOL_STARTED`、2 次
`TOOL_FINISHED`、2 次 `OBSERVATION_RECORDED`，最终收到 `TURN_COMPLETED`；
sequence 从 1 连续递增，所有事件归入同一 Session/Turn。

## 3. 当前验证结果

| 命令 | 结果 | 说明 |
|---|---|---|
| `.\scripts\reproduce.ps1 -Mode Smoke` | 通过 | Docker、依赖、迁移和目标请求链均成功 |
| `uv run ruff check src tests` | 通过 | `All checks passed!` |
| `uv run ty check src/codeturn` | 通过 | `All checks passed!` |
| `uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn` | 通过 | 0 errors / 0 warnings |
| `uv run lint-imports` | 通过 | 5 contracts kept |
| `uv run pytest tests/unit tests/contract tests/component -q` | 58 passed, 1 skipped | 跳过项为 Windows 符号链接能力不足 |
| `uv run pytest tests/integration -q -m integration` | 21 passed | 含新增 T01 请求链和一键入口测试 |
| `uv run alembic check` | 通过 | No new upgrade operations detected |
| `pnpm --dir web lint` | 通过 | oxlint 无错误 |
| `pnpm --dir web test` | 30 passed | 14 个测试文件 |
| `pnpm --dir web build` | 通过 | TypeScript + Vite build |
| `pnpm --dir web test:e2e` | 19 passed, 3 skipped | 跳过项为重复响应式矩阵 |

环境快照：

- Windows PowerShell
- Python 3.14.3
- uv 0.13.7
- pnpm 11.7.0
- Docker 29.8.2
- PostgreSQL 18 Compose 服务 `healthy`
- Sandbox 镜像 `repairpilot-sandbox:py314-v1`，用户 `10001:10001`

## 4. 已知阻塞与边界

- 当前 Windows 用户不能创建符号链接，因此一个安全用例跳过；这不等于该行为已在本机验证。
- Playwright 的 3 个跳过项是刻意去重的响应式矩阵，不是失败。
- 请求链使用 Scripted/Demo Provider 和隔离临时 Git Workspace；没有调用真实模型，也没有客户数据。
- Docker Desktop 未启动、端口 5433 被占用或依赖命令不在 PATH 时，一键入口会以明确错误退出。
- 本证据只证明当前 commit 的本地可复现性，不构成生产部署、容量、性能或 SLA 声明。
