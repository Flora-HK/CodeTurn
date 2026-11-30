import type { SessionResponse } from '../../api/types'

export const LAST_SESSION_STORAGE_KEY = 'codeturn.last-session'

export function pickRestorableSession(
  lastSessionId: string | null,
  sessions: SessionResponse[],
): SessionResponse | null {
  const active = sessions
    .filter((session) => session.status === 'ACTIVE')
    .sort((left, right) => right.updated_at.localeCompare(left.updated_at))

  return (
    active.find((session) => session.id === lastSessionId) ??
    active.at(0) ??
    null
  )
}

export function rememberLastSession(sessionId: string): void {
  window.localStorage.setItem(LAST_SESSION_STORAGE_KEY, sessionId)
}
