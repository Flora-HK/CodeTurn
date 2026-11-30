import { MessageSquareText } from 'lucide-react'
import { useMemo } from 'react'

import type {
  EventResponse,
  MessageResponse,
  SessionDetailResponse,
} from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { groupConversation, type ConversationTurn } from './session-turns'
import { TurnActivitySummary } from './TurnActivitySummary'

export function ChatStream({
  session,
  events,
}: {
  session: SessionDetailResponse
  events: EventResponse[]
}) {
  const { turns, orphanEvents } = useMemo(
    () => groupConversation(session.messages, events),
    [events, session.messages],
  )

  if (turns.length === 0 && orphanEvents.length === 0) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto px-6 py-10">
        <div className="max-w-md text-center">
          <MessageSquareText
            className="mx-auto size-6 text-ink-muted"
            aria-hidden="true"
          />
          <h2 className="mt-3 text-base font-semibold">还没有消息</h2>
          <p className="mt-1 text-sm leading-6 text-ink-muted">
            在下方描述目标。每一轮执行都会保留对话、工具调用和检查证据。
          </p>
        </div>
      </section>
    )
  }

  return (
    <section
      className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6"
      aria-label="会话对话"
    >
      <ol className="mx-auto w-full max-w-3xl space-y-8">
        {turns.map((turn) => (
          <TurnBlock key={turn.turnId} turn={turn} sessionId={session.id} />
        ))}
        {orphanEvents.length > 0 ? (
          <li>
            <p className="mb-1 text-xs font-medium text-ink-muted">会话事件</p>
            <TurnActivitySummary events={orphanEvents} sessionId={session.id} />
          </li>
        ) : null}
      </ol>
    </section>
  )
}

function TurnBlock({
  turn,
  sessionId,
}: {
  turn: ConversationTurn
  sessionId: string
}) {
  const userMessages = turn.messages.filter(
    (message) => message.role === 'USER',
  )
  const assistantMessages = turn.messages.filter(
    (message) => message.role === 'ASSISTANT',
  )

  return (
    <li className="space-y-3">
      {userMessages.map((message) => (
        <MessageBubble key={message.message_id} message={message} />
      ))}
      <TurnActivitySummary events={turn.events} sessionId={sessionId} />
      {assistantMessages.map((message) => (
        <MessageBubble key={message.message_id} message={message} />
      ))}
    </li>
  )
}

function MessageBubble({ message }: { message: MessageResponse }) {
  const user = message.role === 'USER'

  return (
    <article
      className={
        user
          ? 'ml-auto w-fit max-w-[88%] rounded-xl bg-panel-muted px-4 py-3'
          : 'max-w-[92%] py-1'
      }
    >
      <div className="mb-1.5 flex items-center justify-between gap-4">
        <span className="text-xs font-medium text-ink-muted">
          {user ? '你' : 'CodeTurn'}
        </span>
        <time
          className="text-[11px] text-ink-muted"
          dateTime={message.created_at}
        >
          {formatDateTime(message.created_at)}
        </time>
      </div>
      <div
        className={`whitespace-pre-wrap break-words text-sm leading-6 ${
          user ? 'text-ink' : 'text-ink'
        }`}
      >
        {message.content}
      </div>
    </article>
  )
}
