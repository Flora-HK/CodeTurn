import { useQuery } from '@tanstack/react-query'
import { Archive, Layers3 } from 'lucide-react'

import { readArtifactText } from '../../api/client'
import type { EventResponse } from '../../api/types'

export function CompactionNode({
  event,
  sessionId,
}: {
  event: EventResponse
  sessionId: string
}) {
  const source = Array.isArray(event.payload.source_event_range)
    ? event.payload.source_event_range
    : []
  const artifactId = String(event.payload.summary_artifact_id ?? '')
  const summaryQuery = useQuery({
    queryKey: ['session-summary', sessionId, artifactId],
    queryFn: () => readArtifactText(sessionId, artifactId),
    enabled: Boolean(artifactId),
  })
  const summary = parseSummary(summaryQuery.data)

  return (
    <section className="mt-2 rounded-lg bg-panel p-3" aria-label="上下文压缩摘要">
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2 text-xs font-medium text-ink">
          <Layers3 className="size-4 text-ink-muted" aria-hidden="true" />
          上下文已压缩
        </span>
        <span className="font-mono text-[11px] text-ink-muted">
          #{event.sequence}
        </span>
      </div>
      <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
        {event.type}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-muted">
        <span className="inline-flex min-w-0 items-center gap-1">
          <Archive className="size-3 shrink-0" aria-hidden="true" />
          <span className="break-all">
            {String(event.payload.summary_artifact_id ?? '摘要产物')}
          </span>
        </span>
        {source.length === 2 ? (
          <span>
            事件 {String(source[0])}–{String(source[1])}
          </span>
        ) : null}
      </div>
      {summary ? (
        <div className="mt-3 space-y-1 border-t border-line pt-2 text-[11px] leading-5 text-ink-muted">
          <p>目标：{summary.goal}</p>
          {summary.open_questions.length > 0 ? (
            <p>未解决：{summary.open_questions.join('；')}</p>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}

function parseSummary(content: string | undefined): {
  goal: string
  open_questions: string[]
} | null {
  if (!content) return null
  try {
    const value = JSON.parse(content) as {
      goal?: unknown
      open_questions?: unknown
    }
    if (typeof value.goal !== 'string') return null
    return {
      goal: value.goal,
      open_questions: Array.isArray(value.open_questions)
        ? value.open_questions.filter(
            (item): item is string => typeof item === 'string',
          )
        : [],
    }
  } catch {
    return null
  }
}
