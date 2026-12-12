import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from '@tanstack/react-router'
import { LoaderCircle, Send } from 'lucide-react'
import { type FormEvent, useEffect, useRef, useState } from 'react'

import {
  getSession,
  cancelSessionTurn,
  decideSessionApproval,
  listSessionEvents,
  renameSession,
  sendSessionMessage,
  setSessionArchived,
} from '../../api/client'
import {
  ACTIVE_TURN_STATUSES,
  type SessionDetailResponse,
} from '../../api/types'
import { ErrorState, LoadingState } from '../../components/AsyncState'
import { ChatStream } from './ChatStream'
import { ApprovalCard } from './ApprovalCard'
import { EvidenceDrawer } from './EvidenceDrawer'
import { RenameSessionDialog } from './RenameSessionDialog'
import { SessionHeader } from './SessionHeader'
import { rememberLastSession } from './session-preference'
import { useSessionEventStream } from './useSessionEventStream'

export function SessionPage() {
  const { sessionId } = useParams({ strict: false }) as { sessionId: string }
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState('')
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const [renameOpen, setRenameOpen] = useState(false)
  const evidenceTriggerRef = useRef<HTMLButtonElement>(null)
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
      const pending = sessionQuery.data?.latest_turn?.pending_approval
      if (pending) {
        queryClient.setQueryData<SessionDetailResponse>(
          ['session', sessionId],
          (current) => {
            if (
              !current?.latest_turn ||
              current.latest_turn.pending_approval?.approval_id !==
                pending.approval_id
            ) {
              return current
            }
            return {
              ...current,
              latest_turn: {
                ...current.latest_turn,
                status: 'RUNNING',
                pending_approval: null,
              },
            }
          },
        )
      }
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session-events', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['sessions'] }),
      ])
    },
  })
  const cancelMutation = useMutation({
    mutationFn: () => {
      const turn = sessionQuery.data?.latest_turn
      if (!turn) throw new Error('没有活动轮次')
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
  const renameMutation = useMutation({
    mutationFn: (title: string) =>
      renameSession(sessionId, {
        title,
        expected_session_version: sessionQuery.data?.version ?? 0,
      }),
    onSuccess: async () => {
      setRenameOpen(false)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['session', sessionId] }),
        queryClient.invalidateQueries({ queryKey: ['sessions'] }),
      ])
    },
  })

  const lastEventType = stream.events.at(-1)?.type
  useEffect(() => {
    if (lastEventType === 'SESSION_TITLE_UPDATED') {
      void queryClient.invalidateQueries({ queryKey: ['session', sessionId] })
      void queryClient.invalidateQueries({ queryKey: ['sessions'] })
      return
    }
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
    <div className="flex h-full min-h-0 min-[1280px]:grid min-[1280px]:grid-cols-[minmax(0,1fr)_auto]">
      <section className="surface-glow flex min-h-0 min-w-0 flex-1 flex-col">
        <SessionHeader
          session={session}
          streamState={stream.streamState}
          evidenceTriggerRef={evidenceTriggerRef}
          evidenceOpen={evidenceOpen}
          onOpenEvidence={() => setEvidenceOpen(true)}
          onRename={() => setRenameOpen(true)}
        />
        <ChatStream session={session} events={stream.events} />
        <form
          onSubmit={submit}
          className="border-t border-line bg-canvas p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:p-4"
        >
          <div className="mx-auto w-full max-w-3xl">
          {session.latest_turn?.pending_approval ? (
            <div className="mb-3">
              <ApprovalCard
                turn={session.latest_turn}
                busy={approvalMutation.isPending}
                decisionFailed={approvalMutation.isError}
                onDecision={(decision) => approvalMutation.mutate(decision)}
              />
            </div>
          ) : null}
          {session.status === 'ARCHIVED' ? (
            <p className="mb-3 text-xs text-warning-ui">
              会话已归档。重新打开后可继续发送消息。
            </p>
          ) : null}
          <label htmlFor="session-message" className="sr-only">
            发送消息
          </label>
          <div className="composer-box flex items-end gap-2 rounded-2xl border border-line bg-panel p-2">
            <textarea
              id="session-message"
              className="min-h-11 flex-1 resize-none bg-transparent px-2 py-2 text-sm leading-6 text-ink outline-none placeholder:text-ink-muted"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === 'Enter' &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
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
              className="composer-send"
              disabled={
                session.status === 'ARCHIVED' || sendMutation.isPending || !draft.trim()
              }
              aria-label="发送消息"
            >
              {sendMutation.isPending ? (
                <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              ) : (
                <Send className="size-4" aria-hidden="true" />
              )}
            </button>
          </div>
          {sendMutation.isError ? (
            <p className="mt-2 text-xs text-danger-ui" role="alert">
              {sendMutation.error.message}
            </p>
          ) : null}
          </div>
        </form>
      </section>
      <EvidenceDrawer
        open={evidenceOpen}
        onOpenChange={setEvidenceOpen}
        triggerRef={evidenceTriggerRef}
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
      {renameOpen ? (
        <RenameSessionDialog
          key={`${session.id}:${session.version}:${renameOpen}`}
          session={session}
          open={renameOpen}
          onOpenChange={(open) => {
            setRenameOpen(open)
            if (!open) renameMutation.reset()
          }}
          onRename={(title) => renameMutation.mutate(title)}
          busy={renameMutation.isPending}
          error={
            renameMutation.isError
              ? (renameMutation.error as { status?: number }).status === 409
                ? '会话已更新，请刷新后重试'
                : renameMutation.error.message
              : null
          }
        />
      ) : null}
    </div>
  )
}
