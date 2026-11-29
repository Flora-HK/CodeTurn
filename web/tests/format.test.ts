import { describe, expect, it } from 'vitest'

import { formatDuration, shortId } from '../src/lib/format'

describe('run formatting', () => {
  it('formats elapsed durations for operator scanning', () => {
    expect(formatDuration(42)).toBe('42s')
    expect(formatDuration(125)).toBe('2m 5s')
    expect(formatDuration(120)).toBe('2m')
  })

  it('keeps run identifiers short at display boundaries', () => {
    expect(shortId('12345678-abcd-4000-8000-123456789abc')).toBe('12345678')
  })
})
