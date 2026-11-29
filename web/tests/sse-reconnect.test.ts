import { afterEach, describe, expect, it, vi } from 'vitest'

import { streamSessionEvents } from '../src/api/sse'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('session SSE reconnect', () => {
  it('resumes from the last persisted sequence after a stream closes', async () => {
    const urls: string[] = []
    const encoder = new TextEncoder()
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(async (input) => {
        const url = String(input)
        urls.push(url)
        if (urls.length === 1) {
          return new Response(
            new ReadableStream({
              start(controller) {
                controller.enqueue(
                  encoder.encode(
                    'data: {"sequence":2,"type":"MODEL_REQUESTED"}\n\n' +
                      'data: {"sequence":3,"type":"TURN_COMPLETED"}\n\n',
                  ),
                )
                controller.close()
              },
            }),
            {
              status: 200,
              headers: { 'Content-Type': 'text/event-stream' },
            },
          )
        }
        return new Response(
          new ReadableStream({
            start(controller) {
              controller.enqueue(
                encoder.encode(
                  'data: {"sequence":4,"type":"TURN_STARTED"}\n\n',
                ),
              )
              controller.close()
            },
          }),
          {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          },
        )
      })
    const controller = new AbortController()
    const states: string[] = []
    const sequences: number[] = []
    for await (const event of streamSessionEvents({
      sessionId: 'session-1',
      afterSequence: 0,
      signal: controller.signal,
      onState: (state) => states.push(state),
    })) {
      sequences.push(event.sequence)
      if (sequences.length === 3) break
    }

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(sequences).toEqual([2, 3, 4])
    expect(urls[0]).toContain('after_sequence=0')
    expect(urls[1]).toContain('after_sequence=3')
    expect(states).toContain('live')
  })
})
