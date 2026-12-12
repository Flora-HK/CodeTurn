import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { TurnResponse } from '../src/api/types'
import { ApprovalCard } from '../src/features/sessions/ApprovalCard'

afterEach(cleanup)

const turn: TurnResponse = {
  id: '20000000-0000-4000-8000-000000000001',
  session_id: '10000000-0000-4000-8000-000000000001',
  user_message_id: '30000000-0000-4000-8000-000000000001',
  status: 'WAITING_APPROVAL',
  base_commit: 'a'.repeat(40),
  result_commit: null,
  current_step: 1,
  tool_call_count: 0,
  last_event_sequence: 8,
  budget: {
    max_steps: 16,
    max_tool_calls: 24,
    max_input_tokens: 48_000,
    max_output_tokens: 8_000,
    max_cost_usd: '0.25',
    max_wall_time_seconds: 900,
    no_progress_limit: 3,
  },
  budget_usage: {
    steps_completed: 1,
    tool_calls_completed: 0,
    input_tokens: 10,
    output_tokens: 4,
    cost_usd: '0',
    elapsed_seconds: 1,
  },
  pending_approval: {
    approval_id: '40000000-0000-4000-8000-000000000001',
    tool_call_id: '50000000-0000-4000-8000-000000000001',
    tool_name: 'apply_patch',
    arguments_digest: 'b'.repeat(64),
    arguments_preview: { patch_bytes: 120 },
    reason: 'Apply reviewed patch',
    requested_at: '2026-11-29T12:00:00Z',
  },
  outcome: null,
  failure_code: null,
  version: 3,
  created_at: '2026-11-29T12:00:00Z',
  updated_at: '2026-11-29T12:00:01Z',
  completed_at: null,
}

describe('ApprovalCard', () => {
  it('requires an explicit approve or deny action', async () => {
    const onDecision = vi.fn()
    const user = userEvent.setup()
    render(<ApprovalCard turn={turn} busy={false} onDecision={onDecision} />)

    expect(screen.getByText('apply_patch')).toBeVisible()
    expect(screen.getByText('120 字节')).toBeVisible()
    expect(screen.queryByText(/"patch_bytes": 120/)).not.toBeVisible()
    await user.click(screen.getByText('查看完整参数'))
    expect(screen.getByText(/"patch_bytes": 120/)).toBeVisible()
    await user.click(screen.getByRole('button', { name: '批准并执行' }))
    expect(onDecision).toHaveBeenCalledWith('APPROVE')
    expect(screen.getByRole('button', { name: '拒绝' })).toBeDisabled()
  })

  it('locks a decision until a different approval request appears', async () => {
    const onDecision = vi.fn()
    const user = userEvent.setup()
    const { rerender } = render(
      <ApprovalCard turn={turn} busy={false} onDecision={onDecision} />,
    )

    const approve = screen.getByRole('button', { name: '批准并执行' })
    await user.click(approve)

    expect(approve).toBeDisabled()
    await user.click(approve)
    expect(onDecision).toHaveBeenCalledTimes(1)

    const nextTurn: TurnResponse = {
      ...turn,
      version: turn.version + 1,
      pending_approval: {
        ...turn.pending_approval!,
        approval_id: '40000000-0000-4000-8000-000000000002',
        tool_call_id: '50000000-0000-4000-8000-000000000002',
      },
    }
    rerender(<ApprovalCard turn={nextTurn} busy={false} onDecision={onDecision} />)

    expect(screen.getByRole('button', { name: '批准并执行' })).toBeEnabled()
  })
})
