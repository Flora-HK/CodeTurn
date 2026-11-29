import { Braces, FolderGit2, ShieldCheck, Timer, Wrench } from 'lucide-react'

import type { RunResponse } from '../../api/types'
import { formatDateTime, formatDuration } from '../../lib/format'
import { StatusBadge } from '../../components/StatusBadge'

export function RunOverview({ run }: { run: RunResponse }) {
  return (
    <div className="space-y-4">
      <Panel title="Execution" icon={Timer}>
        <Definition label="Status">
          <StatusBadge status={run.status} />
        </Definition>
        <Definition label="Step budget">
          <span className="font-mono text-slate-200">
            {run.current_step} / {run.budget.max_steps}
          </span>
        </Definition>
        <Definition label="Tool calls">
          <span className="inline-flex items-center gap-1.5 font-mono text-slate-200">
            <Wrench className="size-3.5 text-slate-500" aria-hidden="true" />
            {run.tool_call_count} / {run.budget.max_tool_calls}
          </span>
        </Definition>
        <Definition label="Elapsed">
          <span className="font-mono text-slate-200">
            {formatDuration(run.budget_usage.elapsed_seconds)}
          </span>
        </Definition>
      </Panel>

      <Panel title="Context" icon={FolderGit2}>
        <Definition label="Repository" stacked>
          <code className="break-all text-xs text-slate-300">{run.repository_ref}</code>
        </Definition>
        <Definition label="Base commit" stacked>
          <code className="break-all text-xs text-slate-400">{run.base_commit ?? 'HEAD'}</code>
        </Definition>
        <Definition label="Test command" stacked>
          <code className="break-all text-xs text-slate-300">
            {run.test_command.join(' ')}
          </code>
        </Definition>
        <Definition label="Provider">
          <span className="font-mono text-xs text-slate-300">{run.provider_profile}</span>
        </Definition>
      </Panel>

      <Panel title="Budget" icon={Braces}>
        <Meter
          label="Input tokens"
          value={run.budget_usage.input_tokens}
          max={run.budget.max_input_tokens}
        />
        <Meter
          label="Output tokens"
          value={run.budget_usage.output_tokens}
          max={run.budget.max_output_tokens}
        />
        <Definition label="Cost">
          <span className="font-mono text-xs text-slate-300">
            {run.budget_usage.cost_usd} / {run.budget.max_cost_usd} USD
          </span>
        </Definition>
      </Panel>

      {run.pending_approval ? (
        <Panel title="Pending approval" icon={ShieldCheck} tone="border-amber-400/30">
          <Definition label="Tool">
            <span className="font-mono text-xs text-amber-200">{run.pending_approval.tool_name}</span>
          </Definition>
          <Definition label="Request" stacked>
            <code className="break-all text-[11px] text-slate-400">
              {run.pending_approval.approval_request_id}
            </code>
          </Definition>
          <div className="mt-3">
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-slate-500">
              Safe argument preview
            </span>
            <pre className="mt-2 max-h-52 overflow-auto border border-amber-400/15 bg-slate-950/55 p-3 text-[11px] leading-5 text-amber-100/80">
              {JSON.stringify(run.pending_approval.arguments_preview ?? {}, null, 2)}
            </pre>
          </div>
        </Panel>
      ) : null}

      <div className="px-1 font-mono text-[10px] text-slate-600">
        Created {formatDateTime(run.created_at)}
      </div>
    </div>
  )
}

function Panel({
  title,
  icon: Icon,
  tone = 'border-slate-800',
  children,
}: {
  title: string
  icon: typeof Timer
  tone?: string
  children: React.ReactNode
}) {
  return (
    <section className={`console-panel border ${tone} p-4`}>
      <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-slate-400">
        <Icon className="size-3.5 text-slate-500" aria-hidden="true" />
        {title}
      </h2>
      <dl className="mt-4 space-y-3">{children}</dl>
    </section>
  )
}

function Definition({
  label,
  stacked = false,
  children,
}: {
  label: string
  stacked?: boolean
  children: React.ReactNode
}) {
  return (
    <div className={stacked ? 'space-y-1.5' : 'flex items-center justify-between gap-3'}>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className={stacked ? '' : 'text-right'}>{children}</dd>
    </div>
  )
}

function Meter({ label, value, max }: { label: string; value: number; max: number }) {
  const percent = Math.min(100, Math.round((value / Math.max(max, 1)) * 100))
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd>
        <span className="ml-auto block text-right font-mono text-xs text-slate-300">
          {value.toLocaleString()} / {max.toLocaleString()}
        </span>
        <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-800">
          <div className="h-full rounded-full bg-emerald-400/75" style={{ width: `${percent}%` }} />
        </div>
      </dd>
    </div>
  )
}
