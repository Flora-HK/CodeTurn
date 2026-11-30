import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'

import type { EventResponse, SessionDetailResponse } from '../src/api/types'
import { ChatStream } from '../src/features/sessions/ChatStream'

const now = '2026-11-29T12:00:00Z'
const session: SessionDetailResponse = {
  id: '10000000-0000-4000-8000-000000000001',
  mode: 'CHAT',
  title: 'Runtime discussion',
  repository_ref: null,
  base_commit: null,
  workspace_state: null,
  status: 'ACTIVE',
  active_turn_id: null,
  session_context_artifact_id: null,
  last_event_sequence: 8,
  version: 2,
  created_at: now,
  updated_at: now,
  latest_turn: null,
  messages: [
    {
      message_id: '30000000-0000-4000-8000-000000000001',
      session_id: '10000000-0000-4000-8000-000000000001',
      turn_id: '20000000-0000-4000-8000-000000000001',
      role: 'USER',
      content: 'What is a Turn?',
      event_sequence: 2,
      created_at: now,
    },
    {
      message_id: '30000000-0000-4000-8000-000000000002',
      session_id: '10000000-0000-4000-8000-000000000001',
      turn_id: '20000000-0000-4000-8000-000000000001',
      role: 'ASSISTANT',
      content: 'A Turn is one complete user request lifecycle.',
      event_sequence: 8,
      created_at: now,
    },
  ],
}

const events: EventResponse[] = [
  {
    event_id: '50000000-0000-4000-8000-000000000001',
    session_id: session.id,
    turn_id: '20000000-0000-4000-8000-000000000001',
    step_id: null,
    sequence: 4,
    type: 'TURN_STARTED',
    schema_version: 'codeturn-v1',
    created_at: now,
    payload: {},
    causation_id: null,
    correlation_id: null,
  },
  {
    event_id: '50000000-0000-4000-8000-000000000002',
    session_id: session.id,
    turn_id: '20000000-0000-4000-8000-000000000001',
    step_id: null,
    sequence: 7,
    type: 'TURN_COMPLETED',
    schema_version: 'codeturn-v1',
    created_at: now,
    payload: { summary: 'answered' },
    causation_id: null,
    correlation_id: null,
  },
]

afterEach(cleanup)

describe('ChatStream', () => {
  it('groups a Turn and reveals every original event on demand', async () => {
    const user = userEvent.setup()
    render(<ChatStream session={session} events={events} />)

    expect(screen.getByText('What is a Turn?')).toBeVisible()
    expect(
      screen.getByText('A Turn is one complete user request lifecycle.'),
    ).toBeVisible()

    const summary = screen.getByRole('button', {
      name: /展开执行摘要/,
    })
    expect(summary).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('TURN_STARTED')).not.toBeInTheDocument()

    await user.click(summary)

    expect(summary).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('TURN_STARTED')).toBeVisible()
    expect(screen.getByText('TURN_COMPLETED')).toBeVisible()
  })
})
