import { describe, expect, it } from 'vitest'

import {
  formatDateTime,
  formatDuration,
  formatRelativeTime,
  shortId,
} from '../src/lib/format'

describe('run formatting', () => {
  it('formats elapsed durations for operator scanning', () => {
    expect(formatDuration(42)).toBe('42s')
    expect(formatDuration(125)).toBe('2m 5s')
    expect(formatDuration(120)).toBe('2m')
  })

  it('keeps run identifiers short at display boundaries', () => {
    expect(shortId('12345678-abcd-4000-8000-123456789abc')).toBe('12345678')
  })

  it('shows relative time for recent activity and falls back to full dates', () => {
    const now = new Date('2026-12-06T12:00:00Z')
    expect(formatRelativeTime('2026-12-06T11:59:30Z', now)).toBe('刚刚')
    expect(formatRelativeTime('2026-12-06T11:30:00Z', now)).toBe('30分钟前')
    expect(formatRelativeTime('2026-12-06T09:00:00Z', now)).toBe('3小时前')
    expect(formatRelativeTime('2026-12-04T12:00:00Z', now)).toBe('前天')
    expect(formatRelativeTime('2026-11-20T12:00:00Z', now)).toBe(
      formatDateTime('2026-11-20T12:00:00Z'),
    )
    expect(formatRelativeTime(null, now)).toBe('—')
    expect(formatRelativeTime('not-a-date', now)).toBe('—')
  })
})
