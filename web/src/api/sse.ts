import { operatorHeaders } from './client'
import { TERMINAL_EVENTS, type EventResponse } from './types'

const API_PREFIX = '/api/v1'

export type StreamState = 'connecting' | 'live' | 'reconnecting' | 'closed'

export function parseSseFrames(buffer: string): {
  events: EventResponse[]
  rest: string
} {
  const normalized = buffer.replaceAll('\r\n', '\n')
  const blocks = normalized.split('\n\n')
  const rest = blocks.pop() ?? ''
  const events: EventResponse[] = []
  for (const block of blocks) {
    const data = block
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n')
    if (!data) continue
    try {
      events.push(JSON.parse(data) as EventResponse)
    } catch {
      // Ignore malformed frames and keep the stream recoverable via REST.
    }
  }
  return { events, rest }
}

export async function* streamRunEvents(options: {
  runId: string
  afterSequence: number
  signal: AbortSignal
  onState: (state: StreamState) => void
}): AsyncGenerator<EventResponse> {
  let afterSequence = options.afterSequence
  let attempts = 0

  while (!options.signal.aborted) {
    options.onState(attempts === 0 ? 'connecting' : 'reconnecting')
    try {
      const response = await fetch(
        `${API_PREFIX}/agent/runs/${options.runId}/events/stream?after_sequence=${afterSequence}`,
        {
          headers: {
            Accept: 'text/event-stream',
            ...operatorHeaders(),
          },
          signal: options.signal,
        },
      )
      if (!response.ok || !response.body) {
        throw new Error(`SSE request failed with ${response.status}`)
      }
      options.onState('live')
      attempts = 0
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      while (!options.signal.aborted) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const parsed = parseSseFrames(buffer)
        buffer = parsed.rest
        for (const event of parsed.events) {
          if (event.sequence <= afterSequence) continue
          afterSequence = event.sequence
          yield event
          if (TERMINAL_EVENTS.has(event.type)) {
            options.onState('closed')
            return
          }
        }
      }
    } catch (error) {
      if (options.signal.aborted) return
      if (error instanceof DOMException && error.name === 'AbortError') return
      attempts += 1
      options.onState('reconnecting')
      await new Promise((resolve) =>
        window.setTimeout(resolve, Math.min(500 * 2 ** (attempts - 1), 8_000)),
      )
    }
  }
}
