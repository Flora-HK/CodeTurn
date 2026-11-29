# ADR-0005：持久审批决策与安全检查点恢复

> 状态：Accepted
> 日期：2026-11-29
> 基线：`53e7b40`

## Context

V1.5 已支持异步启动和 Event SSE，但 `WAITING_APPROVAL` 只能暂停。现有
`ApprovalRequest` 只有工具名和参数摘要，操作员无法判断 Patch 或测试调用是否安全；
也没有批准、拒绝及审批后继续的公开接口。

审批不能依赖等待中的内存协程。服务重启或 Task 结束后，必须从 PostgreSQL Run、
Event 和 Checkpoint 恢复原工具调用，并且保证批准后副作用最多执行一次。

## Decision

### 公开接口

```text
POST /api/v1/agent/runs/{run_id}/approval
Idempotency-Key: <key>

{
  "approval_request_id": "<uuid>",
  "decision": "APPROVE" | "DENY",
  "expected_run_version": 5,
  "reason": "operator approved"
}

202 -> RunResponse
```

接口先验证并持久化审批决定、获取执行租约，再把继续执行交给受控 Task，因此返回
`202`。相同幂等键重放最新 Run；审批请求 ID 不匹配、版本过期或请求已变化返回
`409`，不自动覆盖当前状态。

### 参数预览

`ApprovalRequest` 和 `ApprovalRequestedPayload` 增加可选、向后兼容的
`arguments_preview`。预览由 Tool Registry 按工具白名单生成并限长：

- `apply_patch` 只显示修改路径和 Patch 大小，不返回 Patch 正文。
- `run_tests` 显示目标和超时。
- 文件、搜索和 Git 工具只显示安全路径、查询和有界参数。

预览不得包含宿主路径、环境变量、密钥或完整 Prompt。`REQUEST_APPROVAL` 进入等待前
同样必须经过 Tool Registry 的注册、Schema 和权限检查。

### 持久恢复

批准：

```text
WAITING_APPROVAL
-> validate request_id/version/digest and reconstruct action
-> APPROVAL_GRANTED
-> RUNNING
-> RUN_RESUMED
-> execute the original tool once
-> persist Observation and Checkpoint
-> continue Agent Loop
```

拒绝：

```text
WAITING_APPROVAL
-> APPROVAL_DENIED
-> RUNNING
-> append DENIED Observation without executing the tool
-> continue Agent Loop
```

EventReplay 从最近合法 Checkpoint 之后的 `ACTION_PARSED`、`POLICY_DECIDED`、
`APPROVAL_REQUESTED` 和审批决定事件重建待继续调用。Checkpoint Schema 不变。

### 崩溃与重复副作用

- 已批准、尚未出现 `TOOL_STARTED`：恢复后执行一次。
- 已出现 `TOOL_STARTED`、但没有终态 Observation：沿用 V1 安全规则拒绝自动重试。
- 已记录 Observation：从完成 Tool Call 集合跳过，继续 Loop。
- 拒绝决定已落库但没有 Observation：恢复时补一条 DENIED Observation，不执行工具。

审批 Task 与服务关闭、租约冲突和异常收口继续遵守 ADR-0004。

## Consequences

- 操作员可通过 API 和 SSE 完成暂停、批准或拒绝、继续执行。
- Event Schema 产生可选字段变更，需要更新快照和兼容性测试。
- Run 表的 `pending_approval` JSON 可增加预览字段，但不需要数据库迁移。
- 浏览器控制台仍属于后续切片；本期以 API/SSE 完成可验收闭环。

## Implementation Tasks

1. 增加审批决定、API Schema、可选参数预览及契约快照。
2. 扩展 Tool Registry，统一校验 `REQUEST_APPROVAL` 并生成脱敏预览。
3. 扩展 EventReplay，重建待审批 Action 与批准/拒绝继续状态。
4. 实现 Approval Application Service、租约、幂等、关闭和异常收口。
5. 扩展 Agent Loop，批准后执行原工具一次，拒绝后追加 DENIED Observation。
6. 增加审批 API、公开投影、SSE/错误契约和重启恢复测试。
7. 运行真实 PostgreSQL/Docker/模型回归，更新协议、架构、进度与 OpenAPI。

## Verification

Acceptance 至少证明：

- 错误 request ID、旧版本和重复审批不会产生第二次副作用。
- 批准后原工具只执行一次，拒绝后目标工具从不执行。
- WAITING Workspace 保留；新进程可通过持久 Event/Checkpoint 继续。
- `TOOL_STARTED` 无终态 Observation 时拒绝自动重试。
- SSE 与 REST 使用同一公开事件投影，不泄漏完整参数。
- V1 同步 API、CLI、Mock 评测、真实 PostgreSQL 和 Docker Integration 不回归。
