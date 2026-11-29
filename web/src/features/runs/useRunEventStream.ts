import { useEffect, useMemo, useState } from 'react'

import { streamRunEvents, type StreamState } from '../../api/sse'
import { TERMINAL_STATUSES, type EventResponse, type RunResponse } from '../../api/types'

export function useRunEventStream(
  run: RunResponse | undefined,
  history: EventResponse[] | undefined,
) {
  const [live, setLive] = useState<{
    runId: string | null
    events: EventResponse[]
    state: StreamState
  }>({ runId: null, events: [], state: 'connecting' })
  const streamState: StreamState = TERMINAL_STATUSES.has(run?.status ?? 'CREATED')
    ? 'closed'
    : live.runId === run?.id
      ? live.state
      : 'connecting'

  const events = useMemo(() => {
    const unique = new Map<number, EventResponse>()
    for (const event of history ?? []) unique.set(event.sequence, event)
    if (live.runId === run?.id) {
      for (const event of live.events) unique.set(event.sequence, event)
    }
    return [...unique.values()].sort((left, right) => left.sequence - right.sequence)
  }, [history, live.events, live.runId, run?.id])
  const runId = run?.id
  const runStatus = run?.status

  useEffect(() => {
    if (!runId || !history || !runStatus || TERMINAL_STATUSES.has(runStatus)) {
      return
    }
    const controller = new AbortController()
    const afterSequence = history.at(-1)?.sequence ?? 0
    void (async () => {
      for await (const event of streamRunEvents({
        runId,
        afterSequence,
        signal: controller.signal,
        onState: (state) =>
          setLive((current) => ({
            runId,
            events: current.runId === runId ? current.events : [],
            state,
          })),
      })) {
        setLive((current) => {
          const currentEvents = current.runId === runId ? current.events : []
          return {
            runId,
            events: currentEvents.some((item) => item.sequence === event.sequence)
              ? currentEvents
              : [...currentEvents, event],
            state: 'live',
          }
        })
      }
    })()
    return () => controller.abort()
  }, [history, runId, runStatus])

  return { events, streamState }
}
