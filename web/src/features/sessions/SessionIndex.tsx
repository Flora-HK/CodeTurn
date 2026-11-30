import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Archive, Bot, LoaderCircle, MessageSquare } from 'lucide-react'
import { useMemo, useState } from 'react'

import { listSessions } from '../../api/client'
import type { SessionStatus } from '../../api/types'
import { formatDateTime } from '../../lib/format'

export function SessionIndex({
  activeSessionId,
}: {
  activeSessionId?: string
}) {
  const [view, setView] = useState<Extract<SessionStatus, 'ACTIVE' | 'ARCHIVED'>>(
    'ACTIVE',
  )
  const query = useQuery({
    queryKey: ['sessions'],
    queryFn: listSessions,
    refetchInterval: 5_000,
  })

  const visible = useMemo(
    () =>
      [...(query.data ?? [])]
        .filter((session) => session.status === view)
        .sort((left, right) => right.updated_at.localeCompare(left.updated_at)),
    [query.data, view],
  )

  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-label="最近会话">
      <div className="flex items-center justify-between px-4 py-2">
        <h2 className="text-xs font-semibold text-ink">最近会话</h2>
        <span className="text-xs text-ink-muted">{visible.length}</span>
      </div>

      <div
        className="mx-3 grid grid-cols-2 rounded-lg bg-panel-muted p-1"
        aria-label="会话视图"
      >
        {(['ACTIVE', 'ARCHIVED'] as const).map((value) => (
          <button
            key={value}
            type="button"
            className="segmented-button"
            aria-pressed={view === value}
            onClick={() => setView(value)}
          >
            {value === 'ACTIVE' ? '活跃' : '归档'}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {query.isPending ? (
          <p
            className="flex min-h-16 items-center justify-center gap-2 px-3 text-xs text-ink-muted"
            role="status"
          >
            <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
            正在读取会话
          </p>
        ) : null}

        {query.isError ? (
          <div className="px-2 py-3 text-xs" role="alert">
            <p className="text-danger-ui">{query.error.message}</p>
            <button
              type="button"
              className="ui-button-secondary ui-button-small mt-2 w-full"
              onClick={() => void query.refetch()}
            >
              重试
            </button>
          </div>
        ) : null}

        {!query.isPending && !query.isError && visible.length === 0 ? (
          <div className="px-3 py-6 text-center">
            <p className="text-xs font-medium text-ink">
              {view === 'ARCHIVED' ? '没有归档会话' : '还没有会话'}
            </p>
            <p className="mt-1 text-xs leading-5 text-ink-muted">
              {view === 'ARCHIVED'
                ? '归档的会话会显示在这里。'
                : '创建任务后，会话会显示在这里。'}
            </p>
            {view === 'ACTIVE' ? (
              <Link
                to="/sessions"
                className="ui-button-secondary ui-button-small mt-3 w-full"
              >
                新建任务
              </Link>
            ) : null}
          </div>
        ) : null}

        <ol className="space-y-1">
          {visible.map((session) => {
            const selected = session.id === activeSessionId
            return (
              <li key={session.id}>
                <Link
                  to="/sessions/$sessionId"
                  params={{ sessionId: session.id }}
                  className={`block min-h-16 rounded-lg px-3 py-2.5 transition-colors ${
                    selected
                      ? 'bg-panel-muted text-ink'
                      : 'text-ink hover:bg-panel'
                  }`}
                  aria-current={selected ? 'page' : undefined}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">
                        {session.title}
                      </p>
                      <p className="mt-1 flex min-w-0 items-center gap-1.5 text-xs text-ink-muted">
                        {session.mode === 'CHAT' ? (
                          <MessageSquare
                            className="size-3.5 shrink-0"
                            aria-hidden="true"
                          />
                        ) : (
                          <Bot
                            className="size-3.5 shrink-0"
                            aria-hidden="true"
                          />
                        )}
                        <span className="truncate">
                          {session.mode === 'CHAT'
                            ? '普通会话'
                            : session.repository_ref}
                        </span>
                      </p>
                    </div>
                    {session.status === 'ARCHIVED' ? (
                      <Archive
                        className="mt-0.5 size-3.5 shrink-0 text-ink-muted"
                        aria-label="已归档"
                      />
                    ) : null}
                  </div>
                  <time
                    className="mt-1.5 block text-xs text-ink-muted"
                    dateTime={session.updated_at}
                  >
                    {formatDateTime(session.updated_at)}
                  </time>
                </Link>
              </li>
            )
          })}
        </ol>
      </div>
    </section>
  )
}
