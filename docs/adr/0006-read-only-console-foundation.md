# ADR-0006：独立 Web 前端与只读运行控制台

> 状态：Accepted
> 日期：2026-11-29
> 基线：`d08358e`

## Context

V1.5 后端已支持异步启动、Event SSE、Run 详情/Artifact 和人工审批，但没有 Run 列表、
前端工程或浏览器控制台。操作员只能通过 CLI、curl 或手工 URL 查看 Run。

本期需要先形成只读控制台闭环：查看最近 Run、打开详情、实时观察 Event、查看 Tool
Trace、Patch、Diff、测试和 Artifact。创建、审批、取消、恢复、重跑等写操作留在后续
切片，避免先做空页面或把业务动作藏在 UI 层。

## Decision

### 前端边界

使用独立 `web/` React SPA：

- React 19、TypeScript、Vite。
- TanStack Router、TanStack Query。
- Tailwind CSS、Radix UI、Lucide。
- pnpm 作为唯一包管理器。
- `openapi-typescript` 从后端 OpenAPI 生成类型。
- Vite 开发代理 `/api` 到 `127.0.0.1:8000`。
- 不引入 Redux、Next.js、Electron 或第二套设计系统。

前端只调用公开 REST/SSE，不读取 Python 内部对象、数据库或 Workspace。

### Run 列表 API

新增：

```text
GET /api/v1/agent/runs?status=RUNNING&limit=20&cursor=<opaque>
200:
{
  "items": RunResponse[],
  "next_cursor": string | null
}
```

- 默认按 `updated_at DESC, id DESC` 排序。
- `limit` 默认 20，最大 100。
- 游标为稳定、无敏感信息的 URL-safe opaque token。
- 复用 `RunResponse` 和现有运行状态枚举。
- 通过 RunStore Port 提供游标查询，API 不直接访问数据库。
- 本期不提前增加索引；真实数据证明需要后再迁移。

### 页面与数据流

```text
/runs
  -> REST Run 列表

/runs/:runId
  -> REST Run 快照
  -> REST 历史 Event
  -> SSE 从最后 sequence 继续
  -> REST Artifact 列表与受控下载
  -> SSE 失败时保留 REST 刷新降级
```

桌面详情使用概览、时间线、证据三栏；移动端改为三个标签页。Run 列表支持状态筛选和
游标“加载更多”。本期不展示创建、审批、取消或重跑按钮，只读展示
`WAITING_APPROVAL` 的脱敏预览与当前状态。

### 认证和安全

- Operator Token 只保存在当前标签页内存或 `sessionStorage`。
- Token 不进入 URL、Event、日志、截图或 `localStorage`。
- SSE 使用带 `Authorization` header 的 `fetch()` 流，不使用原生 EventSource。
- 不显示 Prompt、完整环境变量、Token、容器 ID、宿主路径或 Artifact 存储引用。
- Artifact 正文只通过受控 API 获取；Patch/Diff 预览有长度上限。

### 设计系统

采用开发者运营控制台方向：

- 深色中性底、Swiss/数据密集布局、Green/Red/Amber 状态色。
- IBM Plex Sans 作为正文，JetBrains Mono 用于 ID、命令、时间和代码。
- 细边框、低阴影、低动效；不使用营销页、渐变堆叠或装饰性动画。
- 可见焦点、44px 以上触控目标、键盘导航、`aria-busy` 和必要 live status。
- 375、768、1024、1440 宽度均无横向溢出或内容遮挡。

实际页面实现必须使用 `design-taste-frontend` 和 `ui-ux-pro-max` 完成设计质量与
无障碍门禁。

### 构建与运行

开发：

```text
uv run uvicorn repairpilot.composition:create_api_app --factory ...
cd web
pnpm dev
```

本期以两个本地进程运行，Vite 处理路由和 `/api` 代理。生产静态托管和同源打包不纳入
当前验收，避免同时扩展部署模型。

## Consequences

- 增加前端子系统、Node 依赖、pnpm 锁文件和浏览器测试。
- 后端新增公开列表 API，需要 OpenAPI 快照和真实 PostgreSQL 测试。
- 控制台在只读阶段即可独立验收，不会提前引入写操作状态风险。
- V1 CLI/API 与同步执行保持独立可用；关闭前端不影响 Harness。

## Implementation Tasks

1. 增加 RunStore 游标分页模型、PostgreSQL 查询和真实数据库测试。
2. 增加 `GET /agent/runs`、响应 Schema、筛选、游标与 OpenAPI 契约。
3. 创建 `web/` Vite/React/TypeScript 工程、pnpm 锁文件和 API 类型生成。
4. 实现 AppShell、认证、Query/REST/SSE 客户端和统一错误状态。
5. 实现 `/runs` 列表、状态筛选、分页和移动端布局。
6. 实现 `/runs/:runId` 概览、时间线、Tool Trace、Patch/Diff/测试/Artifact。
7. 完成 Vitest、Testing Library、Playwright、axe、V1/V1.5 回归和文档更新。

## Verification

- 后端 Unit/Contract/Component 与真实 PostgreSQL Integration 通过。
- OpenAPI 更新并生成 TypeScript 类型无漂移。
- `pnpm lint`、`pnpm test`、`pnpm build`、Playwright 和 axe 通过。
- 断线后 SSE 从最后 sequence 恢复，终态或查询失败有明确 UI 状态。
- 375/768/1024/1440 无横向溢出、遮挡、不可操作或阻断级无障碍问题。
- 不泄漏 Token、Prompt、宿主路径或内部 Artifact 引用。
