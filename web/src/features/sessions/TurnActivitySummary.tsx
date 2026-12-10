import { ChevronRight } from 'lucide-react'
import { useId, useState } from 'react'

import type { EventResponse } from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { CompactionNode } from './CompactionNode'
import { summarizeTurn } from './session-turns'

const EVENT_LABELS: Record<string, string> = {
  TURN_STARTED: '开始执行',
  MODEL_REQUESTED: '请求模型',
  MODEL_RESPONDED: '模型已响应',
  DECISION_RECORDED: '记录决策',
  DECISION_REJECTED: '决策被拒绝',
  TOOL_STARTED: '开始调用工具',
  TOOL_FINISHED: '工具调用完成',
  TOOL_FAILED: '工具调用失败',
  OBSERVATION_RECORDED: '记录执行结果',
  CONTEXT_COMPACTION_STARTED: '开始压缩上下文',
  CONTEXT_COMPACTED: '上下文已压缩',
  TURN_COMPLETED: '本轮完成',
  TURN_FAILED: '本轮失败',
  TURN_CANCELLED: '本轮已停止',
}

export function TurnActivitySummary({
  events,
  sessionId,
}: {
  events: EventResponse[]
  sessionId: string
}) {
  const [expanded, setExpanded] = useState(false)
  const detailsId = useId()
  const summary = summarizeTurn(events)

  if (events.length === 0) return null

  return (
    <div className="py-1">
      <button
        type="button"
        className="flex min-h-ctl w-full items-center gap-2 rounded-lg px-2 text-left text-xs text-ink-muted transition-colors hover:bg-panel-muted hover:text-ink"
        aria-expanded={expanded}
        aria-controls={detailsId}
        aria-label={`${expanded ? '收起' : '展开'}执行摘要：${summary.text}`}
        onClick={() => setExpanded((value) => !value)}
      >
        <ChevronRight
          className={`size-3.5 shrink-0 transition-transform duration-150 ${
            expanded ? 'rotate-90' : ''
          }`}
          aria-hidden="true"
        />
        <span className="min-w-0 truncate">{summary.text}</span>
      </button>

      {expanded ? (
        <ol
          id={detailsId}
          className="mt-2 space-y-1 rounded-lg bg-panel-muted p-2"
          aria-label="本轮原始事件"
        >
          {events.map((event) => (
            <li
              key={event.event_id}
              className="rounded-md px-2 py-1.5 text-xs"
            >
              {event.type === 'CONTEXT_COMPACTED' ? (
                <CompactionNode event={event} sessionId={sessionId} />
              ) : (
                <>
                  <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="font-medium text-ink">
                      {EVENT_LABELS[event.type] ?? event.type}
                    </span>
                    <span className="font-mono text-[11px] text-ink-muted">
                      {event.type}
                    </span>
                    <span className="ml-auto font-mono text-[11px] text-ink-muted">
                      #{event.sequence}
                    </span>
                  </div>
                  <time
                    className="mt-0.5 block text-[11px] text-ink-muted"
                    dateTime={event.created_at}
                  >
                    {formatDateTime(event.created_at)}
                  </time>
                </>
              )}
              <details className="mt-1">
                <summary className="flex min-h-ctl cursor-pointer items-center text-[11px] text-ink-muted">
                  查看原始事件数据
                </summary>
                <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md bg-panel p-2 font-mono text-[11px] leading-5 text-ink">
                  {JSON.stringify(event.payload, null, 2)}
                </pre>
              </details>
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  )
}
