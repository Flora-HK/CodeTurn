# RepairPilot V1.5 开发指导

> 状态：In Progress；后端控制面与只读 React 控制台已实现
> 日期：2026-11-28
> 基线：V1 `v1.09-v1-release`
> 目标：完成可观察、可审批、可取消和可恢复的浏览器控制面

本文以“尽快形成完整可演示闭环”为优先，不追求大而全的平台化设计。下列内容是 V1.5
的实施指导，不是已批准的最终架构；新增执行生命周期和公开 API 前仍需按仓库规则完成
设计评审。V1.5 整体属于 L2；拆分后的局部任务仍按
[开发任务分级](../../engineering/development-workflow.md) 分别判断，不为每个小任务
重复创建设计和阶段报告。

首个控制面基础切片已通过
[ADR-0004](../../adr/0004-process-local-run-lifecycle-and-sse.md)固化。后续审批和前端
任务仍需按各自公开契约与风险重新确认，本指导不替代逐项实现决策。

审批后端已通过
[ADR-0005](../../adr/0005-persistent-approval-resume.md)固化，当前下一步是浏览器
操作层。只读控制台已通过
[ADR-0006](../../adr/0006-read-only-console-foundation.md)固化。

## 1. V1.5 的完成标准

V1.5 完成后，一名本地操作员应当能够：

1. 在浏览器中发起一次 Python 仓库修复 Run。
2. 创建请求立即得到 Run ID，并看到 Run 正在执行。
3. 实时查看模型 Action、Policy、Tool、Observation、测试和错误事件。
4. 查看当前预算、Step、修改文件、Patch、Git Diff 和测试结果。
5. 遇到 `WAITING_APPROVAL` 时批准或拒绝待执行工具。
6. 取消正在执行的 Run，并恢复未完成 Run。
7. 页面刷新或 SSE 断线后，依靠 REST 和 Event 序号恢复完整状态。
8. 从终态 Run 创建关联的新 Run，而不是恢复终态 Run。
9. 在桌面和移动端完成上述主要操作。
10. 关闭前端后，原 V1 CLI 与 REST API 仍能独立工作。

## 2. 范围

### 2.1 包含

- 控制面 Run 启动入口。
- SSE Event 流和断线续传。
- 审批批准、拒绝和审批后继续执行。
- Run 列表、详情、时间线、Tool Trace、Patch 和测试结果查看。
- 取消、恢复和重跑。
- 基础认证、错误反馈、移动端和无障碍。
- Vitest、Testing Library、Playwright 和 axe 测试。

### 2.2 不包含

- 多 Agent、Subagent、Agent Teams。
- MCP、Hooks、Skills 和代码 Embedding/Rerank。
- 多语言仓库。
- 远程 Workspace、Kubernetes 和云部署。
- 持久任务队列、多 worker 调度和大规模并发。
- 自动提交、自动创建 PR 和用户仓库直接修改。
- 完整 IDE、终端模拟器、Electron 客户端或聊天应用。
- 聊天记录、用户后台服务和多租户 RBAC。

V1.5 可以有受限的进程内执行任务，但它不是 V3 的持久后台任务系统。服务重启后，
未完成 Run 仍依赖现有 PostgreSQL Event、Checkpoint、租约和恢复接口继续。

## 3. 当前基础

可以直接复用：

- `POST /api/v1/agent/runs` 的同步 Run 创建。
- Run 查询、Event 查询、Artifact 列表和下载。
- 取消、恢复、Bearer Token、`Idempotency-Key` 和乐观版本。
- PostgreSQL 中的 Run、Event、Checkpoint、Artifact 和幂等记录。
- `WAITING_APPROVAL`、`APPROVAL_REQUESTED/GRANTED/DENIED` 领域契约。
- 公开 Event 的字段白名单投影。
- OpenAPI 和现有契约测试。

必须补齐：

- 当前创建 Run 是同步请求，执行结束才返回 Run ID，浏览器无法订阅“正在执行”的
  Run。这是 V1.5 的首要生命周期问题。
- 没有 SSE。
- 没有批准、拒绝接口。
- 没有“重跑为新 Run”的公开契约。
- 审批事件只有参数摘要，没有适合操作员判断的有界参数预览。
- 没有前端工程、页面路由、API 客户端和浏览器测试。

## 4. 参考项目采用方式

