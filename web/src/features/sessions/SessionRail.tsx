import { Link } from '@tanstack/react-router'
import { Activity, Plus } from 'lucide-react'

import { ThemeToggle } from '../../theme/ThemeToggle'
import { OperatorTokenDialog } from '../auth/OperatorTokenDialog'
import { SessionIndex } from './SessionIndex'

export function SessionRail({
  activeSessionId,
}: {
  activeSessionId?: string
}) {
  return (
    <div className="flex h-full min-h-0 flex-col bg-rail">
      <div className="flex min-h-16 items-center px-4">
        <Link
          to="/"
          className="flex min-w-0 items-center gap-3 rounded-lg"
          aria-label="CodeTurn 首页"
        >
          <span
            className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent-ui-soft font-mono text-xs font-semibold text-accent-ui"
            aria-hidden="true"
          >
            CT
          </span>
          <span className="min-w-0">
            <span className="block text-sm font-semibold text-ink">CodeTurn</span>
            <span className="block text-xs text-ink-muted">会话工作台</span>
          </span>
        </Link>
      </div>

      <div className="px-3 pb-3">
        <Link to="/sessions" className="ui-button w-full">
          <Plus className="size-4" aria-hidden="true" />
          新聊天
        </Link>
        <Link
          to="/observability"
          className="ui-button-secondary mt-2 w-full justify-start"
        >
          <Activity className="size-4" aria-hidden="true" />
          运行观测
        </Link>
      </div>

      <SessionIndex activeSessionId={activeSessionId} />

      <div className="space-y-2 border-t border-line p-3">
        <ThemeToggle />
        <OperatorTokenDialog />
      </div>
    </div>
  )
}
