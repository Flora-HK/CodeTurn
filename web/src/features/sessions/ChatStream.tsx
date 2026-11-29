import { Bot, Check, GitBranch, LoaderCircle, Radio, Sparkles, UserRound } from 'lucide-react'
import { useMemo } from 'react'

import type { EventResponse, MessageResponse, SessionDetailResponse } from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { CompactionNode } from './CompactionNode'

type StreamItem =
  | { kind: 'message'; sequence: number; message: MessageResponse }
  | { kind: 'event'; sequence: number; event: EventResponse }

const VISIBLE_EVENTS = new Set([
  'TURN_STARTED',
  'MODEL_REQUESTED',
  'MODEL_RESPONDED',
  'DECISION_RECORDED',
  'DECISION_REJECTED',
  'TOOL_STARTED',
  'TOOL_FINISHED',
  'TOOL_FAILED',
  'OBSERVATION_RECORDED',
  'CONTEXT_COMPACTION_STARTED',
  'CONTEXT_COMPACTED',
  'TURN_COMPLETED',
  'TURN_FAILED',
  'TURN_CANCELLED',
])

export function ChatStream({
  session,
  events,
  streamState,
}: {
  session: SessionDetailResponse
  events: EventResponse[]
  streamState: 'connecting' | 'live' | 'reconnecting'
}) {
  const items = useMemo(() => {
    const projected: StreamItem[] = session.messages.map((message) => ({
      kind: 'message',
      sequence: message.event_sequence,
      message,
    }))
    for (const event of events) {
      if (VISIBLE_EVENTS.has(event.type)) {
        projected.push({ kind: 'event', sequence: event.sequence, event })
      }
    }
    return projected.sort((left, right) => left.sequence - right.sequence)
  }, [events, session.messages])

  return (
    <section className="flex min-h-0 flex-1 flex-col bg-[#0f171d]/90">
      <div className="flex items-center justify-between border-b border-[#31414b]/75 px-5 py-3">
        <div>
          <h1 className="text-base font-semibold text-[#ece7db]">{session.title}</h1>
          <p className="mt-0.5 text-xs text-[#70818c]">
            {session.mode === 'CHAT' ? '普通会话' : session.repository_ref}
          </p>
        </div>
        <StreamIndicator state={streamState} />
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-6">
        {items.length === 0 ? (
          <div className="mx-auto flex min-h-72 max-w-xl flex-col items-center justify-center text-center">
            <Sparkles className="size-7 text-[#80cbc5]" aria-hidden="true" />
            <h2 className="mt-4 text-lg font-semibold text-[#dce3e5]">这条会话还没有消息</h2>
            <p className="mt-2 max-w-sm text-sm leading-6 text-[#788892]">
              在下方描述目标。每一轮都会形成独立 Turn，模型决策和工具证据会沿执行脊线记录。
            </p>
          </div>
        ) : (
          <ol className="relative mx-auto max-w-4xl space-y-5 before:absolute before:bottom-2 before:left-[1.15rem] before:top-2 before:w-px before:bg-[#31414b] sm:before:left-[1.4rem]">
            {items.map((item) =>
              item.kind === 'message' ? (
                <MessageNode key={`message-${item.message.message_id}`} message={item.message} />
              ) : item.event.type === 'CONTEXT_COMPACTED' ? (
                <CompactionNode
                  key={`event-${item.event.event_id}`}
                  event={item.event}
                  sessionId={session.id}
                />
              ) : (
                <EventNode key={`event-${item.event.event_id}`} event={item.event} />
              ),
            )}
          </ol>
        )}
      </div>
    </section>
  )
}

function MessageNode({ message }: { message: MessageResponse }) {
  const user = message.role === 'USER'
  return (
    <li className="relative grid grid-cols-[2.3rem_minmax(0,1fr)] gap-3 sm:grid-cols-[2.8rem_minmax(0,1fr)] sm:gap-4">
      <span
        className={`relative z-10 grid size-9 place-items-center border sm:size-11 ${
          user
            ? 'border-[#8a9aa5]/45 bg-[#1d2a32] text-[#b8c4ca]'
            : 'border-[#52a6a0]/55 bg-[#102a2b] text-[#80cbc5]'
        }`}
      >
        {user ? <UserRound className="size-4" /> : <Bot className="size-4" />}
      </span>
      <article className={user ? 'border border-[#3b4c57] bg-[#151f26] p-4' : 'border border-[#35665f]/45 bg-[#10201f] p-4'}>
        <div className="mb-2 flex items-center justify-between gap-4">
          <span className="text-xs font-medium text-[#aab7bf]">
            {user ? '你' : 'CodeTurn'}
          </span>
          <time className="text-[10px] text-[#93a6af]" dateTime={message.created_at}>
            {formatDateTime(message.created_at)}
          </time>
        </div>
        <div className="whitespace-pre-wrap text-[14px] leading-7 text-[#dfe5e7]">
          {message.content}
        </div>
      </article>
    </li>
  )
}

