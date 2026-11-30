import { beforeEach, describe, expect, it } from 'vitest'

import type { SessionResponse } from '../src/api/types'
import {
  LAST_SESSION_STORAGE_KEY,
  pickRestorableSession,
  rememberLastSession,
} from '../src/features/sessions/session-preference'

const base: Omit<SessionResponse, 'id' | 'title' | 'updated_at'> = {
  mode: 'CHAT',
  repository_ref: null,
  base_commit: null,
  workspace_state: null,
  status: 'ACTIVE',
  active_turn_id: null,
  session_context_artifact_id: null,
  last_event_sequence: 0,
  version: 1,
  created_at: '2026-11-30T08:00:00Z',
}

const sessions: SessionResponse[] = [
  {
    ...base,
    id: 'old',
    title: 'Old',
    updated_at: '2026-11-30T09:00:00Z',
  },
  {
    ...base,
    id: 'new',
    title: 'New',
    updated_at: '2026-11-30T10:00:00Z',
  },
  {
    ...base,
    id: 'archived',
    title: 'Archived',
    status: 'ARCHIVED',
    updated_at: '2026-11-30T11:00:00Z',
  },
]

describe('session restoration preference', () => {
  beforeEach(() => localStorage.clear())

  it('prefers the last valid active session', () => {
    expect(pickRestorableSession('old', sessions)?.id).toBe('old')
  })

  it('falls back to the newest active session', () => {
    expect(pickRestorableSession('missing', sessions)?.id).toBe('new')
  })

  it('does not restore an archived session from the root route', () => {
    expect(pickRestorableSession('archived', sessions)?.id).toBe('new')
  })

  it('remembers the active session locally', () => {
    rememberLastSession('session-1')
    expect(localStorage.getItem(LAST_SESSION_STORAGE_KEY)).toBe('session-1')
  })
})
