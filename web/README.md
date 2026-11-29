# RepairPilot Console

Read-only React console for the RepairPilot Run API.

```powershell
pnpm install
pnpm types:api
pnpm dev
```

Vite serves `127.0.0.1:5173` and proxies `/api` to the local API on port `8000`.

```powershell
pnpm lint
pnpm test
pnpm build
pnpm test:e2e
```

Operator tokens stay in `sessionStorage`; SSE uses authenticated `fetch()` streaming.
