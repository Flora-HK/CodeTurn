import { describe, expect, it } from 'vitest'

import { fallbackSessionTitle } from '../src/features/sessions/session-title'

describe('fallbackSessionTitle', () => {
  it('uses the first non-empty sentence for the temporary title', () => {
    expect(fallbackSessionTitle('  修复登录流程。然后补充测试。 ')).toBe(
      '修复登录流程',
    )
  })

  it('collapses whitespace and caps long titles at 40 characters', () => {
    const title = fallbackSessionTitle(`第一行\n\n${'很长的任务'.repeat(20)}`)

    expect(title.startsWith('第一行 很长的任务')).toBe(true)
    expect(Array.from(title)).toHaveLength(40)
  })

  it('returns the Chinese fallback for an empty prompt', () => {
    expect(fallbackSessionTitle(' \n ')).toBe('新聊天')
  })
})
