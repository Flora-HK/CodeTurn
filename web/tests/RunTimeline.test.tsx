import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { EventResponse } from '../src/api/types'
import { RunTimeline } from '../src/features/runs/RunTimeline'

const events: EventResponse[] = [
  {
    event_id: '00000000-0000-4000-8000-000000000001',
    run_id: '00000000-0000-4000-8000-000000000010',
    sequence: 1,
    type: 'MODEL_REQUESTED',
    schema_version: 'agent-protocol-v1',
    created_at: '2026-11-29T08:00:00Z',
    causation_id: null,
    correlation_id: null,
    payload: { provider: 'mock', model: 'scripted' },
  },
  {
    event_id: '00000000-0000-4000-8000-000000000002',
    run_id: '00000000-0000-4000-8000-000000000010',
    sequence: 2,
    type: 'CHECKPOINT_SAVED',
    schema_version: 'agent-protocol-v1',
    created_at: '2026-11-29T08:00:01Z',
    causation_id: null,
    correlation_id: null,
    payload: { checkpoint_id: 'checkpoint' },
  },
]

describe('RunTimeline', () => {
  it('hides diagnostic events until the operator asks for them', async () => {
    const user = userEvent.setup()
    render(<RunTimeline events={events} streamState="live" />)

    expect(screen.getByText('MODEL_REQUESTED')).toBeVisible()
    expect(screen.queryByText('CHECKPOINT_SAVED')).not.toBeInTheDocument()

    await user.click(screen.getByRole('checkbox', { name: /diagnostics/i }))

    expect(screen.getByText('CHECKPOINT_SAVED')).toBeVisible()
  })
})