| 参考项目 | 采用的最小机制 | 明确不采用 |
|---|---|---|
| OpenAI Agents SDK | HITL 中断、可持久化 RunState、审批后恢复、受控 Trace | 不替换现有 Agent Runner，不接入托管能力 |
| LangGraph | interrupt/resume、状态快照和恢复前校验 | 不引入 Graph/线程框架改写 Agent Loop |
| OpenHands | 控制面与执行面分离、Run 时间线、Tool Trace、Workspace 证据展示 | 不复制完整 React/Electron/Agent Server |
| Aider | 修改文件列表、Patch/Diff 查看、以 Git 为中心的检查 | 不复制其 CLI 或编辑格式 |
| SWE-agent | 轨迹分层、失败分类、测试与成本证据 | 不接入完整 SWE-bench 平台 |
| nanobot | Session/运行状态映射、稳定错误和测试组织 | 不引入多 Channel、Cron、Dream |

本轮不直接复制上述项目代码。若后续决定复用 MIT/Apache 代码，必须固定 commit、
核对许可证并更新 `THIRD_PARTY_NOTICES.md`。

## 5. 推荐的最小实现方案

### 5.1 Run 生命周期

保留 V1 同步接口，新增 V1.5 控制面启动入口：

```text
POST /api/v1/agent/runs/start
Idempotency-Key: <key>
-> 202 Accepted
-> { run_id, status, version, ... }
```

该接口只完成 Workspace、Run 和执行租约准备，然后把执行放到 FastAPI 进程内的受控
Task 中，并立即返回 Run ID。原 `POST /api/v1/agent/runs` 继续提供同步语义，避免破坏
V1 CLI 和已有客户端。

实现上拆出明确的 `prepare` 与 `execute` 边界，至少做到：

- Run 先持久化，再返回 `run_id`。
- 执行 Task 只调用 Application Service，不直接写数据库。
- Task 异常必须映射为稳定失败码，不能让 Run 无限停留。
- 服务关闭时请求协作取消；未完成状态依赖租约过期和现有恢复流程处理。
- 同一个 Run 同时只能有一个执行所有者。

这可以满足浏览器观察和操作，但不引入 V3 持久任务队列。若实现时无法保证租约与恢复
语义，停止并补 ADR，不得用内存状态伪造可靠性。

### 5.2 SSE

新增：

```text
GET /api/v1/agent/runs/{run_id}/events/stream?after_sequence=N
```

规则：

- 只发送与 REST 相同的公开 Event 投影。
- 从 `after_sequence` 之后读取 PostgreSQL Event，不依赖内存事件总线。
- SSE `id` 使用 Event `sequence`。
- 周期性发送 heartbeat 注释，防止代理或浏览器误判断线。
- Run 到达终态并发送最后一个 Event 后关闭连接。
- 客户端断线后带上最后序号重新连接。
- 页面初次加载先调用 REST 获取 Run 快照和最近 Event，再建立 SSE。
- SSE 失败时保留 REST 刷新作为降级路径。

推荐前端状态流：

```text
REST 加载 Run
-> REST 加载 after_sequence=0 的历史 Event
-> SSE 从最后 sequence 继续
-> 断线：指数退避重连
-> 终态：停止重连并做一次最终 REST 校验
```

### 5.3 审批

新增一个 Run 级审批接口：

```text
POST /api/v1/agent/runs/{run_id}/approval
Idempotency-Key: <key>

{
  "approval_request_id": "<uuid>",
  "decision": "APPROVE",
  "expected_run_version": 5,
  "reason": "operator approved"
}
```

关键要求：

- 必须匹配当前 `pending_approval.request_id`，防止旧页面批准新的请求。
- 必须校验 Run 版本、状态和待审批工具。
- 批准或拒绝各产生唯一 Event。
- 审批后从持久化 Event/Checkpoint 恢复，不依赖仍在内存中的旧协程。
- Run 执行器不应为了等待人工决定而长期挂起。
- 批准：清除待审批状态，执行原工具，再继续 Loop。
- 拒绝：追加拒绝 Observation，让模型依据拒绝结果决定下一步；不得静默执行。
- 页面只显示脱敏、限长的参数预览、工具名、风险和审批原因。
- 原始参数仍按 V1 Event 存储边界处理，不直接返回完整 Prompt 或敏感内容。

现有 `ApprovalRequest` 只有参数摘要。为支持人工判断，可以增加可选且向后兼容的
`arguments_summary`；它必须是白名单、限长、脱敏后的展示数据。字段变化需要更新
Event/Checkpoint Schema 快照。

### 5.4 取消、恢复和重跑

