import { useTheme } from './theme-context'
import type { ThemePreference } from './theme'

const OPTIONS: Array<{ value: ThemePreference; label: string }> = [
  { value: 'system', label: '跟随系统' },
  { value: 'dark', label: '深色' },
  { value: 'light', label: '浅色' },
]

export function ThemeToggle() {
  const { preference, setPreference } = useTheme()

  return (
    <label className="theme-control">
      <span className="theme-control__label">主题</span>
      <select
        aria-label="主题"
        className="theme-control__select"
        value={preference}
        onChange={(event) =>
          setPreference(event.target.value as ThemePreference)
        }
      >
        {OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}
