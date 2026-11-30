import { CheckCircle2, CircleEllipsis, TerminalSquare, XCircle } from 'lucide-react'
import { useMemo } from 'react'

import type { EventResponse } from '../../api/types'

type TraceItem = {
  id: string
  name: string
  status: 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'DENIED'
  summary: string
  artifactCount: number
}

export function ToolTrace({ events }: { events: EventResponse[] }) {
  const traces = useMemo(() => buildTrace(events), [events])

  if (traces.length === 0) {
    return (
      <p className="mt-3 rounded-lg bg-panel-muted p-3 text-xs leading-5 text-ink-muted">
        尚无工具调用。提出仓库问题后，读取、搜索和变更会出现在这里。
      </p>
    )
  }

  return (
    <ol className="mt-3 space-y-2">
      {traces.slice(-8).reverse().map((item) => {
        const Icon =
          item.status === 'SUCCEEDED'
            ? CheckCircle2
            : item.status === 'RUNNING'
              ? CircleEllipsis
              : XCircle
        return (
          <li key={item.id} className="rounded-lg bg-panel-muted p-3">
            <div className="flex items-start gap-2">
              <Icon
                className={`mt-0.5 size-3.5 shrink-0 ${
                  item.status === 'SUCCEEDED'
                    ? 'text-success-ui'
                    : item.status === 'RUNNING'
                      ? 'text-accent-ui'
                      : 'text-danger-ui'
                }`}
                aria-hidden="true"
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono text-[11px] text-ink">
                    {item.name}
                  </span>
                  <span className="text-[11px] text-ink-muted">
                    {toolStatusLabel(item.status)}
                  </span>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] leading-5 text-ink-muted">
                  {item.summary}
                </p>
                {item.artifactCount > 0 ? (
                  <p className="mt-1 flex items-center gap-1 text-[11px] text-accent-ui">
                    <TerminalSquare className="size-3" aria-hidden="true" />
                    {item.artifactCount} 个证据文件
                  </p>
                ) : null}
              </div>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function buildTrace(events: EventResponse[]): TraceItem[] {
  const calls = new Map<string, TraceItem>()
  for (const event of events) {
    const toolCallId = String(event.payload.tool_call_id ?? '')
    if (!toolCallId) continue
    if (event.type === 'TOOL_STARTED') {
      calls.set(toolCallId, {
        id: toolCallId,
        name: String(event.payload.tool_name ?? 'tool'),
        status: 'RUNNING',
        summary: '正在执行',
        artifactCount: 0,
      })
      continue
    }
    const call = calls.get(toolCallId)
    if (!call) continue
    if (event.type === 'TOOL_FINISHED') {
      const observation = event.payload.observation
      const record = asRecord(observation)
      call.status = 'SUCCEEDED'
      call.summary = String(record.summary ?? '执行完成')
      call.artifactCount = Array.isArray(record.artifact_refs)
        ? record.artifact_refs.length
        : 0
    } else if (event.type === 'TOOL_FAILED') {
      call.status = 'FAILED'
      call.summary = String(event.payload.error_code ?? '工具执行失败')
    } else if (
      event.type === 'OBSERVATION_RECORDED' &&
      String(asRecord(event.payload.observation).status ?? '') === 'DENIED'
    ) {
      call.status = 'DENIED'
      call.summary = String(asRecord(event.payload.observation).summary ?? '工具调用被拒绝')
    }
  }
  return [...calls.values()]
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {}
}

function toolStatusLabel(status: TraceItem['status']): string {
  return {
    RUNNING: '执行中',
    SUCCEEDED: '已完成',
    FAILED: '失败',
    DENIED: '已拒绝',
  }[status]
}