- 取消继续使用协作取消，不声称立即终止模型或 Docker 进程。
- 恢复只用于有合法 Checkpoint 的未完成 Run。
- 终态 Run 不恢复；“重跑”创建新 Run，并增加可选 `parent_run_id` 或等价关联。
- 页面上的恢复、取消、重跑操作都必须带 `Idempotency-Key` 和期望版本。
- 冲突时提示用户刷新，不能自动覆盖数据库中的新状态。

## 6. 前端实现指导

### 6.1 技术选择

沿用版本架构，不额外发明新栈：

- React 19 + TypeScript + Vite。
- TanStack Router + TanStack Query。
- Tailwind CSS + Radix UI + Lucide。
- OpenAPI 生成 TypeScript 类型和轻量请求封装。
- Vitest + Testing Library。
- Playwright + axe。

不引入 Redux、Next.js、Electron、组件市场或第二套设计系统。SSE 和服务器状态以
TanStack Query、Event 序号和数据库状态为准。

### 6.2 页面结构

首版只需要三个层级：

```text
/runs
  Run 列表

/runs/:runId
  Run 总览 + 时间线 + 证据

/runs/:runId 内的操作弹层
  创建、审批、取消、恢复、重跑
```

Run 列表建议字段：

- Run ID 短标识。
- 任务摘要。
- 状态。
- 当前 Step / 最大 Step。
- 工具调用数。
- 创建时间和更新时间。
- 失败码。
- 进入详情的链接。

Run 详情推荐桌面三栏：

```text
顶部：状态、任务、预算、操作按钮
左侧：Run 元数据、文件修改、测试状态
中间：Event 时间线 / Tool Trace
右侧：Patch、Diff、测试日志、Artifact
```

移动端将三栏折叠成顶部状态与三个标签页：

```text
概览 | 时间线 | 证据
```

不追求营销页或复杂动画。优先保证状态明确、证据可读、错误可处理。

### 6.3 时间线

时间线按 Event `sequence` 升序展示，并可折叠低信号事件：

- 模型请求与响应用一条聚合 Step 显示。
- Action、Policy、Tool Call 和 Observation 保持因果关系。
- Tool Call 显示名称、时长、状态、错误码和 Artifact。
- 同一 Step 的重复进度事件默认折叠。
- `APPROVAL_REQUESTED` 显示为需要操作的突出节点。
- `CONTEXT_COMPACTION_STARTED/COMPACTED` 显示为上下文压缩节点。
- `RUN_RESUMED`、`RUN_CANCELLED`、`RUN_COMPLETED/FAILED` 是显著状态节点。

参考 SWE-agent 的失败分类，时间线错误至少区分：

- 模型失败或非法输出。
- 工具参数或权限失败。
- Sandbox 不可用或超时。
- Patch 无法应用。
- 测试失败。
- 预算耗尽或无进展。
- 状态/版本/租约冲突。

### 6.4 Patch 与测试证据

参考 Aider 的 Git 中心工作流：

- 修改文件列表先展示，再按文件加载 Diff。
- Patch Artifact 和 Git Diff 明确区分。
- 测试证据显示命令、退出码、耗时、关键输出和完整日志入口。
- 默认只渲染有界预览；完整内容通过 Artifact 下载。
- 不提供在浏览器中直接编辑 Workspace 的能力。

### 6.5 操作和错误

- 创建 Run：显示仓库、测试命令、Provider、预算。
- 审批：展示审批原因、工具、参数摘要和风险；批准与拒绝使用不同强调。
- 取消：说明是安全点停止。
- 恢复：仅在 API 返回可恢复时启用。
- 重跑：明确创建新 Run，不复用旧 Run ID。
- `409` 冲突：刷新当前 Run，并提示操作未应用。
- `409` 幂等冲突：显示请求冲突，不自动换新键重试。
- `503`：显示服务未就绪，保留当前页面数据。

### 6.6 认证和安全

- 本地开发可从页面输入 Operator Token。
- Token 默认只保存在当前标签页内存或 `sessionStorage`，不使用长期 `localStorage`。
- Token 不进入 URL、Event、错误消息、前端日志或截图文案。
- 所有 Artifact 内容通过受控 API 下载。
- 页面不显示原始 Prompt、API Key、环境变量、容器 ID、宿主路径或 Artifact 存储引用。
- 非回环部署必须启用 Bearer Token，V1.5 不扩展为账户体系。

## 7. 实施顺序

按以下顺序完成，避免先做漂亮的空页面：

