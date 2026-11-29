import { useEffect, useMemo, useState } from 'react'

import { streamSessionEvents, type StreamState } from '../../api/sse'
import type { EventResponse, SessionDetailResponse } from '../../api/types'

export function useSessionEventStream(
  session: SessionDetailResponse | undefined,
  history: EventResponse[] | undefined,
) {
  const [live, setLive] = useState<{
    sessionId: string | null
    events: EventResponse[]
    state: StreamState
  }>({ sessionId: null, events: [], state: 'connecting' })
  const sessionId = session?.id
  const historyLast = history?.at(-1)?.sequence ?? 0

  useEffect(() => {
    if (!sessionId || !history) return
    const controller = new AbortController()
    void (async () => {
      for await (const event of streamSessionEvents({
        sessionId,
        afterSequence: historyLast,
        signal: controller.signal,
        onState: (state) =>
          setLive((current) => ({
            sessionId,
            events: current.sessionId === sessionId ? current.events : [],
            state,
          })),
      })) {
        setLive((current) => {
          const events = current.sessionId === sessionId ? current.events : []
          return {
            sessionId,
            events: events.some((item) => item.sequence === event.sequence)
              ? events
              : [...events, event],
            state: 'live',
          }
        })
      }
    })()
    return () => controller.abort()
  }, [history, historyLast, sessionId])

  const events = useMemo(() => {
    const unique = new Map<number, EventResponse>()
    for (const event of history ?? []) unique.set(event.sequence, event)
    if (live.sessionId === sessionId) {
      for (const event of live.events) unique.set(event.sequence, event)
    }
    return [...unique.values()].sort((left, right) => left.sequence - right.sequence)
  }, [history, live.events, live.sessionId, sessionId])

  return {
    events,
    streamState: live.sessionId === sessionId ? live.state : 'connecting',
  }
}
