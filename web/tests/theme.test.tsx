import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ThemeProvider } from '../src/theme/ThemeProvider'
import { ThemeToggle } from '../src/theme/ThemeToggle'
import { readThemePreference, resolveTheme } from '../src/theme/theme'
import { useTheme } from '../src/theme/theme-context'

function Probe() {
  const { preference, resolvedTheme, setPreference } = useTheme()

  return (
    <button
      type="button"
      onClick={() => setPreference(preference === 'system' ? 'light' : 'dark')}
    >
      {preference}:{resolvedTheme}
    </button>
  )
}

function installMatchMedia(matches: boolean) {
  const listeners = new Set<(event: MediaQueryListEvent) => void>()
  const mediaQuery = {
    matches,
    media: '(prefers-color-scheme: dark)',
    onchange: null,
    addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => {
      listeners.add(listener)
    },
    removeEventListener: (
      _type: string,
      listener: (event: MediaQueryListEvent) => void,
    ) => {
      listeners.delete(listener)
    },
    addListener: (listener: (event: MediaQueryListEvent) => void) => {
      listeners.add(listener)
    },
    removeListener: (listener: (event: MediaQueryListEvent) => void) => {
      listeners.delete(listener)
    },
    dispatchEvent: () => true,
  }

  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => mediaQuery),
  )

  return {
    update(nextMatches: boolean) {
      mediaQuery.matches = nextMatches
      const event = { matches: nextMatches } as MediaQueryListEvent
      for (const listener of listeners) listener(event)
    },
  }
}

describe('theme system', () => {
  beforeEach(() => {
    localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('defaults to system and resolves the system color preference', () => {
    expect(readThemePreference()).toBe('system')
    expect(resolveTheme('system', true)).toBe('dark')
    expect(resolveTheme('system', false)).toBe('light')
    expect(resolveTheme('light', true)).toBe('light')
  })

  it('persists a manual theme and applies it to the document', async () => {
    installMatchMedia(true)
    const user = userEvent.setup()

    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    )

    expect(screen.getByRole('button')).toHaveTextContent('system:dark')
    await user.click(screen.getByRole('button'))

    expect(localStorage.getItem('codeturn.theme')).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(screen.getByRole('button')).toHaveTextContent('light:light')
  })

  it('follows system changes only while the preference is system', async () => {
    const media = installMatchMedia(false)
    const user = userEvent.setup()

    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    )

    media.update(true)
    expect(await screen.findByText('system:dark')).toBeVisible()

    await user.click(screen.getByRole('button'))
    media.update(false)
    expect(screen.getByRole('button')).toHaveTextContent('light:light')
  })

  it('offers system, dark, and light choices in Chinese', async () => {
    installMatchMedia(true)
    const user = userEvent.setup()

    render(
      <ThemeProvider>
        <ThemeToggle />
      </ThemeProvider>,
    )

    const select = screen.getByRole('combobox', { name: '主题' })
    expect(select).toHaveValue('system')
    expect(
      screen.getByRole('option', { name: '跟随系统' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '深色' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '浅色' })).toBeInTheDocument()

    await user.selectOptions(select, 'dark')
    expect(select).toHaveValue('dark')
    expect(localStorage.getItem('codeturn.theme')).toBe('dark')
  })
})
