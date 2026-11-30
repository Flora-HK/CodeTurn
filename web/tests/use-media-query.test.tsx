import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { useMediaQuery } from '../src/features/sessions/useMediaQuery'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('useMediaQuery', () => {
  it('updates when the media query result changes', () => {
    let matches = false
    let changeListener: ((event: MediaQueryListEvent) => void) | undefined
    const media = {
      get matches() {
        return matches
      },
      media: '(min-width: 1280px)',
      onchange: null,
      addEventListener: (
        _type: string,
        listener: (event: MediaQueryListEvent) => void,
      ) => {
        changeListener = listener
      },
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }
    vi.stubGlobal('matchMedia', vi.fn(() => media))

    const { result } = renderHook(() =>
      useMediaQuery('(min-width: 1280px)'),
    )
    expect(result.current).toBe(false)

    matches = true
    act(() => changeListener?.({ matches: true } as MediaQueryListEvent))
    expect(result.current).toBe(true)
  })
})
