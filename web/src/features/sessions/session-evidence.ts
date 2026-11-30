import type { EventResponse } from '../../api/types'

export type TestEvidence = {
  command: string | null
  exitCode: string
  passed: string
  failed: string
  timedOut: string
  summary: string
  artifactCount: number
}

export function parseDiffPaths(content: string): string[] {
  const paths = new Set<string>()
  for (const match of content.matchAll(/^diff --git a\/(.+?) b\/(.+)$/gm)) {
    paths.add(match[2] ?? match[1])
  }
  return [...paths]
}

export function latestTestEvidence(
  events: EventResponse[],
): TestEvidence | null {
  const finish = [...events]
    .reverse()
    .find(
      (event) =>
        event.type === 'TOOL_FINISHED' &&
        event.payload.tool_name === 'run_tests',
    )
  if (!finish) return null

  const callId = String(finish.payload.tool_call_id ?? '')
  const start = [...events].reverse().find(
    (event) =>
      event.type === 'TOOL_STARTED' &&
      String(event.payload.tool_call_id ?? '') === callId,
  )
  const argumentsValue = asRecord(start?.payload.arguments)
  const observation = asRecord(finish.payload.observation)
  const data = asRecord(observation.structured_data)

  return {
    command: formatCommand(argumentsValue.command),
    exitCode: displayValue(data.exit_code),
    passed: displayValue(data.tests_passed),
    failed: displayValue(data.tests_failed),
    timedOut:
      data.timed_out === true ? '是' : data.timed_out === false ? '否' : '—',
    summary:
      typeof observation.summary === 'string' ? observation.summary : '—',
    artifactCount: Array.isArray(observation.artifact_refs)
      ? observation.artifact_refs.length
      : 0,
  }
}

function formatCommand(value: unknown): string | null {
  if (Array.isArray(value)) {
    const parts = value.filter(
      (part): part is string => typeof part === 'string',
    )
    return parts.length > 0 ? parts.join(' ') : null
  }
  return typeof value === 'string' && value.trim() ? value : null
}

function displayValue(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number'
    ? String(value)
    : '—'
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object'
    ? (value as Record<string, unknown>)
    : {}
}
