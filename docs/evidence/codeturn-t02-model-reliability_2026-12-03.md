# CodeTurn T02 LLM 调用可靠性层

> 基线 commit：`40ffab7`
>
> 分支：`task/codex/2026-12-03-t02-model-reliability`
>
> 范围：CodeTurn Provider 调用可靠性；不包含 T03 Metrics/Tracing、真实模型评测或 T10

## 1. 设计与边界

可靠性逻辑位于 Provider Adapter 的装饰器中，不修改公开 API 或 Event 类型：

```mermaid
stateDiagram-v2
    [*] --> Primary
    Primary --> Returned: success
    Primary --> Retryable: 429 / 5xx / timeout / connection / invalid response
    Primary --> Failed: authentication / client error / unknown exception
    Retryable --> Backoff: attempts remain
    Backoff --> Primary
    Retryable --> Fallback: attempts exhausted or fallback eligible
    Fallback --> Returned: deterministic RESPOND
    Fallback --> Failed: fallback failure
    Returned --> [*]
    Failed --> [*]
```

- 一个逻辑 Model Step 只产生一个 `MODEL_REQUESTED` Event；传输级重试发生在 Provider 内。
- 重试与 Fallback 只重复模型请求，不重放已经执行的 Tool。
- 最终返回内容仍须通过 `codeturn-v1` Decision Schema；非法 JSON 和非法 Decision 都进入
  有界重试。
- 认证、普通 4xx 和未知异常立即失败，不做无意义重试。
- Fallback 是确定性的 `RESPOND`，明确告知主模型不可用，不会伪装成任务已完成。

## 2. 错误分类

| 类别 | 示例 | 重试 | Fallback |
|---|---|---|---|
| `rate_limit` | HTTP 429 | 是 | 是 |
| `server_error` | HTTP 5xx | 是 | 是 |
| `timeout` | ReadTimeout、ConnectTimeout、408、504 | 是 | 是 |
| `connection` | ConnectError、连接中断 | 是 | 是 |
| `invalid_response` | 非法 JSON、无效 Decision Schema | 是 | 是 |
| `authentication` | HTTP 401/403 | 否 | 否 |
| `client_error` | 其他 HTTP 4xx | 否 | 否 |
| `unknown` | 未分类异常 | 否 | 否 |
| `fallback_failed` | Fallback 自身失败 | 否 | 终止 |

## 3. 配置

```dotenv
CODETURN_MODEL_MAX_RETRIES=2
CODETURN_MODEL_RETRY_BASE_DELAY_SECONDS=0.25
CODETURN_MODEL_RETRY_MAX_DELAY_SECONDS=4
CODETURN_MODEL_RETRY_JITTER_RATIO=0.2
CODETURN_MODEL_FALLBACK_PROVIDER=mock
```

`MAX_RETRIES=2` 表示首次调用后最多再重试 2 次，总计最多 3 次主 Provider 尝试。
`FALLBACK_PROVIDER=none` 可关闭 Fallback，让重试耗尽后的稳定 `MODEL_ERROR` 直接终止 Turn。

## 4. 指标

`ModelReliabilityMetrics.snapshot()` 记录：

- 逻辑请求数、Provider 尝试数、成功/失败数。
- 重试数、Fallback 尝试/成功/失败数。
- 按稳定类别统计的失败数。
- 输入/输出 Token 和模型报告的成本。
- 最近 2048 次尝试的 P50/P95 延迟。

确定性测试统计：

| 场景 | 尝试 | 重试 | Fallback | 输入 Token | 输出 Token | 成本 | P50 | P95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 429 → 5xx → 成功 | 3 | 2 | 0 | 3 | 2 | 0.1 | 15 ms | 24 ms |
| 超时 ×3 → Fallback | 4 | 2 | 1 | 3 | 2 | 0.1 | 25 ms | 38.5 ms |
| 四组注入延迟样本 | 4 | 0 | 0 | 12 | 8 | 0.4 | 25 ms | 38.5 ms |

延迟样本使用注入时钟，仅验证统计口径；不代表真实网络或模型延迟。指标当前保存在进程内，
重启丢失，也没有 Prometheus/OpenTelemetry 导出，这些属于 T03。

## 5. 失败注入测试

覆盖：

1. HTTP 429 限流。
2. HTTP 503 服务端错误。
3. ReadTimeout 与 ConnectError。
4. HTTP 401 不可重试认证错误。
5. HTTP 400 不可重试客户端错误。
6. 非法 JSON。
7. 合法 JSON 但不符合 Decision Schema。
8. 重试耗尽后 Fallback 成功。
9. Fallback 关闭时返回稳定错误。

测试文件：

- [Resilient Provider](../../tests/unit/adapters/model/test_resilient_provider.py)
- [OpenAI-compatible Adapter](../../tests/unit/adapters/model/test_openai_compatible.py)
- [Composition](../../tests/unit/test_composition_model_reliability.py)
- [Turn 纵向回归](../../tests/component/application/test_reliable_model_step.py)
- [API 纵向回归](../../tests/integration/api/test_model_reliability.py)

## 6. 验证命令

```powershell
uv run pytest tests/unit/adapters/model tests/unit/test_composition_model_reliability.py -q
uv run pytest tests/component/application/test_reliable_model_step.py -q
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
uv run ruff check src tests
uv run ty check src/codeturn
uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
uv run lint-imports
```

## 7. 实际结果

最终 `.\scripts\reproduce.ps1 -Mode Baseline` 退出码为 0：

- Unit + Contract + Component：`77 passed, 1 skipped`。
- Integration：`22 passed`。
- Web Vitest：`30 passed`。
- Playwright：`19 passed, 3 skipped`。
- Ruff、ty、Pyright、import-linter、Alembic check、Web lint/test/build：通过。

第一次完整门禁曾出现一次审批重启测试超时；该测试随后独立复跑 5/5 通过，第二次完整门禁
也通过。该现象暂无稳定复现，记录为 TestClient 重启时序风险，不作为 T02 已修复的问题。

## 8. 已知边界

- 未调用真实模型，也没有测出真实重试成功率或网络延迟。
- 指标是进程内快照，不是持久指标，不构成生产 SLA。
- Fallback 只会安全结束当前模型请求；不会自动继续未执行的 Tool 或修复任务。
- 重试等待发生在 Turn 执行上下文中，不替代 T03 的统一 Metrics/Tracing。
