import {
  Archive,
  ArchiveRestore,
  CircleGauge,
  History,
  ServerCog,
  Square,
} from 'lucide-react'

import type { EventResponse, SessionDetailResponse } from '../../api/types'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime, shortId } from '../../lib/format'
import { SessionChanges } from './SessionChanges'
import { TestsPanel } from './TestsPanel'
import { ArtifactPanel } from './ArtifactPanel'
import { BudgetPanel } from './BudgetPanel'
import { TracePanel } from './TracePanel'
import { ToolTrace } from './ToolTrace'

export function EvidencePanel({
  session,
  events,
  archiving,
  onToggleArchive,
  canCancel,
  cancelling,
  onCancel,
}: {
  session: SessionDetailResponse
  events: EventResponse[]
  archiving: boolean
  onToggleArchive: () => void
  canCancel: boolean
  cancelling: boolean
  onCancel: () => void
}) {
  const turn = session.latest_turn
  const used = turn?.budget_usage.steps_completed ?? 0
  const limit = turn?.budget.max_steps ?? 0
  const progress = limit > 0 ? Math.min(100, (used / limit) * 100) : 0

  return (
    <aside className="min-h-0 overflow-y-auto border border-[#31414b]/80 bg-[#111920]/92">
      <div className="border-b border-[#31414b]/75 px-4 py-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-[#dfe5e7]">会话证据</h2>
          {turn ? <StatusBadge status={turn.status} /> : null}
        </div>
        <button
          type="button"
          className="console-button console-button-quiet console-button-small mt-4 w-full"
          onClick={onToggleArchive}
          disabled={archiving}
        >
          {session.status === 'ARCHIVED' ? (
            <ArchiveRestore className="size-4" aria-hidden="true" />
          ) : (
            <Archive className="size-4" aria-hidden="true" />
          )}
          {session.status === 'ARCHIVED' ? '重新打开会话' : '归档会话'}
        </button>
        {canCancel ? (
          <button
            type="button"
            className="console-button console-button-quiet console-button-small mt-2 w-full"
            onClick={onCancel}
            disabled={cancelling}
          >
            <Square className="size-3.5" aria-hidden="true" />
            {cancelling ? '正在停止' : '停止当前 Turn'}
          </button>
        ) : null}
      </div>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <CircleGauge className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          当前 Turn
        </h3>
        <dl className="mt-3 space-y-2.5 text-xs">
          <Fact label="Turn" value={turn ? shortId(turn.id) : '尚未开始'} mono />
          <Fact label="步骤" value={turn ? `${used} / ${limit}` : '0'} mono />
          <Fact label="工具调用" value={String(turn?.tool_call_count ?? 0)} mono />
          <Fact
            label="Token"
            value={turn ? `${turn.budget_usage.input_tokens + turn.budget_usage.output_tokens}` : '0'}
            mono
          />
        </dl>
        <div className="mt-3 h-1 bg-[#26333c]">
          <div className="h-full bg-[#52a6a0]" style={{ width: `${progress}%` }} />
        </div>
      </section>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <CircleGauge className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Budget
        </h3>
        <div className="mt-3">
          <BudgetPanel turn={turn} />
        </div>
      </section>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <ServerCog className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Session 绑定
        </h3>
        <dl className="mt-3 space-y-2.5 text-xs">
          <Fact label="模式" value={session.mode} mono />
          <Fact label="Workspace" value={session.workspace_state ?? '不适用'} mono />
          <Fact label="Event 序号" value={String(session.last_event_sequence)} mono />
          <Fact label="更新时间" value={formatDateTime(session.updated_at)} />
        </dl>
      </section>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <ServerCog className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Artifacts
        </h3>
        <ArtifactPanel sessionId={session.id} />
      </section>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <History className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Tool Trace
        </h3>
        <ToolTrace events={events} />
      </section>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <ServerCog className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Changes
        </h3>
        <SessionChanges sessionId={session.id} />
      </section>

      <section className="border-b border-[#31414b]/70 p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <ServerCog className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Tests
        </h3>
        <TestsPanel events={events} />
      </section>

      <section className="p-4">
        <h3 className="flex items-center gap-2 text-xs font-medium text-[#aab7bf]">
          <History className="size-3.5 text-[#80cbc5]" aria-hidden="true" />
          Trace
        </h3>
        <TracePanel events={events} />
      </section>
    </aside>
  )
}

function Fact({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <dt className="text-[#70818c]">{label}</dt>
      <dd className={`max-w-[11rem] truncate text-right text-[#c4ced3] ${mono ? 'font-mono text-[11px]' : ''}`}>
        {value}
      </dd>
    </div>
  )
}
