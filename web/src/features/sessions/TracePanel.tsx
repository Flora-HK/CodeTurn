import type { EventResponse } from '../../api/types'
import { formatDateTime } from '../../lib/format'

export function TracePanel({ events }: { events: EventResponse[] }) {
  return (
    <ol className="mt-3 space-y-1.5">
      {events.slice(-30).map((event) => (
        <li key={event.event_id} className="border-l border-[#40515c] pl-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate font-mono text-[10px] text-[#aab7bf]">
              {event.type}
            </span>
            <span className="shrink-0 font-mono text-[9px] text-[#93a6af]">
              #{event.sequence}
            </span>
          </div>
          <time className="text-[9px] text-[#93a6af]" dateTime={event.created_at}>
            {formatDateTime(event.created_at)}
          </time>
        </li>
      ))}
    </ol>
  )
}
