export const THEME_STORAGE_KEY = 'codeturn.theme'

export type ThemePreference = 'system' | 'dark' | 'light'
export type ResolvedTheme = 'dark' | 'light'

export function readThemePreference(): ThemePreference {
  const value = window.localStorage.getItem(THEME_STORAGE_KEY)
  return value === 'dark' || value === 'light' || value === 'system'
    ? value
    : 'system'
}

export function resolveTheme(
  preference: ThemePreference,
  systemDark: boolean,
): ResolvedTheme {
  return preference === 'system' ? (systemDark ? 'dark' : 'light') : preference
}

export function applyTheme(theme: ResolvedTheme): void {
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

export function initializeTheme(): ThemePreference {
  const preference = readThemePreference()
  applyTheme(
    resolveTheme(
      preference,
      window.matchMedia('(prefers-color-scheme: dark)').matches,
    ),
  )
  return preference
}
