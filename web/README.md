# RepairPilot 运行控制台

RepairPilot Run API 的只读 React 控制台。

```powershell
pnpm install
pnpm types:api
pnpm dev
```

Vite 在 `127.0.0.1:5173` 提供服务，并将 `/api` 代理到本地 `8000` 端口。

```powershell
pnpm lint
pnpm test
pnpm build
pnpm test:e2e
```

操作员令牌只保存在 `sessionStorage`；SSE 使用带认证的 `fetch()` 流读取。
