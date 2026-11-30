import { describe, expect, it } from 'vitest'

import type { EventResponse, MessageResponse } from '../src/api/types'
import {
  groupConversation,
  summarizeTurn,
} from '../src/features/sessions/session-turns'

const now = '2026-11-30T10:00:00Z'

function event(
  sequence: number,
  type: string,
  turnId: string | null,
  payload: Record<string, unknown> = {},
): EventResponse {
  return {
    event_id: `event-${sequence}`,
    session_id: 'session-1',
    turn_id: turnId,
    step_id: null,
    sequence,
    type,
    schema_version: 'codeturn-v1',
    created_at: now,
    payload,
    causation_id: null,
    correlation_id: null,
  }
}

function message(
  sequence: number,
  turnId: string,
  role: 'USER' | 'ASSISTANT',
  content: string,
): MessageResponse {
  return {
    message_id: `message-${sequence}`,
    session_id: 'session-1',
    turn_id: turnId,
    role,
    content,
    event_sequence: sequence,
    created_at: now,
  }
}

describe('groupConversation', () => {
  it('groups messages and every event by Turn and keeps orphan events', () => {
    const result = groupConversation(
      [
        message(2, 'turn-a', 'USER', '第一个问题'),
        message(8, 'turn-a', 'ASSISTANT', '第一个回答'),
        message(10, 'turn-b', 'USER', '第二个问题'),
      ],
      [
        event(1, 'TURN_STARTED', null),
        event(3, 'TOOL_STARTED', 'turn-a', { tool_name: 'read_file' }),
        event(4, 'UNKNOWN_EVENT', 'turn-a'),
        event(9, 'TURN_COMPLETED', 'turn-b'),
      ],
    )

    expect(result.turns.map((turn) => turn.turnId)).toEqual(['turn-a', 'turn-b'])
    expect(result.turns[0]?.events.map((item) => item.sequence)).toEqual([3, 4])
    expect(result.turns[0]?.messages.map((item) => item.content)).toEqual([
      '第一个问题',
      '第一个回答',
    ])
    expect(result.orphanEvents.map((item) => item.sequence)).toEqual([1])
  })
})

describe('summarizeTurn', () => {
  it('builds a Chinese summary from tool events and real test output', () => {
    const summary = summarizeTurn([
      event(1, 'TOOL_STARTED', 'turn-a', {
        tool_call_id: 'call-1',
        tool_name: 'read_file',
      }),
      event(2, 'TOOL_STARTED', 'turn-a', {
        tool_call_id: 'call-2',
        tool_name: 'apply_patch',
      }),
      event(3, 'TOOL_STARTED', 'turn-a', {
        tool_call_id: 'call-3',
        tool_name: 'run_tests',
      }),
      event(4, 'TOOL_FINISHED', 'turn-a', {
        tool_call_id: 'call-3',
        tool_name: 'run_tests',
        observation: {
          structured_data: {
            tests_passed: 8,
          },
        },
      }),
    ])

    expect(summary.toolCount).toBe(3)
    expect(summary.text).toBe(
      '3 个工具 · 读取文件 → 修改文件 → 运行测试 · 8 项测试通过',
    )
  })
})
