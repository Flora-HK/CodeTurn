import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ObservabilityPage } from '../src/features/observability/ObservabilityPage'

const metrics = {
  generated_at: '2026-12-05T10:00:00Z',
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
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('ObservabilityPage', () => {
  it('shows persisted event metrics and a trace lookup', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(metrics), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    )
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })

    render(
      <QueryClientProvider client={queryClient}>
        <ObservabilityPage />
      </QueryClientProvider>,
    )

    expect(
      await screen.findByRole('heading', { name: '运行观测' }),
    ).toBeVisible()
    expect(screen.getByText('4')).toBeVisible()
    expect(screen.getByText('2 完成 · 1 失败')).toBeVisible()
    expect(screen.getByText(/1\.2k 输入 Token/)).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Trace ID' })).toBeVisible()
    expect(screen.getByRole('button', { name: '查询 trace' })).toBeVisible()
  })
})
