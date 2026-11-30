import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { EventResponse } from '../src/api/types'
import { ToolTrace } from '../src/features/sessions/ToolTrace'
import { CompactionNode } from '../src/features/sessions/CompactionNode'
import {
  latestTestEvidence,
  parseDiffPaths,
} from '../src/features/sessions/session-evidence'

const sessionId = '10000000-0000-4000-8000-000000000001'
const turnId = '20000000-0000-4000-8000-000000000001'
const toolCallId = '60000000-0000-4000-8000-000000000001'
const now = '2026-11-29T12:00:00Z'

afterEach(() => {
  vi.restoreAllMocks()
})

const events: EventResponse[] = [
  {
    event_id: '50000000-0000-4000-8000-000000000001',
    session_id: sessionId,
    turn_id: turnId,
    step_id: null,
    sequence: 5,
    type: 'TOOL_STARTED',
    schema_version: 'codeturn-v1',
    created_at: now,
    payload: { tool_call_id: toolCallId, tool_name: 'read_file' },
    causation_id: null,
    correlation_id: null,
  },
  {
    event_id: '50000000-0000-4000-8000-000000000002',
    session_id: sessionId,
    turn_id: turnId,
    step_id: null,
    sequence: 6,
    type: 'TOOL_FINISHED',
    schema_version: 'codeturn-v1',
    created_at: now,
    payload: {
      tool_call_id: toolCallId,
      tool_name: 'read_file',
      observation: {
        status: 'SUCCEEDED',
        summary: 'read 12 lines from service.py',
        artifact_refs: [],
      },
    },
    causation_id: null,
    correlation_id: null,
  },
]

describe('ToolTrace', () => {
  it('summarizes typed tool calls without becoming a second event stream', () => {
    render(<ToolTrace events={events} />)

    expect(screen.getByText('read_file')).toBeVisible()
    expect(screen.getByText('read 12 lines from service.py')).toBeVisible()
    expect(screen.getByText('已完成')).toBeVisible()
  })
})

describe('session evidence helpers', () => {
  it('extracts affected paths from a real diff', () => {
    expect(
      parseDiffPaths(
        'diff --git a/src/value.py b/src/value.py\n' +
          'diff --git a/tests/test_value.py b/tests/test_value.py\n',
      ),
    ).toEqual(['src/value.py', 'tests/test_value.py'])
  })

  it('reads the latest test command and result without inventing values', () => {
    expect(
      latestTestEvidence([
        {
          ...events[0]!,
          event_id: 'event-test-start',
          sequence: 10,
          type: 'TOOL_STARTED',
          payload: {
            tool_call_id: 'test-call',
            tool_name: 'run_tests',
            arguments: {
              command: ['python', '-m', 'pytest', '-q'],
            },
          },
        },
        {
          ...events[1]!,
          event_id: 'event-test-finish',
          sequence: 11,
          type: 'TOOL_FINISHED',
          payload: {
            tool_call_id: 'test-call',
            tool_name: 'run_tests',
            observation: {
              summary: '8 项测试通过',
              artifact_refs: ['test-log-1'],
              structured_data: {
                exit_code: 0,
                tests_passed: 8,
                tests_failed: 0,
                timed_out: false,
              },
            },
          },
        },
      ]),
    ).toMatchObject({
      command: 'python -m pytest -q',
      exitCode: '0',
      passed: '8',
      failed: '0',
      timedOut: '否',
      summary: '8 项测试通过',
      artifactCount: 1,
    })
  })
})

describe('CompactionNode', () => {
  it('shows the loaded summary and covered event range', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          goal: '保留公共 API 并修复解析器',
          open_questions: ['为什么 fixture 失败？'],
        }),
        {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    )
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <CompactionNode
          sessionId={sessionId}
          event={{
            event_id: '50000000-0000-4000-8000-000000000099',
            session_id: sessionId,
            turn_id: turnId,
            step_id: null,
            sequence: 12,
            type: 'CONTEXT_COMPACTED',
            schema_version: 'codeturn-v1',
            created_at: now,
            payload: {
              summary_artifact_id: 'context-summary-1',
              source_event_range: [1, 10],
            },
            causation_id: null,
            correlation_id: null,
          }}
        />
      </QueryClientProvider>,
    )
    expect(screen.getByText('上下文已压缩')).toBeVisible()
    expect(screen.getByText(/事件 1–10/)).toBeVisible()
    expect(await screen.findByText(/保留公共 API/)).toBeVisible()
    expect(screen.getByText(/为什么 fixture 失败/)).toBeVisible()
  })
})
