# RepairPilot V1-08 CLI 与基础 API 设计

> 状态：Approved
> 日期：2026-11-28
> 阶段：V1-08 CLI 与基础 API
> 实施基线：`v1.07-event-checkpoint-resume`

## 1. 目标

V1-08 在不改变既有 Event、Run、Checkpoint、Artifact、Tool Policy 和 Workspace
安全语义的前提下，提供共享同一个 Application Service 的本地 CLI 与 FastAPI：

```text
CLI / HTTP
-> public request projection
-> Run Service
-> existing Runtime + Ports
-> PostgreSQL / Workspace / Artifact / Sandbox
```

阶段完成后应能证明：

- CLI 与 API 可以创建同步 Run、查询 Run/Event/Artifact、取消和恢复 Run。
- API 支持单操作员 Bearer Token、`Idempotency-Key`、乐观版本、稳定错误信封、
  Request ID 和 readiness。
- 所有公开响应经过白名单投影，不暴露宿主路径、容器 ID、密钥、完整 Prompt 或无限日志。
- 已开始的 Run 能协作式取消；未中断 Run 的取消不会越过当前 Provider 或 Tool 调用，
  而是在下一个安全检查点终止。
- Artifact 内容独立于 Workspace 生命周期，Run 终态清理 Workspace 后仍可查询和下载。
- API、CLI、Application 和 Adapter 通过依赖注入组合，Domain/Runtime 依赖边界不变。

## 2. 非目标

- 真实 OpenAI-compatible Provider、Fixture 数据集、20 个评测任务和 V1 发布。
- 审批后继续、SSE、浏览器控制台、后台任务和多客户端控制面。
- 多租户、用户/角色模型、远程 Workspace、Kubernetes、多机执行和并发 Run 配额。
- MCP、Hooks、Skills、Subagent、自动提交或自动创建 PR。
- Artifact 保留期、自动删除、远程对象存储和完整数据归档。
- 任意 Shell、网络访问、宿主文件系统浏览器或 Workspace 内进程常驻。

## 3. 方案选择

采用“Application Service 共享 + 外层薄协议 + 显式 Composition Root”：

- API 和 CLI 只负责输入校验、调用用例、公开投影和协议错误映射。
- Application 负责 Run 创建、取消、恢复、查询、租约和 Workspace 终态清理编排。
- Composition Root 负责 Settings、Database、Workspace、Artifact、Sandbox、Provider、
  Tool Registry、AgentLoop 和 Run Service 的装配。
- Domain 与 Runtime 不导入 FastAPI、SQLAlchemy、SQLModel、Docker 或 httpx。

未采用“API 直接调用 Adapter”：会绕过 Application 状态转换、租约和清理边界。

未采用“后台任务 + 202 Accepted”：违反 V1 同步 API 约束，也超出当前阶段授权。

## 4. 组件与职责

```text
src/repairpilot/application/
├── runs.py              # Run 创建、查询、取消、恢复用例
├── execution.py         # 活动 Run 控制、协作取消、租约与终态保存
├── projections.py       # 与传输层无关的安全查询投影
└── recovery.py          # 保留并复用现有恢复编排

src/repairpilot/ports/
└── idempotency_store.py # 幂等请求占位与结果读取

src/repairpilot/adapters/database/
└── idempotency_store.py # PostgreSQL 幂等记录

src/repairpilot/api/
├── app.py               # 只接收已装配依赖并挂载路由
├── auth.py              # Bearer Token 校验
├── errors.py            # 稳定错误信封与异常映射
├── routes/runs.py       # Run/Event 路由
├── routes/artifacts.py  # Artifact 路由
└── schemas.py           # HTTP 请求与公开响应 DTO

src/repairpilot/composition.py
└── 可信构造全部 Adapter、Runtime 和 Application Service

src/repairpilot/cli/main.py
└── 通过同一个 Run Service 提供 run/status/events/artifact/cancel/resume
```

`RunService` 是 API 与 CLI 的共同入口，不把 FastAPI Request、Typer Context、Session、
线程或 Adapter 对象传入 Application。

## 5. Application 契约

