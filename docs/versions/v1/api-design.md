# RepairPilot V1 API 设计

> 状态：V1 已实现并发布
> 日期：2026-11-25
> 基础路径：`/api/v1`
> 详细 JSON Schema：以代码生成的 OpenAPI 和契约测试为最终事实源

## 1. 设计原则

- API 是 Application Service 的薄协议层。
- API 不直接调用 Provider、Docker 或数据库 Adapter。
- 创建、取消和恢复 Run 必须使用 `Idempotency-Key`。
- V1 使用 REST 和增量 Event 查询，不实现 SSE。
- V1 API 默认只绑定 `127.0.0.1`。
- 绑定非回环地址时必须配置 Bearer Token。
- 响应不暴露宿主机路径、容器 ID、Prompt 和密钥。

## 2. 认证

V1 采用单一操作员令牌：

```text
Authorization: Bearer <REPAIRPILOT_API_TOKEN>
```

- `/api/v1/health/live` 和 `/api/v1/health/ready` 不要求认证。
- 其他端点要求认证。
- 开发模式允许回环地址不配置 Token。
- 非回环地址缺少 Token 时服务启动失败。

V1 不提供用户、组织、角色和多租户模型。

## 3. 通用请求约束

### 3.1 Idempotency-Key

- 长度 16～128。
- 只允许可打印 ASCII。
- 作用域为当前操作员、接口和目标资源。
- 同键同载荷返回首次结果。
- 同键不同载荷返回 `409 IDEMPOTENCY_KEY_CONFLICT`。

### 3.2 乐观版本

取消和恢复请求携带 `expected_run_version`。版本不一致返回 `409 RUN_VERSION_CONFLICT`。

### 3.3 错误响应

```json
{
  "error": {
    "code": "STABLE_ERROR_CODE",
    "message": "Human readable message.",
    "request_id": "uuid",
    "details": {}
  }
}
```

稳定错误码至少包括：

- `AUTH_REQUIRED`
- `INVALID_TOKEN`
- `VALIDATION_ERROR`
- `IDEMPOTENCY_KEY_MISSING`
- `IDEMPOTENCY_KEY_CONFLICT`
- `WORKSPACE_NOT_ALLOWED`
- `RUN_NOT_FOUND`
- `RUN_VERSION_CONFLICT`
- `RUN_NOT_CANCELLABLE`
- `RUN_NOT_RESUMABLE`
- `RUN_BUDGET_EXHAUSTED`
- `MODEL_ERROR`
- `MODEL_TIMEOUT`
- `MODEL_INVALID_OUTPUT`
- `TOOL_NOT_FOUND`
- `TOOL_DENIED`
- `TOOL_TIMEOUT`
- `SANDBOX_UNAVAILABLE`
- `ARTIFACT_NOT_FOUND`
- `SERVICE_NOT_READY`
- `INTERNAL_ERROR`

## 4. 创建 Run

```text
POST /agent/runs
```

请求：

```json
{
  "task": "修复失败的空值判断并让测试通过",
  "repository": {
    "kind": "FIXTURE",
    "fixture_id": "python-null-guard-v1"
  },
  "base_commit": "HEAD",
  "test_command": ["pytest", "tests/test_example.py", "-q"],
  "budget": {
    "max_steps": 8,
    "max_tool_calls": 12,
    "max_input_tokens": 40000,
    "max_output_tokens": 8000,
    "max_cost_usd": 0.25,
    "max_wall_time_seconds": 900
  },
  "provider_profile": "mock"
}
```

`provider_profile` 可省略，默认使用服务端可信注册的 `mock`；未注册 Profile 返回
`422 VALIDATION_ERROR`。

其他仓库类型：

```json
{
  "repository": {
    "kind": "LOCAL_PATH",
    "path": "fixtures/python-null-guard-v1"
  }
}
```

`LOCAL_PATH` 必须位于 `REPAIRPILOT_ALLOWED_WORKSPACE_ROOT` 内。API 响应不返回绝对路径。

成功：

```text
201 Created
```

V1 在该请求内同步执行 Agent Loop，因此响应发生在 Run 结束、失败或达到服务超时之后。返回 `run_id`、最终状态、预算消耗、创建时间和当前版本。

V1 不建立后台任务系统；长任务后台化和 `202 Accepted` 语义在 V3 实现。

## 5. 查询 Run

```text
GET /agent/runs/{run_id}
```

返回：

- Run ID 和状态。
- Task 摘要。
- 当前 Step 和工具调用计数。
- 预算消耗。
- Workspace 状态，不返回内部路径。
- 最后 Event sequence。
- 失败码或完成摘要。
- 版本和时间戳。

## 6. 查询 Event

```text
GET /agent/runs/{run_id}/events?after_sequence=0&limit=100
```

规则：

- `after_sequence` 默认 0。
- `limit` 默认 100，最大 500。
- 按 `sequence ASC` 返回。
- payload 按事件类型白名单重建。
- 大输出只返回 Artifact 元数据和下载地址。

## 7. Artifact

```text
GET /agent/runs/{run_id}/artifacts
GET /agent/runs/{run_id}/artifacts/{artifact_id}
```

列表只返回元数据。下载返回原始内容并设置受控 `Content-Type`。

Artifact 内容位于独立持久 Root，Workspace 在 Run 终态清理后仍可下载。

支持的 V1 类型：

- `TOOL_OUTPUT`
- `TEST_LOG`
- `PATCH`
- `DIFF`
- `SUMMARY`

## 8. 取消 Run

```text
POST /agent/runs/{run_id}/cancel
```

请求：

```json
{
  "expected_run_version": 3,
  "reason": "user_requested"
}
```

规则：

- 只有 `CREATED`、`RUNNING` 或 `WAITING_APPROVAL` 可取消。
- 取消是幂等操作。
- 已终态再次取消返回当前状态，不产生第二个终态事件。

## 9. 恢复 Run

```text
POST /agent/runs/{run_id}/resume
```

请求：

```json
{
  "expected_run_version": 4
}
```

规则：

- 只有可恢复的未完成 Run 可以恢复。
- 必须有合法 Checkpoint。
- 使用租约或 owner token 防止并发执行。
- 已完成 Tool Call 不重复执行。
- 终态 Run 不能恢复；创建新 Run 时必须引用原 Run ID。

## 10. 健康检查

```text
GET /api/v1/health/live
GET /api/v1/health/ready
```

- `live` 只检查进程，返回 200。
- `ready` 检查数据库和必要配置，未就绪返回 503。
- 不返回连接串、路径和敏感配置。

## 11. 状态码

| 状态码 | 场景 |
|---|---|
| 200 | 查询、取消成功 |
| 201 | Run 创建成功 |
| 400 | 请求语义非法 |
| 401 | 缺少或错误令牌 |
| 403 | 操作员无权访问 |
| 404 | Run 或 Artifact 不存在 |
| 409 | 幂等、版本或状态冲突 |
| 422 | 字段校验失败 |
| 503 | 数据库或沙箱不可用 |

## 12. 可观测性

每个请求返回 `X-Request-ID`。

服务日志记录：

- request_id
- method/path/status
- duration_ms
- run_id
- error_code

不记录：

- Authorization
- API Key
- 完整 Prompt
- 完整 Workspace 路径
- 完整测试日志
