import { describe, expect, it } from 'vitest'

import { parseSseFrames } from '../src/api/sse'

describe('parseSseFrames', () => {
  it('parses complete frames and preserves an incomplete tail', () => {
    const parsed = parseSseFrames(
      'id: 1\nevent: RUN_STARTED\ndata: {"sequence":1,"type":"RUN_STARTED"}\n\nid: 2\ndata: {"sequence":2',
    )

    expect(parsed.events).toEqual([{ sequence: 1, type: 'RUN_STARTED' }])
    expect(parsed.rest).toContain('id: 2')
  })

  it('ignores malformed JSON without losing later frames', () => {
    const parsed = parseSseFrames(
      'data: not-json\n\ndata: {"sequence":3,"type":"RUN_COMPLETED"}\n\n',
    )

    expect(parsed.events).toEqual([{ sequence: 3, type: 'RUN_COMPLETED' }])
    expect(parsed.rest).toBe('')
  })
})
