import type { EventResponse } from '../../api/types'
import { formatDateTime } from '../../lib/format'

export function TracePanel({ events }: { events: EventResponse[] }) {
  if (events.length === 0) {
    return <p className="mt-3 text-xs text-ink-muted">当前没有原始事件。</p>
  }

  return (
    <ol className="mt-3 divide-y divide-line rounded-lg bg-panel-muted px-3">
      {events.map((event) => (
        <li key={event.event_id}>
          <details className="group">
            <summary className="flex min-h-ctl cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 py-2">
              <span className="font-mono text-xs text-ink">{event.type}</span>
              <span className="font-mono text-[11px] text-ink-muted">
                #{event.sequence}
              </span>
              <time
                className="ml-auto text-[11px] text-ink-muted"
                dateTime={event.created_at}
              >
                {formatDateTime(event.created_at)}
              </time>
            </summary>
            <pre className="mb-2 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-md bg-panel p-3 font-mono text-[11px] leading-5 text-ink">
              {JSON.stringify(event.payload, null, 2)}
            </pre>
          </details>
        </li>
      ))}
    </ol>
  )
}