```python
class RunService:
    async def create(
        self,
        command: CreateRunCommand,
        *,
        idempotency_key: str,
    ) -> AgentRun: ...

    async def get(self, run_id: UUID) -> AgentRun: ...

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int,
        limit: int,
    ) -> tuple[AgentEvent, ...]: ...

    async def cancel(
        self,
        run_id: UUID,
        *,
        expected_version: int,
        reason: str,
        idempotency_key: str,
    ) -> AgentRun: ...

    async def resume(
        self,
        run_id: UUID,
        *,
        expected_version: int,
        idempotency_key: str,
    ) -> AgentRun: ...

    async def list_artifacts(self, run_id: UUID) -> tuple[ArtifactRef, ...]: ...

    async def read_artifact(self, run_id: UUID, artifact_id: UUID) -> ArtifactContent: ...
```

查询不存在统一映射为 `RUN_NOT_FOUND`。取消和恢复先验证 Run 存在、状态和
`expected_version`，再进行副作用；错误不依赖异常文本。

`CreateRunCommand` 使用 Domain 的 `RunSpec`、`RunBudget` 和可信仓库引用。API 的
`repository.kind=FIXTURE|LOCAL_PATH` 在进入 Application 前由可信解析器转换为内部
`repo_ref`；模型 Action 永远不能提供或修改该映射。

`LOCAL_PATH` 必须相对于 `REPAIRPILOT_ALLOWED_WORKSPACE_ROOT`，解析真实路径后确认仍是
Git 仓库且没有越界。公开响应只返回逻辑仓库摘要，不返回规范化后的宿主路径。

V1-08 只注册 Composition Root 提供的 Provider Profile；真实 Provider 留给 V1-09。
请求省略 `provider_profile` 时使用可信默认值 `mock`，未知 Profile 以
`VALIDATION_ERROR` 拒绝。

API 创建请求中的可用字段为 Task、Repository、Base Commit、Test Command、
Allowed Paths、Budget 和可选 Provider Profile。它与 Domain `RunSpec` 一一映射，
不接受任意 Adapter 类名、Python 路径或 Prompt 模板。

## 6. 同步执行与取消

Create 请求同步执行，返回时 Run 已处于终态。执行顺序：

```text
validate command and idempotency key
-> claim idempotency key
-> resolve trusted repository source
-> create Workspace
-> persist CREATED Run
-> acquire lease and register active execution
-> AgentLoop.run
-> persist final Run
-> destroy Workspace
-> complete idempotency record
-> release lease
```

Workspace 创建成功但 Run 持久化失败、Provider/Tool 失败或请求取消时，都必须清理
Workspace。Artifact 内容使用独立根目录，不随 Workspace 销毁。

API 的取消请求与活动 Create 请求共享同一进程内的 `ActiveRunControl`。取消只设置
协作信号，不直接取消任意协程：

- AgentLoop 在每次模型调用前、工具执行前和 Loop 安全点检查信号。
- 当前外部调用完成后才取消；调用自身继续受原有超时限制。
- 取消路径先保存最后安全 Checkpoint，再追加 `RUN_CANCELLED`，将 Run 转为
  `CANCELLED`，保存终态并清理 Workspace。
- 终态 Run 再次取消返回当前状态，不追加第二个终态 Event。
- 本地没有活动执行且 Run 已 `RUNNING` 时，Application 只有取得执行租约后才能取消；
  租约冲突返回 `RUN_LEASE_CONFLICT`。

V1 默认单 Uvicorn worker。进程重启后的未完成 Run 通过现有 `RunRecoveryService`
恢复；活动控制表不是持久化事实源，不跨进程传播取消信号。

## 7. Artifact 持久化

新增独立 `artifact_root` 配置。内容路径只由可信 UUID 构造：

```text
<artifact_root>/<run_id>/<artifact_id>.bin
```

- `LocalArtifactWriter` 不再依赖 `WorkspaceHandleStore.artifacts_root`。
- `PostgresArtifactStore` 继续保存 `storage_ref=<artifact_id>.bin` 等元数据。
- `ArtifactStore.get` 先按 Artifact 元数据确认所属 Run，再读取对应 Run 目录。
- Workspace `destroy` 只删除临时仓库目录，不删除 Artifact Root。
- 路径规范化失败、越出 Artifact Root 或内容校验失败时不返回内容。
- Artifact Root 不得位于 `workspace_root` 内；启动和 readiness 只检查配置与非敏感
  可用性，不创建测试 Artifact。

该存储模型变化记录在 ADR-0003。V1-08 不实现保留期和删除 API。

## 8. Idempotency-Key

创建、取消和恢复都要求 `Idempotency-Key`：长度 16～128，只允许可打印 ASCII。
CLI 未提供时生成 UUID，并在 stderr 输出一次该键，便于重试。

