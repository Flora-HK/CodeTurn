import { PanelRight, Pencil } from 'lucide-react'
import type { RefObject } from 'react'

import type { SessionDetailResponse } from '../../api/types'
import { StatusBadge } from '../../components/StatusBadge'
import type { StreamState } from '../../api/sse'
import { turnStatusLabel } from '../../lib/format'

export function SessionHeader({
  session,
  streamState,
  evidenceTriggerRef,
  evidenceOpen = false,
  onOpenEvidence,
  onRename,
}: {
  session: SessionDetailResponse
  streamState: StreamState
  evidenceTriggerRef?: RefObject<HTMLButtonElement | null>
  evidenceOpen?: boolean
  onOpenEvidence?: () => void
  onRename?: () => void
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
            '历史会话'
          ) : (
            <span className={session.repository_ref ? 'font-mono' : ''}>
              {session.repository_ref ?? '默认工作区'}
            </span>
          )}
          {session.latest_turn ? (
            <span className="md:hidden">
              {' '}
              · {turnStatusLabel(session.latest_turn.status)}
            </span>
          ) : null}
        </p>
      </div>

      {session.latest_turn ? (
        <span className="hidden md:inline-flex">
          <StatusBadge status={session.latest_turn.status} />
        </span>
      ) : null}

      <span
        className="inline-flex shrink-0 items-center gap-1.5 text-xs text-ink-muted"
        role="status"
      >
        <span
          className={`size-1.5 rounded-full ${
            streamState === 'live'
              ? 'bg-success-ui'
              : 'bg-warning-ui'
          }`}
          aria-hidden="true"
        />
        <span>{streamLabel}</span>
      </span>

      {onRename ? (
        <button
          type="button"
          className="icon-button shrink-0"
          aria-label="重命名会话"
          title="重命名会话"
          onClick={onRename}
        >
          <Pencil className="size-4" aria-hidden="true" />
        </button>
      ) : null}

      {onOpenEvidence ? (
        <button
          ref={evidenceTriggerRef}
          type="button"
          className="ui-button-secondary ui-button-small min-w-11 shrink-0"
          aria-label="执行记录"
          title="执行记录"
          aria-expanded={evidenceOpen}
          aria-haspopup="dialog"
          onClick={onOpenEvidence}
        >
          <PanelRight className="size-4" aria-hidden="true" />
          <span className="hidden min-[380px]:inline">执行记录</span>
        </button>
      ) : null}
    </header>
  )
}
