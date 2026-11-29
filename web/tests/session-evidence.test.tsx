import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { EventResponse } from '../src/api/types'
import { ToolTrace } from '../src/features/sessions/ToolTrace'

const sessionId = '10000000-0000-4000-8000-000000000001'
const turnId = '20000000-0000-4000-8000-000000000001'
const toolCallId = '60000000-0000-4000-8000-000000000001'
const now = '2026-11-29T12:00:00Z'

const events: EventResponse[] = [
  {
    event_id: '50000000-0000-4000-8000-000000000001',
    session_id: sessionId,
    turn_id: turnId,
    step_id: null,
    sequence: 5,
    type: 'TOOL_STARTED',
    schema_version: 'codeturn-v1',
    created_at: now,
    payload: { tool_call_id: toolCallId, tool_name: 'read_file' },
    causation_id: null,
    correlation_id: null,
  },
  {
    event_id: '50000000-0000-4000-8000-000000000002',
    session_id: sessionId,
    turn_id: turnId,
    step_id: null,
    sequence: 6,
    type: 'TOOL_FINISHED',
    schema_version: 'codeturn-v1',
    created_at: now,
    payload: {
      tool_call_id: toolCallId,
      tool_name: 'read_file',
      observation: {
        status: 'SUCCEEDED',
        summary: 'read 12 lines from service.py',
        artifact_refs: [],
      },
    },
    causation_id: null,
    correlation_id: null,
  },
]

describe('ToolTrace', () => {
  it('summarizes typed tool calls without becoming a second event stream', () => {
    render(<ToolTrace events={events} />)

    expect(screen.getByText('read_file')).toBeVisible()
    expect(screen.getByText('read 12 lines from service.py')).toBeVisible()
    expect(screen.getByText('SUCCEEDED')).toBeVisible()
  })
})
