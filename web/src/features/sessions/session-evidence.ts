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

export type RepositorySearchHitEvidence = {
  path: string
  startLine: number
  endLine: number
  symbol: string | null
  artifactId: string | null
}

export type RepositorySearchEvidence = {
  strategy: string
  indexId: string
  degraded: boolean
  noResult: boolean
  missingChannels: string[]
  candidateCounts: Record<string, number>
  hits: RepositorySearchHitEvidence[]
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

export function latestRepositorySearchEvidence(
  events: EventResponse[],
): RepositorySearchEvidence | null {
  const finish = [...events]
    .reverse()
    .find(
      (event) =>
        event.type === 'TOOL_FINISHED' &&
        event.payload.tool_name === 'search_repository',
    )
  if (!finish) return null
  const observation = asRecord(finish.payload.observation)
  const data =
    asRecord(observation.repository_search).strategy !== undefined
      ? asRecord(observation.repository_search)
      : asRecord(observation.structured_data)
  const hits = Array.isArray(data.hits)
    ? data.hits.flatMap((value) => {
        const hit = asRecord(value)
        if (
          typeof hit.path !== 'string' ||
          typeof hit.start_line !== 'number' ||
          typeof hit.end_line !== 'number'
        ) {
          return []
        }
        return [
          {
            path: hit.path,
            startLine: hit.start_line,
            endLine: hit.end_line,
            symbol: typeof hit.symbol === 'string' ? hit.symbol : null,
            artifactId:
              typeof hit.artifact_id === 'string' ? hit.artifact_id : null,
          },
        ]
      })
    : []
  return {
    strategy: typeof data.strategy === 'string' ? data.strategy : 'unknown',
    indexId: typeof data.index_id === 'string' ? data.index_id : '',
    degraded: data.degraded === true,
    noResult: data.no_result === true,
    missingChannels: Array.isArray(data.missing_channels)
      ? data.missing_channels.filter(
          (value): value is string => typeof value === 'string',
        )
      : [],
    candidateCounts: numericRecord(data.candidate_counts),
    hits,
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

function numericRecord(value: unknown): Record<string, number> {
  const record = asRecord(value)
  return Object.fromEntries(
    Object.entries(record).filter(
      (entry): entry is [string, number] => typeof entry[1] === 'number',
    ),
  )
}
