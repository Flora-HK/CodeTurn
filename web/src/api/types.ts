import type { components } from './schema'

export type RunResponse = components['schemas']['RunResponse']
export type RunListResponse = components['schemas']['RunListResponse']
export type RunStatus = components['schemas']['RunStatus']
export type EventResponse = components['schemas']['EventResponse']
export type ArtifactResponse = components['schemas']['ArtifactResponse']

export const TERMINAL_STATUSES: ReadonlySet<RunStatus> = new Set([
  'COMPLETED',
  'FAILED',
  'CANCELLED',
])

export const TERMINAL_EVENTS: ReadonlySet<string> = new Set([
  'RUN_COMPLETED',
  'RUN_FAILED',
  'RUN_CANCELLED',
])
