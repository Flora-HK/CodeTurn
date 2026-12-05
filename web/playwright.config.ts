import { defineConfig, devices } from '@playwright/test'

const apiPort = Number(process.env.CODETURN_E2E_API_PORT ?? 8001)
const apiOrigin = `http://127.0.0.1:${apiPort}`

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: true,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command:
        `.venv\\Scripts\\uvicorn.exe codeturn.composition:create_api_app --factory --host 127.0.0.1 --port ${apiPort}`,
      cwd: '..',
      url: `${apiOrigin}/api/v1/sessions`,
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        ...process.env,
        CODETURN_DATABASE_URL:
          'postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test',
        CODETURN_ALLOWED_WORKSPACE_ROOT: 'E:/Projects',
        CODETURN_WORKSPACE_ROOT:
          'E:/Projects/codeturn-artifacts/e2e/workspaces',
        CODETURN_ARTIFACT_ROOT:
          'E:/Projects/codeturn-artifacts/e2e/artifacts',
        CODETURN_MODEL_PROVIDER: 'mock',
      },
    },
    {
      command: 'pnpm dev --host 127.0.0.1',
      port: 5173,
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        ...process.env,
        VITE_API_TARGET: apiOrigin,
      },
    },
  ],
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
})
