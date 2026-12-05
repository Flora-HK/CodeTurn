import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { join } from 'node:path'

const TRACE_ID = '33333333-3333-4333-8333-333333333333'
const NOW = '2026-12-05T10:00:00Z'

test('observability dashboard shows metrics and resolves a trace', async ({
  page,
}, testInfo) => {
  await page.route('**/api/v1/observability/metrics', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        generated_at: NOW,
        http: {
          requests_total: 12,
          responses_by_status: { '200': 10, '202': 2 },
          latency_ms: { p50_ms: 18, p95_ms: 42 },
        },
        turns: {
          total: 4,
          queued: 0,
          running: 1,
          completed: 2,
          failed: 1,
          cancelled: 0,
        },
        models: {
          requests: 6,
          responses: 5,
          errors: 1,
          input_tokens: 1200,
          output_tokens: 340,
          cost_usd: '0.024',
          latency_ms: { p50_ms: 820, p95_ms: 1560 },
        },
        tools: {
          started: 3,
          succeeded: 2,
          failed: 1,
          invalid_arguments: 1,
          timeouts: 0,
          latency_ms: { p50_ms: 54, p95_ms: 180 },
        },
        approvals: {
          requested: 1,
          granted: 1,
          denied: 0,
          pending: 0,
          wait_ms: { p50_ms: 2400, p95_ms: 2400 },
        },
        context: {
          compactions_started: 1,
          compactions_completed: 1,
          compaction_failures: 0,
          budget_exhaustions: 0,
        },
      }),
    }),
  )
  await page.route(`**/api/v1/observability/traces/${TRACE_ID}`, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        trace_id: TRACE_ID,
        events: [
          {
            event_id: '50000000-0000-4000-8000-000000000001',
            session_id: '10000000-0000-4000-8000-000000000001',
            turn_id: '20000000-0000-4000-8000-000000000001',
            step_id: null,
            sequence: 4,
            type: 'MODEL_REQUESTED',
            schema_version: 'codeturn-v1',
            created_at: NOW,
            payload: {},
            causation_id: null,
            correlation_id: TRACE_ID,
            trace_id: TRACE_ID,
          },
          {
            event_id: '50000000-0000-4000-8000-000000000002',
            session_id: '10000000-0000-4000-8000-000000000001',
            turn_id: '20000000-0000-4000-8000-000000000001',
            step_id: null,
            sequence: 9,
            type: 'TURN_FAILED',
            schema_version: 'codeturn-v1',
            created_at: NOW,
            payload: { error_code: 'MODEL_ERROR' },
            causation_id: null,
            correlation_id: TRACE_ID,
            trace_id: TRACE_ID,
          },
        ],
      }),
    }),
  )

  await page.goto('/observability')

  await expect(page.getByRole('heading', { name: '运行观测' })).toBeVisible()
  await expect(page.getByText('2 完成 · 1 失败')).toBeVisible()
  await expect(page.getByText('$0.024')).toBeVisible()

  await page.getByLabel('Trace ID').fill(TRACE_ID)
  await page.getByRole('button', { name: '查询 trace' }).click()
  await expect(page.getByText('MODEL_REQUESTED')).toBeVisible()
  await expect(page.getByText('TURN_FAILED')).toBeVisible()

  const accessibility = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze()
  expect(accessibility.violations).toEqual([])

  if (testInfo.project.name === 'desktop') {
    await page.setViewportSize({ width: 1440, height: 1100 })
    await page.screenshot({
      path: join(
        process.cwd(),
        '..',
        'docs',
        'assets',
        'codeturn',
        'observability-light.png',
      ),
      fullPage: true,
    })
  }
})