新增 PostgreSQL 表 `agent_idempotency_keys`：

```text
scope          TEXT
idempotency_key TEXT
request_hash   TEXT
run_id         UUID NULL
state          TEXT
result_json    JSONB NULL
error_code     TEXT NULL
created_at     TIMESTAMPTZ
completed_at   TIMESTAMPTZ NULL
PRIMARY KEY (scope, idempotency_key)
```

`scope` 由固定单操作员、操作类型和目标 Run 组成。`request_hash` 是规范化请求 JSON 的
SHA-256。`result_json` 保存传输无关的最终 Run 快照，`error_code` 只保存稳定错误码；
HTTP 状态、错误消息和字段详情由 API 根据当前 Run 或错误映射生成。处理规则：

- 同 scope、同 key、同 hash 且已完成时返回保存的首次响应。
- 同 scope、同 key、不同 hash 返回 `409 IDEMPOTENCY_KEY_CONFLICT`。
- 同进程正在进行时等待首次请求完成，再返回缓存结果。
- 跨进程遇到未完成记录时不启动第二次执行，返回
  `409 IDEMPOTENCY_KEY_CONFLICT`；V1 不声称多 worker 幂等调度。
- 失败只在已经形成稳定错误码后缓存；进程崩溃不会伪造成功结果。

## 9. API 契约

所有路径位于 `REPAIRPILOT_API_PREFIX` 下，默认 `/api/v1`：

```text
GET  /health/live
GET  /health/ready
POST /agent/runs
GET  /agent/runs/{run_id}
GET  /agent/runs/{run_id}/events?after_sequence=0&limit=100
GET  /agent/runs/{run_id}/artifacts
GET  /agent/runs/{run_id}/artifacts/{artifact_id}
POST /agent/runs/{run_id}/cancel
POST /agent/runs/{run_id}/resume
```

认证规则：

- live、ready 不要求认证。
- 配置 Token 时，其他端点必须提供完全匹配的 Bearer Token；比较使用常量时间函数。
- development/test 且监听回环地址时允许未配置 Token。
- 非回环或 production 缺少 Token 由 Settings 在启动时拒绝。

`ready` 执行有界数据库探活并检查必要运行配置；数据库或关键配置不可用时返回 503。
响应只包含 `{"status":"ready"}` 或稳定错误信封，不返回连接串或内部路径。

公开 Run 响应至少包含：

- Run ID、状态、版本、Step、Tool Call 数和 Event sequence。
- 受长度限制的任务摘要、逻辑仓库摘要和测试命令。
- Budget 与 usage。
- Workspace state，不包含 Workspace ID 的宿主映射。
- 完成摘要、测试状态、Patch Artifact ID 或失败码。
- 创建、更新和完成时间。

Event 响应保留事件信封，并对 payload 使用按事件类型的白名单投影。Patch 正文、完整
模型请求/响应、完整工具输出、参数正文和环境信息不得直接进入事件响应；需要完整内容
时返回 Artifact 引用。

Artifact 列表只返回 ID、类型、Media Type、大小、SHA-256 和创建时间。下载接口重新
验证 Run 所有权，设置受控 `Content-Type`、`Content-Length` 和安全的
`Content-Disposition`，单次读取不超过已登记的 4 MiB Artifact 上限。

## 10. API 错误与观测

Domain/Application 异常由 API 映射为：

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

补充稳定码：

```text
AUTH_REQUIRED
INVALID_TOKEN
VALIDATION_ERROR
IDEMPOTENCY_KEY_MISSING
IDEMPOTENCY_KEY_CONFLICT
WORKSPACE_NOT_ALLOWED
RUN_NOT_FOUND
RUN_NOT_CANCELLABLE
```

已有 `RUN_VERSION_CONFLICT`、`RUN_NOT_RESUMABLE`、`RUN_LEASE_CONFLICT`、
`DATABASE_UNAVAILABLE` 和工具/Sandbox 错误继续复用。任何 5xx 都不得输出异常正文、
SQL、连接串或宿主路径。

每个响应包含 `X-Request-ID`。请求生命周期日志包含 request ID、method、path、status、
duration、run ID 和稳定错误码；Authorization、Cookie、API Key、完整 Task、完整
Prompt 和完整测试输出不进入日志。

## 11. CLI 契约

```text
repairpilot run
repairpilot status RUN_ID
repairpilot events RUN_ID
repairpilot artifacts RUN_ID
repairpilot artifact RUN_ID ARTIFACT_ID --output PATH
repairpilot cancel RUN_ID --expected-version VERSION
repairpilot resume RUN_ID --expected-version VERSION
```

