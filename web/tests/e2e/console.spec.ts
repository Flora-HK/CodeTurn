import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const RUN_ID = '00000000-0000-4000-8000-000000000101'
const ARTIFACT_ID = '00000000-0000-4000-8000-000000000202'

const run = {
  id: RUN_ID,
  status: 'COMPLETED',
  version: 8,
  task_summary: 'Fix the failing null guard in invoice normalization',
  repository_ref: 'fixtures/invoice-normalizer',
  base_commit: '7a62f0c',
  test_command: ['python', '-m', 'pytest', '-q'],
  provider_profile: 'mock',
  current_step: 4,
  tool_call_count: 5,
  last_event_sequence: 18,
  budget: {
    max_steps: 8,
    max_tool_calls: 12,
    max_input_tokens: 40_000,
    max_output_tokens: 8_000,
    max_cost_usd: '0.25',
    max_wall_time_seconds: 900,
    no_progress_limit: 3,
  },
  budget_usage: {
    steps_completed: 4,
    tool_calls_completed: 5,
    input_tokens: 12_840,
    output_tokens: 2_210,
    cost_usd: '0.012',
    elapsed_seconds: 186,
  },
  workspace_state: 'DESTROYED',
  pending_approval: null,
  outcome: {
    summary: 'tests passed',
    acceptance_kind: 'TESTED',
    test_status: 'PASSED',
    patch_artifact_id: ARTIFACT_ID,
    error_code: null,
  },
  failure_code: null,
  created_at: '2026-11-29T07:58:00Z',
  updated_at: '2026-11-29T08:01:06Z',
  completed_at: '2026-11-29T08:01:06Z',
}

test.beforeEach(async ({ page }) => {
  await page.route('**/api/v1/agent/runs?*', async (route) => {
    await route.fulfill({
      json: { items: [run], next_cursor: null },
    })
  })
  await page.route(`**/api/v1/agent/runs/${RUN_ID}`, async (route) => {
    await route.fulfill({ json: run })
  })
  await page.route(`**/api/v1/agent/runs/${RUN_ID}/events?*`, async (route) => {
    await route.fulfill({
      json: [
        event(1, 'RUN_CREATED', { task_summary: run.task_summary }),
        event(2, 'MODEL_REQUESTED', { provider: 'mock', model: 'scripted' }),
        event(3, 'ACTION_PARSED', {
          step: 1,
          action_type: 'TOOL_CALL',
          tool_name: 'apply_patch',
          reason: 'Apply the null guard',
        }),
        event(4, 'TOOL_FINISHED', {
          tool_call_id: '00000000-0000-4000-8000-000000000301',
          tool_name: 'apply_patch',
          duration_ms: 42,
          observation: {
            status: 'SUCCEEDED',
            summary: 'Patch applied to invoice_normalizer.py',
            artifact_refs: [ARTIFACT_ID],
            truncated: false,
          },
        }),
        event(5, 'RUN_COMPLETED', {
          summary: 'tests passed',
          acceptance_kind: 'TESTED',
          test_status: 'PASSED',
          patch_artifact_id: ARTIFACT_ID,
        }),
      ],
    })
  })
  await page.route(`**/api/v1/agent/runs/${RUN_ID}/artifacts`, async (route) => {
    await route.fulfill({
      json: [
        {
          artifact_id: ARTIFACT_ID,
          run_id: RUN_ID,
          kind: 'PATCH',
          media_type: 'text/x-diff',
          size_bytes: 1_284,
          sha256: 'a'.repeat(64),
          created_at: '2026-11-29T08:00:30Z',
        },
      ],
    })
  })
})

test('operator can inspect run list and evidence timeline', async ({ page }, testInfo) => {
  await page.goto('/runs')
  await expect(
    page.getByRole('heading', { name: /read the execution/i }),
  ).toBeVisible()
  await expect(page.getByText(run.task_summary)).toBeVisible()

  const listAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  expect(listAxe.violations).toEqual([])
  await page.screenshot({
    path: testInfo.outputPath('run-list.png'),
    fullPage: true,
  })

  await page.getByText(run.task_summary).click()
  await expect(page.getByRole('heading', { name: 'Execution timeline' }).first()).toBeVisible()
  await expect(page.getByText('TOOL_FINISHED').filter({ visible: true })).toBeVisible()
  if (testInfo.project.name === 'mobile') {
    await page.getByRole('tab', { name: 'Evidence' }).click()
  }
  await expect(
    page.getByRole('heading', { name: 'Evidence' }).filter({ visible: true }),
  ).toBeVisible()

  const detailAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  expect(detailAxe.violations).toEqual([])

  await page.screenshot({
    path: testInfo.outputPath('run-detail.png'),
    fullPage: true,
  })
})

function event(sequence: number, type: string, payload: Record<string, unknown>) {
  return {
    event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, '0')}`,
    run_id: RUN_ID,
    sequence,
    type,
    schema_version: 'agent-protocol-v1',
    created_at: `2026-11-29T08:00:0${sequence}Z`,
    causation_id: null,
    correlation_id: null,
    payload,
  }
}
