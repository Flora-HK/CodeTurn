import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from '@tanstack/react-router'
import { ArrowUp, LoaderCircle } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'

import {
  getSession,
  cancelSessionTurn,
  decideSessionApproval,
  listSessionEvents,
  sendSessionMessage,
  setSessionArchived,
} from '../../api/client'
import { ACTIVE_TURN_STATUSES } from '../../api/types'
import { ErrorState, LoadingState } from '../../components/AsyncState'
import { ChatStream } from './ChatStream'
import { EvidencePanel } from './EvidencePanel'
import { ApprovalCard } from './ApprovalCard'
import { SessionIndex } from './SessionIndex'
import { rememberLastSession } from './session-preference'
import { useSessionEventStream } from './useSessionEventStream'

export function SessionPage() {
  const { sessionId } = useParams({ strict: false }) as { sessionId: string }
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState('')
  const sessionQuery = useQuery({
    queryKey: ['session', sessionId],
    queryFn: () => getSession(sessionId),
    refetchInterval: (query) => {
      const turn = query.state.data?.latest_turn
      return turn && ACTIVE_TURN_STATUSES.has(turn.status) ? 1_000 : false
    },
  })
  const historyQuery = useQuery({
    queryKey: ['session-events', sessionId],
    queryFn: () => listSessionEvents(sessionId),
  })
  const stream = useSessionEventStream(sessionQuery.data, historyQuery.data)
  const sendMutation = useMutation({
    mutationFn: (content: string) =>
      sendSessionMessage(sessionId, {
        content,
        expected_session_version: sessionQuery.data?.version ?? 0,
      }),
    onSuccess: async () => {
      setDraft('')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['session-events', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['sessions'] }),
      ])
    },
  })
  const archiveMutation = useMutation({
    mutationFn: () =>
      setSessionArchived(
        sessionId,
        sessionQuery.data?.status !== 'ARCHIVED',
        sessionQuery.data?.version ?? 0,
      ),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['sessions'] }),
      ])
    },
  })
  const approvalMutation = useMutation({
    mutationFn: (decision: 'APPROVE' | 'DENY') => {
      const turn = sessionQuery.data?.latest_turn
      const pending = turn?.pending_approval
      if (!turn || !pending) throw new Error('没有待审批请求')
      return decideSessionApproval(sessionId, pending.approval_id, {
        decision,
        expected_turn_version: turn.version,
        reason: decision === 'APPROVE' ? 'operator approved' : 'operator denied',
      })
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['session-events', sessionId] }),
      ])
    },
  })
  const cancelMutation = useMutation({
    mutationFn: () => {
      const turn = sessionQuery.data?.latest_turn
      if (!turn) throw new Error('没有活动 Turn')
      return cancelSessionTurn(sessionId, turn.id, {
        expected_turn_version: turn.version,
        reason: 'operator_cancelled',
      })
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['session-events', sessionId] }),
      ])
    },
  })

  const lastEventType = stream.events.at(-1)?.type
  useEffect(() => {
    if (lastEventType !== 'TURN_COMPLETED' && lastEventType !== 'TURN_FAILED') return
    void queryClient.invalidateQueries({ queryKey: ['session', sessionId] })
    void queryClient.invalidateQueries({ queryKey: ['sessions'] })
  }, [lastEventType, queryClient, sessionId])

  useEffect(() => {
    if (sessionQuery.data?.status === 'ACTIVE') {
      rememberLastSession(sessionId)
    }
  }, [sessionId, sessionQuery.data?.status])

  if (sessionQuery.isPending) {
    return <LoadingState label="正在恢复会话" />
  }
  if (sessionQuery.isError) {
    return (
      <ErrorState
        message={sessionQuery.error.message}
        onRetry={() => void sessionQuery.refetch()}
      />
    )
  }
  const session = sessionQuery.data

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const content = draft.trim()
    if (!content || session.status === 'ARCHIVED') return
    sendMutation.mutate(content)
  }

  return (
    <div className="grid min-h-[calc(100vh-6.5rem)] gap-4 xl:grid-cols-[18rem_minmax(0,1fr)_19rem]">
      <div className="hidden min-h-0 xl:block">
        <SessionIndex activeSessionId={sessionId} />
      </div>
      <div className="flex min-h-[calc(100vh-6.5rem)] min-w-0 flex-col border border-[#31414b]/80">
        <ChatStream
          session={session}
          events={stream.events}
          streamState={stream.streamState}
        />
        <form onSubmit={submit} className="border-t border-[#31414b]/80 bg-[#111920] p-3 sm:p-4">
          {session.latest_turn?.pending_approval ? (
            <div className="mb-3">
              <ApprovalCard
                turn={session.latest_turn}
                busy={approvalMutation.isPending}
                onDecision={(decision) => approvalMutation.mutate(decision)}
              />
            </div>
          ) : null}
          {session.status === 'ARCHIVED' ? (
            <p className="mb-3 text-xs text-[#e0a15c]">
              会话已归档。重新打开后可继续发送消息。
            </p>
          ) : null}
          <label htmlFor="session-message" className="sr-only">
            发送消息
          </label>
          <div className="flex items-end gap-3 border border-[#40515c] bg-[#0c141a] p-2 focus-within:border-[#52a6a0]">
            <textarea
              id="session-message"
              className="min-h-12 flex-1 resize-none bg-transparent px-2 py-2 text-sm leading-6 text-[#e6ebed] outline-none placeholder:text-[#5f707a]"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
              placeholder="描述目标，Enter 发送，Shift + Enter 换行"
              rows={2}
              disabled={session.status === 'ARCHIVED' || sendMutation.isPending}
            />
            <button
              type="submit"
              className="grid size-11 shrink-0 place-items-center border border-[#52a6a0]/55 bg-[#52a6a0]/15 text-[#9ee7e1] disabled:opacity-40"
              disabled={
                session.status === 'ARCHIVED' || sendMutation.isPending || !draft.trim()
              }
              aria-label="发送消息"
            >
              {sendMutation.isPending ? (
                <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              ) : (
                <ArrowUp className="size-4" aria-hidden="true" />
              )}
            </button>
          </div>
          {sendMutation.isError ? (
            <p className="mt-2 text-xs text-[#f09a89]" role="alert">
              {sendMutation.error.message}
            </p>
          ) : null}
        </form>
      </div>
      <div className="min-h-0 xl:sticky xl:top-[5.25rem] xl:h-[calc(100vh-6.5rem)]">
        <EvidencePanel
          session={session}
          events={stream.events}
          archiving={archiveMutation.isPending}
          onToggleArchive={() => archiveMutation.mutate()}
          canCancel={
            session.latest_turn !== null &&
            ACTIVE_TURN_STATUSES.has(session.latest_turn.status)
          }
          cancelling={cancelMutation.isPending}
          onCancel={() => cancelMutation.mutate()}
        />
      </div>
    </div>
  )
}