`run` 至少接受 Task、测试命令、Fixture 或允许根目录内的仓库、Budget 和可选
Idempotency-Key。CLI 使用同一 Run Service，不直接实例化 Provider、Database 或
Sandbox。事件和 Artifact 默认输出受控摘要；Artifact 原文必须显式写到用户指定文件，
避免无界终端输出。

## 12. 数据流与一致性

- Run 初始 `CREATED` 快照在 Loop 前持久化，供查询与取消发现。
- Event Log 继续是执行事实来源；Run 表是可校正投影。
- Loop Checkpoint Writer 推进 Run 快照；Application 在终态追加 Event 后按最新版本
  保存投影，不覆盖较新的快照。
- 执行租约覆盖初始 Run 与恢复 Run，模型/Tool 调用期间不持有数据库写事务。
- Application 仅在租约持有期间注册活动控制；释放租约后不得继续执行。
- Workspace 成功清理后，Application 将终态 Run 投影中的 Workspace state 更新为
  `DESTROYED`；清理失败时更新为 `FAILED`。该投影变化不新增 Event 类型，也不恢复
  已终态 Run。
- Workspace 终态清理失败不回滚已提交 Run 终态，但记录非敏感日志并以阶段风险说明；
  V1 不新增 Event 类型。

## 13. 测试策略

Unit：

- Idempotency Key 格式、请求哈希稳定性和 scope 隔离。
- Run 公开投影、Event payload 白名单和 Artifact 元数据脱敏。
- Auth Token 缺失、错误、匹配和常量时间比较。
- API 错误码、HTTP 状态与 Request ID 信封。
- 协作取消在安全点生效，终态取消不产生第二个 Event。
- Settings 拒绝非回环无 Token、Artifact Root 位于 Workspace Root 内等非法配置。

Contract：

- OpenAPI 路径、请求/响应 Schema、认证和稳定错误信封快照。
- Event 公开投影不包含 Patch 正文、完整 Prompt 或宿主路径。
- CLI 命令参数和输出契约。

Component：

- 使用 Fake Run Service 验证路由只做协议映射，不直接访问 Adapter。
- 使用 Fake Stores/Workspace/Provider 验证 Create -> Query -> Cancel/Resume -> Artifact。
- 同一幂等键同载荷返回首次响应，不同载荷返回 409。
- 取消活动 Run 等待安全点结束，Create 与 Cancel 返回一致终态。
- Workspace destroy 后 Artifact 仍可读取，清理失败不伪造成功 Artifact。

Integration：

- 真实 PostgreSQL 迁移、幂等记录、Run/Event/Checkpoint/Artifact 往返。
- TestClient 使用真实 Composition 边界、Fake Model/Tools 和真实 Workspace。
- API 终态清理后重新创建 Artifact Store 仍可下载内容。
- readiness 使用真实 PostgreSQL，断库返回 503 且不泄露连接信息。
- 现有 PostgreSQL 恢复、Docker Sandbox 和中断恢复测试无回归。

## 14. 验收

- CLI 与 API 通过同一个 Application Service 完成创建、查询、取消和恢复。
- Run 创建使用显式 Budget、租约和同步终态语义。
- Idempotency、乐观版本、认证、readiness 和错误信封均有契约测试。
- Event/Artifact 响应经过白名单和大小边界，不泄露敏感内容。
- Workspace 终态清理后 Artifact 仍可读取。
- Domain/Runtime 依赖门禁保持不变。
- Unit、Contract、Component、真实 PostgreSQL/Docker Integration、Ruff、ty、
  Pyright、import-linter 和 `git diff --check` 全部通过。
- 阶段结束同步 README、roadmap、progress、V1 API/domain/testing 文档和阶段报告，
  打 `v1.08-cli-and-api` 标签后停止。

## 15. 已知风险

- 同步 HTTP 请求无法提供 V1.5 的后台作业恢复体验；客户端断开后执行生命周期需由
  阶段测试明确。
- 协作取消不会强杀正在执行的模型或工具调用，只保证下一次安全点停止。
- V1 幂等只提供单 worker 强语义；多 worker 的未完成记录返回冲突。
- Artifact Root 增加本地持久数据面，必须继续限制大小、路径和访问权限。
- Provider Profile 在 V1-08 仍由可信 Composition 注入，真实模型成功路径属于 V1-09。
