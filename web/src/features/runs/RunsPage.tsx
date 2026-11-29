import { useInfiniteQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  ArrowRight,
  ClipboardList,
  Filter,
  Gauge,
  RefreshCw,
  TimerReset,
  Wrench,
} from 'lucide-react'
import { useMemo, useState } from 'react'

import { listRuns } from '../../api/client'
import type { RunResponse, RunStatus } from '../../api/types'
import { EmptyState, ErrorState, LoadingState } from '../../components/AsyncState'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime, shortId } from '../../lib/format'

const filters: ReadonlyArray<{ label: string; value: RunStatus | null }> = [
  { label: 'All runs', value: null },
  { label: 'Running', value: 'RUNNING' },
  { label: 'Approval', value: 'WAITING_APPROVAL' },
  { label: 'Completed', value: 'COMPLETED' },
  { label: 'Failed', value: 'FAILED' },
]

export function RunsPage() {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<RunStatus | null>(null)
  const query = useInfiniteQuery({
    queryKey: ['runs', status],
    queryFn: ({ pageParam }) => listRuns(status, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  })
  const runs = useMemo(
    () => query.data?.pages.flatMap((page) => page.items) ?? [],
    [query.data],
  )
  const activeRuns = runs.filter(
    (run) => run.status === 'RUNNING' || run.status === 'WAITING_APPROVAL',
  ).length

  return (
    <div className="space-y-6">
      <section className="console-panel overflow-hidden">
        <div className="grid gap-6 border-b border-slate-800 p-5 sm:p-6 lg:grid-cols-[1fr_auto] lg:items-end">
          <div>
            <p className="eyebrow">Run observability</p>
            <h1 className="mt-2 max-w-2xl text-2xl font-semibold tracking-[-0.03em] text-slate-100 sm:text-3xl">
              Read the execution, not just the final patch.
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-400">
              Inspect active and completed agent runs, follow their event stream, and review the
              evidence produced inside each isolated workspace.
            </p>
          </div>
          <div className="grid grid-cols-3 gap-2 sm:gap-3">
            <Metric label="Loaded" value={String(runs.length)} />
            <Metric label="Active" value={String(activeRuns)} tone="text-sky-300" />
            <Metric
              label="Approval"
              value={String(runs.filter((run) => run.status === 'WAITING_APPROVAL').length)}
              tone="text-amber-300"
            />
          </div>
        </div>
        <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2" aria-label="Filter runs by status">
            <Filter className="mr-1 size-4 text-slate-500" aria-hidden="true" />
            {filters.map((filter) => (
              <button
                key={filter.label}
                type="button"
                className="filter-chip"
                aria-pressed={status === filter.value}
                onClick={() => setStatus(filter.value)}
              >
                {filter.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="console-button console-button-quiet"
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: ['runs'] })
            }}
          >
            <RefreshCw className={query.isFetching ? 'size-4 animate-spin' : 'size-4'} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </section>

      {query.isPending ? <LoadingState label="Loading recent runs" /> : null}
      {query.isError ? (
        <ErrorState message={query.error.message} onRetry={() => void query.refetch()} />
      ) : null}
      {!query.isPending && !query.isError && runs.length === 0 ? (
        <EmptyState
          title="No runs match this view"
          detail="Start a repair run through the CLI or API. New executions will appear here."
        />
      ) : null}
      {runs.length > 0 ? (
        <section aria-label="Agent runs" className="console-panel overflow-hidden">
          <div className="hidden grid-cols-[minmax(0,2fr)_9rem_8rem_8rem_3rem] gap-4 border-b border-slate-800 px-5 py-3 font-mono text-[10px] uppercase tracking-[0.15em] text-slate-500 md:grid">
            <span>Run</span>
            <span>Status</span>
            <span>Progress</span>
            <span>Updated</span>
            <span aria-hidden="true" />
          </div>
          <div className="divide-y divide-slate-800/90">
            {runs.map((run) => (
              <RunRow key={run.id} run={run} />
            ))}
          </div>
          {query.hasNextPage ? (
            <div className="border-t border-slate-800 p-4 text-center">
              <button
                type="button"
                className="console-button console-button-quiet"
                disabled={query.isFetchingNextPage}
                onClick={() => void query.fetchNextPage()}
              >
                {query.isFetchingNextPage ? (
                  <RefreshCw className="size-4 animate-spin" aria-hidden="true" />
                ) : (
                  <ClipboardList className="size-4" aria-hidden="true" />
                )}
                Load more runs
              </button>
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  )
}

function Metric({ label, value, tone = 'text-slate-100' }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-20 border border-slate-800 bg-slate-950/35 px-3 py-2.5">
      <span className="block font-mono text-[9px] uppercase tracking-[0.16em] text-slate-500">{label}</span>
      <strong className={`mt-1 block text-xl font-semibold ${tone}`}>{value}</strong>
    </div>
  )
}

function RunRow({ run }: { run: RunResponse }) {
  const progress = Math.min(
    100,
    Math.round((run.current_step / Math.max(run.budget.max_steps, 1)) * 100),
  )
  return (
    <Link
      to="/runs/$runId"
      params={{ runId: run.id }}
      className="interactive-row grid gap-4 px-4 py-4 md:grid-cols-[minmax(0,2fr)_9rem_8rem_8rem_3rem] md:items-center md:px-5"
    >
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-emerald-300/80">{shortId(run.id)}</span>
          {run.pending_approval ? (
            <span className="font-mono text-[10px] uppercase tracking-wider text-amber-300">needs approval</span>
          ) : null}
        </div>
        <p className="mt-1 truncate text-sm font-medium text-slate-200">{run.task_summary}</p>
        <p className="mt-1 truncate font-mono text-[11px] text-slate-500">
          {run.repository_ref} · {run.provider_profile}
        </p>
      </div>
      <div>
        <StatusBadge status={run.status} />
      </div>
      <div className="flex items-center gap-2 text-xs text-slate-400">
        <Gauge className="size-3.5 text-slate-500" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex justify-between gap-2 font-mono text-[10px]">
            <span>steps</span>
            <span>{run.current_step}/{run.budget.max_steps}</span>
          </div>
          <div className="mt-1 h-1 overflow-hidden rounded-full bg-slate-800">
            <div className="h-full rounded-full bg-sky-400/80" style={{ width: `${progress}%` }} />
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2 text-xs text-slate-500">
        <TimerReset className="size-3.5" aria-hidden="true" />
        <span className="truncate">{formatDateTime(run.updated_at)}</span>
      </div>
      <div className="flex items-center justify-between text-slate-500 md:justify-end">
        <span className="inline-flex items-center gap-1 font-mono text-[10px] md:hidden">
          <Wrench className="size-3.5" aria-hidden="true" />
          {run.tool_call_count} calls
        </span>
        <ArrowRight className="size-4" aria-hidden="true" />
      </div>
    </Link>
  )
}
