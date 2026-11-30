import { useQuery } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { LoaderCircle } from 'lucide-react'
import { useEffect, useRef } from 'react'

import { listSessions } from '../../api/client'
import {
  LAST_SESSION_STORAGE_KEY,
  pickRestorableSession,
} from './session-preference'

export function SessionEntryPage() {
  const navigate = useNavigate()
  const redirected = useRef(false)
  const query = useQuery({
    queryKey: ['sessions'],
    queryFn: listSessions,
  })

  useEffect(() => {
    if (!query.data || redirected.current) return
    redirected.current = true
    const destination = pickRestorableSession(
      window.localStorage.getItem(LAST_SESSION_STORAGE_KEY),
      query.data,
    )

    void navigate({
      to: destination ? '/sessions/$sessionId' : '/sessions',
      ...(destination ? { params: { sessionId: destination.id } } : {}),
      replace: true,
    })
  }, [navigate, query.data])

  if (query.isError) {
    return (
      <div className="flex min-h-64 flex-col items-center justify-center gap-3 px-6 text-center">
        <h1 className="text-base font-semibold">无法恢复会话</h1>
        <p className="max-w-md text-sm leading-6 text-ink-muted" role="alert">
          {query.error.message}
        </p>
        <button
          type="button"
          className="ui-button-secondary"
          onClick={() => void query.refetch()}
        >
          重新加载
        </button>
      </div>
    )
  }

  return (
    <div
      className="flex min-h-64 items-center justify-center gap-2 text-sm text-ink-muted"
      role="status"
    >
      <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
      正在恢复最近会话
    </div>
  )
}
