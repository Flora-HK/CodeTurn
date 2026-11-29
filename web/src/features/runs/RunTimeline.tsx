import {
  AlertTriangle,
  CheckCircle2,
  CircleDot,
  Clock3,
  Cpu,
  MessageSquareText,
  ShieldCheck,
  Wrench,
} from 'lucide-react'
import { useState } from 'react'

import type { EventResponse } from '../../api/types'
import { formatDateTime } from '../../lib/format'

const lowSignal = new Set([
  'CHECKPOINT_SAVED',
  'CONTEXT_COMPACTION_STARTED',
  'CONTEXT_COMPACTED',
])

export function RunTimeline({
  events,
  streamState,
}: {
  events: EventResponse[]
  streamState: string
}) {
  const [showDiagnostics, setShowDiagnostics] = useState(false)
  const visible = showDiagnostics
    ? events
    : events.filter((event) => !lowSignal.has(event.type))

  return (
    <section className="console-panel flex min-h-[36rem] flex-col overflow-hidden">
      <div className="flex items-center justify-between gap-3 border-b border-slate-800 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-200">执行时间线</h2>
          <p className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-slate-500">
            {events.length} 条持久事件 · 流状态 {streamStateLabel(streamState)}
          </p>
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-400">
          <input
            type="checkbox"
            className="size-4 accent-emerald-400"
            checked={showDiagnostics}
            onChange={(event) => setShowDiagnostics(event.target.checked)}
          />
          诊断事件
        </label>
      </div>
      <div className="relative flex-1 overflow-auto p-4">
        {visible.length === 0 ? (
          <p className="py-12 text-center text-sm text-slate-500">等待执行事件。</p>
        ) : (
          <ol className="space-y-2" aria-live="polite" aria-relevant="additions">
            {visible.map((event) => (
              <TimelineEvent key={event.sequence} event={event} />
            ))}
          </ol>
        )}
      </div>
    </section>
  )
}

function TimelineEvent({ event }: { event: EventResponse }) {
  const tone = eventTone(event.type)
  const Icon = tone.icon
  return (
    <li className={`border-l-2 ${tone.border} bg-slate-950/25 py-2.5 pl-3 pr-2`}>
      <div className="flex items-start gap-2.5">
        <Icon className={`mt-0.5 size-4 shrink-0 ${tone.color}`} aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <span className="font-mono text-[11px] font-semibold tracking-wide text-slate-200">
              {event.type}
            </span>
            <span className="font-mono text-[10px] text-slate-600">
              #{event.sequence} · {formatDateTime(event.created_at)}
            </span>
          </div>
          <p className="mt-1 text-xs leading-5 text-slate-400">{eventSummary(event)}</p>
          {Object.keys(event.payload).length > 0 ? (
            <details className="mt-2">
              <summary className="cursor-pointer font-mono text-[10px] text-slate-500 hover:text-slate-300">
                详细载荷
              </summary>
              <pre className="mt-2 max-h-64 overflow-auto border border-slate-800 bg-[#070d19] p-3 text-[10px] leading-5 text-slate-400">
                {JSON.stringify(event.payload, null, 2)}
              </pre>
            </details>
          ) : null}
        </div>
      </div>
    </li>
  )
}

function eventSummary(event: EventResponse): string {
  const payload = event.payload
  if (event.type === 'MODEL_REQUESTED') {
    return `请求模型 ${String(payload.provider)} / ${String(payload.model)}`
  }
  if (event.type === 'MODEL_RESPONDED') {
    return `${String(payload.input_tokens)} 输入 · ${String(payload.output_tokens)} 输出 Token`
  }
  if (event.type === 'ACTION_PARSED') {
    const tool = payload.tool_name ? ` · ${String(payload.tool_name)}` : ''
    return `${String(payload.action_type)}${tool}`
  }
  if (event.type === 'POLICY_DECIDED') {
    return `${String(payload.tool_name)} 权限决策：${String(payload.reason_code)}`
  }
  if (event.type === 'TOOL_STARTED') return `开始执行 ${String(payload.tool_name)}`
  if (event.type === 'TOOL_FINISHED') return `完成执行 ${String(payload.tool_name)}`
  if (event.type === 'TOOL_FAILED') {
    return `${String(payload.tool_name)} 执行失败：${String(payload.error_code)}`
  }
  if (event.type === 'APPROVAL_REQUESTED') return `${String(payload.tool_name)} 需要操作员审批`
  if (event.type === 'APPROVAL_GRANTED') return '操作员已批准待执行工具调用'
  if (event.type === 'APPROVAL_DENIED') return '操作员已拒绝待执行工具调用'
  if (event.type === 'OBSERVATION_RECORDED') {
    return String((payload.observation as { summary?: string })?.summary ?? '已记录工具结果')
  }
  if (event.type === 'RUN_COMPLETED') return String(payload.summary)
  if (event.type === 'RUN_FAILED') return `${String(payload.error_code)} · ${String(payload.summary)}`
  if (event.type === 'RUN_CANCELLED') return `已取消：${String(payload.reason)}`
  if (event.type === 'RUN_RESUMED') {
    return `已从事件序号 ${String(payload.previous_sequence)} 后恢复`
  }
  return `已记录 ${event.type} 事件`
}

function streamStateLabel(state: string): string {
  return (
    {
      connecting: '连接中',
      live: '实时',
      reconnecting: '重连中',
      closed: '已关闭',
    }[state] ?? state
  )
}

function eventTone(type: string): { icon: typeof CircleDot; color: string; border: string } {
  if (type === 'RUN_FAILED' || type === 'TOOL_FAILED') {
    return { icon: AlertTriangle, color: 'text-rose-300', border: 'border-rose-400/60' }
  }
  if (type.startsWith('APPROVAL_')) {
    return { icon: ShieldCheck, color: 'text-amber-300', border: 'border-amber-400/60' }
  }
  if (type.startsWith('TOOL_')) {
    return { icon: Wrench, color: 'text-sky-300', border: 'border-sky-400/40' }
  }
  if (type.startsWith('MODEL_')) {
    return { icon: Cpu, color: 'text-cyan-300', border: 'border-cyan-400/30' }
  }
  if (type === 'RUN_COMPLETED') {
    return { icon: CheckCircle2, color: 'text-emerald-300', border: 'border-emerald-400/60' }
  }
  if (type === 'RUN_CANCELLED') {
    return { icon: Clock3, color: 'text-slate-400', border: 'border-slate-500/50' }
  }
  if (type === 'OBSERVATION_RECORDED') {
    return { icon: MessageSquareText, color: 'text-slate-300', border: 'border-slate-600/50' }
  }
  return { icon: CircleDot, color: 'text-slate-400', border: 'border-slate-700' }
}
