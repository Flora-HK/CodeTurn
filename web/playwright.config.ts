import { defineConfig, devices } from '@playwright/test'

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
        '.venv\\Scripts\\uvicorn.exe codeturn.composition:create_api_app --factory --host 127.0.0.1 --port 8000',
      cwd: '..',
      url: 'http://127.0.0.1:8000/api/v1/sessions',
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
    },
  ],
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
})
