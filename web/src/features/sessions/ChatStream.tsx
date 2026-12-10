import { MessageSquareText } from 'lucide-react'
import { useMemo } from 'react'

import type {
  EventResponse,
  MessageResponse,
  SessionDetailResponse,
} from '../../api/types'
import { formatDateTime, formatRelativeTime } from '../../lib/format'
import { MarkdownContent } from './MarkdownContent'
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
        <UserMessage key={message.message_id} message={message} />
      ))}
      <TurnActivitySummary events={turn.events} sessionId={sessionId} />
      {assistantMessages.length > 0 ? (
        <AssistantBlock messages={assistantMessages} />
      ) : null}
    </li>
  )
}

function UserMessage({ message }: { message: MessageResponse }) {
  return (
    <article className="msg-enter group grid justify-items-end gap-1">
      <div className="w-fit max-w-[88%] rounded-2xl rounded-br-md border border-accent2-ui-line bg-accent2-ui-soft px-4 py-2.5">
        <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink">
          {message.content}
        </p>
      </div>
      <time
        className="text-[11px] text-ink-muted opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100"
        dateTime={message.created_at}
        title={formatDateTime(message.created_at)}
      >
        {formatRelativeTime(message.created_at)}
      </time>
    </article>
  )
}

function AssistantBlock({ messages }: { messages: MessageResponse[] }) {
  const latest = messages.at(-1)
  return (
    <article className="msg-enter group grid grid-cols-[28px_minmax(0,1fr)] gap-3">
      <span className="avatar" aria-hidden="true">
        CT
      </span>
      <div className="min-w-0">
        <p className="text-xs font-medium text-ink-muted">CodeTurn</p>
        {messages.map((message) => (
          <MarkdownContent
            key={message.message_id}
            content={message.content}
          />
        ))}
        {latest ? (
          <time
            className="mt-1 block text-[11px] text-ink-muted opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100"
            dateTime={latest.created_at}
            title={formatDateTime(latest.created_at)}
          >
            {formatRelativeTime(latest.created_at)}
          </time>
        ) : null}
      </div>
    </article>
  )
}