1. **生命周期设计**：确定 202 启动入口、进程内 Task、租约和恢复语义。
2. **控制面启动 API**：立即返回 Run ID，原同步 API 保持可用。
3. **SSE**：实现持久 Event 流、心跳、终态关闭和断线续传测试。
4. **审批后端**：批准、拒绝、Checkpoint 恢复和重复副作用测试。
5. **前端骨架**：Vite、路由、查询、OpenAPI 类型、Token 和服务错误页。
6. **只读控制台**：Run 列表、详情、时间线、Patch、测试和 Artifact。
7. **操作闭环**：创建、审批、取消、恢复和重跑。
8. **恢复与发布**：移动端、无障碍、Playwright、V1 回归、文档和阶段标签。

每一步都应产生可运行结果：

- 第 2 步后，CLI/HTTP 可以拿到执行中的 Run ID。
- 第 3 步后，可以用 curl 或浏览器 EventSource 观察运行。
- 第 4 步后，API 可以完成审批并继续运行。
- 第 6 步后，用户可以看到完整执行证据。
- 第 7 步后，主要业务流程可以从页面完成。

## 8. 测试重点

不要求每个样式细节 TDD，但以下契约必须有失败测试与回归测试：

- 202 启动接口先持久化 Run 再返回 ID。
- 同一 Run 不会出现两个执行所有者。
- SSE 不重复、不跳序，断线后可从最后 sequence 续传。
- SSE 和 REST 使用相同公开投影，不泄漏内部字段。
- 审批请求 ID 不匹配、版本冲突和重复批准均被拒绝。
- 批准后工具只执行一次；拒绝后不会执行目标工具。
- 服务中断后的恢复不会重复已完成副作用。
- 前端 SSE 断开、刷新、终态和查询失败时有明确状态。
- Playwright 覆盖创建、观察、审批、取消和恢复主流程。
- axe 检查关键页面，不出现阻断级无障碍问题。
- V1 CLI、同步 API、Mock 评测和原有集成测试保持可用。

后端测试继续使用真实 PostgreSQL 和真实 Docker Sandbox。前端单元测试可以 Mock
网络，但端到端验收不能只用 Fake 替代真实 Run 持久化和 Sandbox。

## 9. 提交与验收边界

建议每个提交只覆盖一个可回滚能力：

1. 生命周期设计/ADR。
2. 控制面启动 API。
3. SSE。
4. 审批。
5. 前端骨架与 API 客户端。
6. 只读页面。
7. 操作闭环。
8. 测试、文档和发布。

阶段完成前至少验证：

```powershell
uv run ruff format --check .
uv run ruff check .
uv run ty check --python .venv --project . src
uv run pyright
uv run lint-imports
uv run alembic check
uv run pytest tests/unit tests/contract tests/component -q
uv run pytest tests/integration -q -m integration
uv run repairpilot eval --suite v1 --provider-profile mock
```

前端目录建立后增加：

```powershell
pnpm lint
pnpm test
pnpm build
pnpm exec playwright test
```

包管理器可在前端脚手架设计时确定；若采用 npm，则替换为对应命令。不得在 V1.5 中
无理由引入第二套锁文件管理方式。

## 10. 主要风险和停止条件

以下问题未解决时不得继续堆叠页面功能：

- 创建 Run 时仍不能及时获得 Run ID。
- 审批后恢复依赖内存协程，服务重启后无法继续。
- SSE 直接推送内部 Event，绕过公开投影。
- `WAITING_APPROVAL` 的 Workspace 被提前销毁。
- 同一 Run 可被两个执行者同时消费。
- Artifact 通过宿主路径访问，而不是受控 API。
- 前端使用 Fake 状态替代真实数据库和 Sandbox 验收。

遇到这些问题应回到生命周期、审批或事件契约设计，不在 UI 层打补丁。

## 11. 交付定义

V1.5 不以“页面已经出现”作为完成标准，而以以下闭环为准：

```text
浏览器发起 Run
-> 立即获得 Run ID
-> SSE 和 REST 显示执行
-> 页面批准或拒绝工具
-> Run 继续并完成
-> 查看 Patch、Diff 和测试证据
-> 刷新或断线后状态恢复
-> 取消、恢复和重跑可用
-> 原 V1 CLI/API 和评测仍通过
```

完成该闭环后再补视觉细节。若时间或依赖受限，优先保留可观察、可审批、可恢复的真实
业务链路，削减装饰、动画和非关键统计。
