import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'

import { HistoryDrawer } from '../src/features/sessions/HistoryDrawer'

afterEach(cleanup)

describe('HistoryDrawer', () => {
  it('opens from the Chinese trigger and returns focus after Escape', async () => {
    const user = userEvent.setup()
    render(
      <HistoryDrawer currentPath="/sessions/example">
        <p>最近会话内容</p>
      </HistoryDrawer>,
    )

    const trigger = screen.getByRole('button', { name: '历史会话' })
    await user.click(trigger)

    expect(screen.getByRole('dialog', { name: '历史会话' })).toBeVisible()
    expect(screen.getByText('最近会话内容')).toBeVisible()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: '历史会话' })).not.toBeInTheDocument()
    expect(trigger).toHaveFocus()
  })
})