function EventNode({ event }: { event: EventResponse }) {
  const view = eventView(event)
  const Icon = view.icon
  return (
    <li className="relative grid grid-cols-[2.3rem_minmax(0,1fr)] gap-3 sm:grid-cols-[2.8rem_minmax(0,1fr)] sm:gap-4">
      <span className="relative z-10 grid size-9 place-items-center border border-[#31414b] bg-[#0f171d] text-[#70818c] sm:size-11">
        <Icon className={`size-3.5 ${event.type === 'MODEL_REQUESTED' ? 'animate-pulse' : ''}`} />
      </span>
      <div className="flex min-h-9 items-center gap-3 border-l border-[#31414b]/0 py-1 text-xs text-[#84949e]">
        <span className="font-medium text-[#aab7bf]">{view.title}</span>
        <span className="min-w-0 truncate">{view.detail}</span>
        <span className="ml-auto shrink-0 font-mono text-[10px] text-[#566670]">
          #{event.sequence}
        </span>
      </div>
    </li>
  )
}

function eventView(event: EventResponse) {
  const payload = event.payload
  switch (event.type) {
    case 'TURN_STARTED':
      return { icon: LoaderCircle, title: '开始执行', detail: '新的 Turn 已取得运行权' }
    case 'MODEL_REQUESTED':
      return { icon: Radio, title: '请求模型', detail: String(payload.model ?? '模型决策') }
    case 'MODEL_RESPONDED':
      return {
        icon: Check,
        title: '模型已响应',
        detail: `${String(payload.input_tokens ?? 0)} 输入 / ${String(payload.output_tokens ?? 0)} 输出 token`,
      }
    case 'DECISION_RECORDED':
      return { icon: GitBranch, title: '决策已记录', detail: String(payload.decision_type ?? '') }
    case 'DECISION_REJECTED':
      return { icon: GitBranch, title: '决策被拒绝', detail: String(payload.message ?? '') }
    case 'TOOL_STARTED':
      return {
        icon: Radio,
        title: `调用 ${String(payload.tool_name ?? 'tool')}`,
        detail: '已通过注册与参数校验',
      }
    case 'TOOL_FINISHED': {
      const observation =
        payload.observation && typeof payload.observation === 'object'
          ? (payload.observation as Record<string, unknown>)
          : {}
      return {
        icon: Check,
        title: `${String(payload.tool_name ?? 'tool')} 已完成`,
        detail: String(observation.summary ?? ''),
      }
    }
    case 'TOOL_FAILED':
      return {
        icon: GitBranch,
        title: `${String(payload.tool_name ?? 'tool')} 失败`,
        detail: String(payload.error_code ?? ''),
      }
    case 'TURN_COMPLETED':
      return { icon: Check, title: 'Turn 完成', detail: String(payload.summary ?? '') }
    case 'TURN_FAILED':
      return { icon: GitBranch, title: 'Turn 失败', detail: String(payload.error_code ?? '') }
    case 'TURN_CANCELLED':
      return { icon: GitBranch, title: 'Turn 已停止', detail: String(payload.reason ?? '') }
    default:
      return { icon: GitBranch, title: event.type, detail: '' }
  }
}

function StreamIndicator({ state }: { state: 'connecting' | 'live' | 'reconnecting' }) {
  const label = state === 'live' ? '实时连接' : state === 'reconnecting' ? '正在重连' : '正在连接'
  return (
    <span className="inline-flex items-center gap-2 border border-[#31414b] px-2.5 py-1 text-[11px] text-[#84949e]">
      <span
        className={`size-1.5 ${state === 'live' ? 'bg-[#80cbc5]' : 'bg-[#e0a15c]'}`}
      />
      {label}
    </span>
  )
}
