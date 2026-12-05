# CodeTurn T03 Metrics + Tracing

> 起点 commit：`8c19feb`
>
> 结果 commit：`da84e66`
>
> 分支：`task/codex/2026-12-05-t03-observability`
>
> 范围：CodeTurn 本地 Metrics + Trace；不包含 Prometheus/OTel 服务、生产告警或 T04

## 1. 设计

本切片使用本地等价实现，不引入新的基础设施依赖：

```mermaid
flowchart LR
    Request["HTTP Request"]
    Middleware["TraceContextMiddleware"]
    Context["ContextVar trace_id"]
    API["FastAPI Route"]
    Runtime["Session / Turn / Model / Tool"]
    Event["SessionEvent"]
    PG[("PostgreSQL correlation_id")]
    Metrics["Event Metrics Projection"]
    Snapshot["/observability/metrics"]
    Trace["/observability/traces/{trace_id}"]
    UI["React Observability Page"]

    Request --> Middleware
    Middleware -->|"X-Trace-ID or UUID"| Context
    Context --> API --> Runtime --> Event
    Event --> PG
    PG --> Metrics --> Snapshot
    PG --> Trace
    Snapshot --> UI
    Trace --> UI
```

- `X-Trace-ID` 接受 UUID；缺失时由中间件生成，并回写到响应头。
- Event 继续使用既有 `correlation_id` 持久化 trace，公开投影同时暴露 `trace_id`，避免数据库迁移。
- HTTP 指标保存在进程内；业务指标从持久 Event 动态计算，因此重启后业务指标仍可重建。
- trace 只记录标识和 Event 元数据，不复制 Prompt、模型响应正文、密钥或宿主路径。

## 2. 指标口径

| 分组 | 指标 |
|---|---|
| HTTP | 请求总数、状态码计数、P50/P95 请求延迟 |
| Turn | 总 Turn、排队、运行、成功、失败、取消 |
| Model | 请求、响应、错误、输入/输出 Token、成本、P50/P95 延迟 |
| Tool | 开始、成功、失败、非法参数、超时、P50/P95 延迟 |
| Approval | 请求、批准、拒绝、待处理、P50/P95 等待时间 |
| Context | 压缩开始/完成/失败、预算耗尽 |

限制：

- HTTP 指标为当前进程窗口，最多保留 4096 个延迟样本。
- Event 指标读取当前数据库中的 Session Event；本地 MVP 不承诺大数据量查询性能。
- 所有数据均为本地演示验证，不代表生产 SLA。

## 3. 故障定位样例

集成测试模拟模型 Provider 故障：

1. 创建 Session 和发送消息时都携带固定 Trace ID `33333333-3333-4333-8333-333333333333`。
2. Provider 抛出模拟异常，Turn 进入 `FAILED`。
3. `/observability/metrics` 显示 `turns.failed >= 1` 与 `models.errors >= 1`。
4. `/observability/traces/{trace_id}` 返回同一 Trace ID 下的 `SESSION_CREATED`、`TURN_QUEUED`、`MODEL_REQUESTED` 和 `TURN_FAILED` 等 Event。

![运行观测页](../assets/codeturn/observability-light.png)

截图由 Playwright 使用固定测试数据生成；它验证页面、trace 查询和可访问性，不是性能结果。

## 4. 验证入口

```powershell
uv run pytest tests/unit/domain/test_trace_context.py -q
uv run pytest tests/unit/api/test_http_observability.py -q
uv run pytest tests/unit/observability/test_event_metrics.py -q
uv run pytest tests/integration/api/test_observability.py -q -m integration
pnpm --dir web test -- --run tests/observability-page.test.tsx
pnpm --dir web test:e2e -- tests/e2e/observability.spec.ts
```

## 5. 实际结果

- Unit + Contract + Component：`83 passed, 1 skipped`。
- Integration：`23 passed`。
- Web Vitest：`31 passed`。
- Playwright Desktop + Mobile：`21 passed, 3 skipped`。
- Ruff、ty、Pyright、import-linter、Alembic check、Web lint/test/build：通过。

E2E 默认使用 `127.0.0.1:8001`，因为本机 8000 端口可能被其他项目占用。可用
`CODETURN_E2E_API_PORT` 覆盖；Vite 通过 `VITE_API_TARGET` 转发到同一端口。

## 6. 已知边界

- 未接入 Prometheus、OpenTelemetry Collector 或分布式 Trace 后端。
- 没有生产告警规则、长期指标存储、采样策略或告警抑制。
- 没有外部 Queue；现有 Turn FIFO 和后台任务通过 Event 与 Trace ID 关联。
- 恢复任务若没有原始请求上下文，生成的新 Event 不会自动继承旧请求 Trace；这是后续持久 Trace Context 的改进点。
