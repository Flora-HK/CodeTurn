import type { EventResponse, MessageResponse } from '../../api/types'

export type ConversationTurn = {
  turnId: string
  sequence: number
  messages: MessageResponse[]
  events: EventResponse[]
}

const TOOL_LABELS: Record<string, string> = {
  read_file: '读取文件',
  search_text: '搜索代码',
  apply_patch: '修改文件',
  run_tests: '运行测试',
  list_files: '列出文件',
}

export function groupConversation(
  messages: MessageResponse[],
  events: EventResponse[],
): {
  turns: ConversationTurn[]
  orphanEvents: EventResponse[]
} {
  const turns = new Map<string, ConversationTurn>()
  const orphanEvents: EventResponse[] = []

  for (const message of messages) {
    const turn = ensureTurn(
      turns,
      message.turn_id,
      message.event_sequence,
    )
    turn.messages.push(message)
  }

  for (const event of events) {
    if (!event.turn_id) {
      orphanEvents.push(event)
      continue
    }
    const turn = ensureTurn(turns, event.turn_id, event.sequence)
    turn.events.push(event)
  }

  return {
    turns: [...turns.values()]
      .map((turn) => ({
        ...turn,
        messages: turn.messages.sort(
          (left, right) => left.event_sequence - right.event_sequence,
        ),
        events: turn.events.sort(
          (left, right) => left.sequence - right.sequence,
        ),
      }))
      .sort((left, right) => left.sequence - right.sequence),
    orphanEvents: orphanEvents.sort(
      (left, right) => left.sequence - right.sequence,
    ),
  }
}

export function summarizeTurn(events: EventResponse[]): {
  toolCount: number
  text: string
} {
  const toolStarts = events.filter((event) => event.type === 'TOOL_STARTED')
  const toolLabels = new Map<string, string>()

  for (const event of toolStarts) {
    const toolName = String(event.payload.tool_name ?? 'tool')
    const callId = String(event.payload.tool_call_id ?? event.sequence)
    toolLabels.set(callId, TOOL_LABELS[toolName] ?? toolName)
  }

  const toolCount = toolLabels.size
  if (toolCount === 0) {
    return { toolCount, text: 'Turn 已记录' }
  }

  const segments = [`${toolCount} 个工具`]
  const labels = [...new Set(toolLabels.values())]
  if (labels.length > 0) segments.push(labels.join(' → '))

  const passed = latestPassedTestCount(events)
  if (passed !== null) segments.push(`${passed} 项测试通过`)

  const failedTools = events.filter((event) => event.type === 'TOOL_FAILED').length
  if (failedTools > 0) segments.push(`${failedTools} 次工具失败`)

  return { toolCount, text: segments.join(' · ') }
}

function ensureTurn(
  turns: Map<string, ConversationTurn>,
  turnId: string,
  sequence: number,
): ConversationTurn {
  const existing = turns.get(turnId)
  if (existing) {
    existing.sequence = Math.min(existing.sequence, sequence)
    return existing
  }

  const turn = { turnId, sequence, messages: [], events: [] }
  turns.set(turnId, turn)
  return turn
}

function latestPassedTestCount(events: EventResponse[]): number | null {
  const latest = [...events]
    .reverse()
    .find(
      (event) =>
        event.type === 'TOOL_FINISHED' &&
        event.payload.tool_name === 'run_tests',
    )
  const observation = asRecord(latest?.payload.observation)
  const data = asRecord(observation.structured_data)
  const passed = data.tests_passed
  return typeof passed === 'number' && Number.isFinite(passed) ? passed : null
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object'
    ? (value as Record<string, unknown>)
    : {}
}
