import { defineConfig, devices } from '@playwright/test'
import { join } from 'node:path'

const apiPort = Number(process.env.CODETURN_E2E_API_PORT ?? 8001)
const apiOrigin = `http://127.0.0.1:${apiPort}`
const e2eRoot =
  process.env.CODETURN_E2E_ROOT ??
  (process.platform === 'win32' ? 'E:/Projects' : '/tmp/codeturn-e2e')
const pythonExecutable =
  process.platform === 'win32'
    ? '.venv\\Scripts\\python.exe'
    : '.venv/bin/python'
const e2eDatabaseUrl =
  process.env.CODETURN_E2E_DATABASE_URL ??
  'postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_e2e'
if (!e2eDatabaseUrl.endsWith('/repairpilot_e2e')) {
  throw new Error('CODETURN_E2E_DATABASE_URL must target repairpilot_e2e')
}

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
      command: `${pythonExecutable} scripts/start_e2e_backend.py --port ${apiPort}`,
      cwd: '..',
      url: `${apiOrigin}/api/v1/sessions`,
      reuseExistingServer: true,
      timeout: 120_000,
      env: {
        ...process.env,
        CODETURN_DATABASE_URL: e2eDatabaseUrl,
        CODETURN_E2E_ROOT: e2eRoot,
        CODETURN_ALLOWED_WORKSPACE_ROOT: e2eRoot,
        CODETURN_WORKSPACE_ROOT: join(
          e2eRoot,
          'codeturn-artifacts',
          'e2e',
          'workspaces',
        ),
        CODETURN_ARTIFACT_ROOT: join(
          e2eRoot,
          'codeturn-artifacts',
          'e2e',
          'artifacts',
        ),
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
