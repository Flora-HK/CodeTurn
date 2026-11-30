import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { SessionResponse } from '../src/api/types'
import { RenameSessionDialog } from '../src/features/sessions/RenameSessionDialog'

afterEach(cleanup)

const session: SessionResponse = {
  id: '10000000-0000-4000-8000-000000000001',
  mode: 'PROJECT',
  title: '旧名称',
  repository_ref: null,
  base_commit: 'a'.repeat(40),
  workspace_state: 'READY',
  status: 'ACTIVE',
  active_turn_id: null,
  session_context_artifact_id: null,
  last_event_sequence: 3,
  version: 2,
  created_at: '2026-11-30T12:00:00Z',
  updated_at: '2026-11-30T12:00:00Z',
}

describe('RenameSessionDialog', () => {
  it('submits a trimmed title', async () => {
    const onRename = vi.fn()
    const user = userEvent.setup()
    render(
      <RenameSessionDialog
        session={session}
        open
        onOpenChange={vi.fn()}
        onRename={onRename}
        busy={false}
        error={null}
      />,
    )

    const input = screen.getByRole('textbox', { name: '会话名称' })
    await user.clear(input)
    await user.type(input, '  修复登录  ')
    await user.click(screen.getByRole('button', { name: '保存名称' }))

    expect(onRename).toHaveBeenCalledWith('修复登录')
  })

  it('shows a version conflict beside the form', () => {
    render(
      <RenameSessionDialog
        session={session}
        open
        onOpenChange={vi.fn()}
        onRename={vi.fn()}
        busy={false}
        error="会话已更新，请刷新后重试"
      />,
    )

    expect(
      screen.getByText('会话已更新，请刷新后重试'),
    ).toBeVisible()
  })
})
