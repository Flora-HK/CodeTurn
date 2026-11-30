import { PanelRight } from 'lucide-react'
import type { RefObject } from 'react'

import type { SessionDetailResponse } from '../../api/types'
import { StatusBadge } from '../../components/StatusBadge'
import type { StreamState } from '../../api/sse'

export function SessionHeader({
  session,
  streamState,
  evidenceTriggerRef,
  evidenceOpen = false,
  onOpenEvidence,
}: {
  session: SessionDetailResponse
  streamState: StreamState
  evidenceTriggerRef?: RefObject<HTMLButtonElement | null>
  evidenceOpen?: boolean
  onOpenEvidence?: () => void
}) {
  const streamLabel =
    streamState === 'live'
      ? '实时连接'
      : streamState === 'reconnecting'
        ? '正在重连'
        : '正在连接'

  return (
    <header className="flex min-h-16 items-center gap-3 border-b border-line px-4">
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-sm font-semibold">{session.title}</h1>
        <p className="mt-0.5 truncate text-xs text-ink-muted">
          {session.mode === 'CHAT' ? (
            '普通会话'
          ) : (
            <span className="font-mono">{session.repository_ref}</span>
          )}
        </p>
      </div>

      {session.latest_turn ? (
        <StatusBadge status={session.latest_turn.status} />
      ) : null}

      <span className="hidden items-center gap-1.5 text-xs text-ink-muted sm:inline-flex">
        <span
          className={`size-1.5 rounded-full ${
            streamState === 'live'
              ? 'bg-success-ui'
              : 'bg-warning-ui'
          }`}
          aria-hidden="true"
        />
        {streamLabel}
      </span>

      {onOpenEvidence ? (
        <button
          ref={evidenceTriggerRef}
          type="button"
          className="ui-button-secondary ui-button-small shrink-0"
          aria-expanded={evidenceOpen}
          aria-haspopup="dialog"
          onClick={onOpenEvidence}
        >
          <PanelRight className="size-4" aria-hidden="true" />
          执行记录
        </button>
      ) : null}
    </header>
  )
}
