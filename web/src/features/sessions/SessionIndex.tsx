import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Archive, Bot, MessageSquare, Plus } from 'lucide-react'
import { useMemo, useState } from 'react'

import { listSessions } from '../../api/client'
import { EmptyState, ErrorState, LoadingState } from '../../components/AsyncState'
import { formatDateTime, shortId } from '../../lib/format'

export function SessionIndex({ activeSessionId }: { activeSessionId?: string }) {
  const [view, setView] = useState<'ACTIVE' | 'ARCHIVED' | 'ALL'>('ACTIVE')
  const query = useQuery({
    queryKey: ['sessions'],
    queryFn: listSessions,
    refetchInterval: 5_000,
  })
  const visible = useMemo(
    () =>
      (query.data ?? []).filter(
        (session) => view === 'ALL' || session.status === view,
      ),
    [query.data, view],
  )

  return (
    <aside className="flex min-h-0 flex-col border border-[#31414b]/80 bg-[#111920]/92">
      <div className="flex items-center justify-between border-b border-[#31414b]/75 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-[#dfe5e7]">会话</h2>
          <p className="mt-0.5 text-[11px] text-[#70818c]">同一仓库，连续演进</p>
        </div>
        <Link
          to="/sessions"
          className="grid size-9 place-items-center border border-[#40515c] text-[#aab7bf] transition hover:border-[#52a6a0]/70 hover:text-[#80cbc5]"
          aria-label="新建会话"
        >
          <Plus className="size-4" aria-hidden="true" />
        </Link>
      </div>
      <div className="flex border-b border-[#31414b]/70 px-3 py-2" aria-label="会话视图">
        {(['ACTIVE', 'ARCHIVED', 'ALL'] as const).map((value) => (
          <button
            key={value}
            type="button"
            className={`min-h-8 flex-1 text-[10px] ${
              view === value
                ? 'bg-[#52a6a0]/12 text-[#a6e2de]'
                : 'text-[#93a6af] hover:text-[#dfe5e7]'
            }`}
            aria-pressed={view === value}
            onClick={() => setView(value)}
          >
            {value === 'ACTIVE' ? '活跃' : value === 'ARCHIVED' ? '归档' : '全部'}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {query.isPending ? <LoadingState label="正在读取会话" /> : null}
        {query.isError ? (
          <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
        ) : null}
        {!query.isPending && !query.isError && visible.length === 0 ? (
          <EmptyState
            title={view === 'ARCHIVED' ? '没有归档会话' : '还没有会话'}
            detail="创建一个会话，开始第一轮执行。"
          />
        ) : null}
        {visible.map((session) => {
          const selected = session.id === activeSessionId
          return (
            <Link
              key={session.id}
              to="/sessions/$sessionId"
              params={{ sessionId: session.id }}
              className={`block border-b border-[#26333c]/80 px-4 py-3.5 transition ${
                selected
                  ? 'bg-[#183039] shadow-[inset_2px_0_0_#52a6a0]'
                  : 'hover:bg-[#162028]'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-[#dce3e5]">{session.title}</p>
                  <p className="mt-1 flex items-center gap-1.5 text-[11px] text-[#a0b2ba]">
                    {session.mode === 'CHAT' ? (
                      <MessageSquare className="size-3" aria-hidden="true" />
                    ) : (
                      <Bot className="size-3" aria-hidden="true" />
                    )}
                    {session.mode === 'CHAT' ? '普通会话' : session.repository_ref}
                  </p>
                </div>
                {session.status === 'ARCHIVED' ? (
                  <Archive className="mt-0.5 size-3.5 text-[#63747f]" aria-hidden="true" />
                ) : null}
              </div>
              <div className="mt-2 flex items-center justify-between text-[10px] text-[#93a6af]">
                <span className="font-mono">{shortId(session.id)}</span>
                <span>{formatDateTime(session.updated_at)}</span>
              </div>
            </Link>
          )
        })}
      </div>
    </aside>
  )
}
