import * as Tabs from '@radix-ui/react-tabs'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from '@tanstack/react-router'
import {
  ArrowLeft,
  CircleDot,
  Clock3,
  FileCode2,
  ListTree,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { useEffect } from 'react'

import { getRun, listRunArtifacts, listRunEvents } from '../../api/client'
import { TERMINAL_EVENTS, TERMINAL_STATUSES } from '../../api/types'
import { ErrorState, LoadingState } from '../../components/AsyncState'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime, shortId } from '../../lib/format'
import { RunEvidence } from './RunEvidence'
import { RunOverview } from './RunOverview'
import { RunTimeline } from './RunTimeline'
import { useRunEventStream } from './useRunEventStream'

export function RunDetailPage() {
  const { runId } = useParams({ strict: false }) as { runId: string }
  const queryClient = useQueryClient()
  const runQuery = useQuery({
    queryKey: ['run', runId],
    queryFn: () => getRun(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && !TERMINAL_STATUSES.has(status) ? 3_000 : false
    },
  })
  const run = runQuery.data
  const eventsQuery = useQuery({
    queryKey: ['run-events', runId],
    queryFn: () => listRunEvents(runId),
  })
  const artifactsQuery = useQuery({
    queryKey: ['run-artifacts', runId],
    queryFn: () => listRunArtifacts(runId),
    refetchInterval: run && !TERMINAL_STATUSES.has(run.status) ? 4_000 : false,
  })
  const { events, streamState } = useRunEventStream(run, eventsQuery.data)

  useEffect(() => {
    const terminal = events.at(-1)
    if (!terminal || !TERMINAL_EVENTS.has(terminal.type)) return
    void queryClient.invalidateQueries({ queryKey: ['run', runId] })
    void queryClient.invalidateQueries({ queryKey: ['run-artifacts', runId] })
    void queryClient.invalidateQueries({ queryKey: ['runs'] })
  }, [events, queryClient, runId])

  if (runQuery.isPending) {
    return <LoadingState label="Loading run snapshot" />
  }
  if (runQuery.isError) {
    return <ErrorState message={runQuery.error.message} onRetry={() => void runQuery.refetch()} />
  }
  if (!run) return null

  return (
    <div className="space-y-5">
      <Link to="/runs" className="inline-flex items-center gap-2 text-xs text-slate-400 transition hover:text-slate-100">
        <ArrowLeft className="size-4" aria-hidden="true" />
        返回全部运行
      </Link>

      <header className="console-panel flex flex-col gap-5 p-5 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={run.status} />
            <code className="font-mono text-xs text-emerald-300/80">{shortId(run.id)}</code>
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-500">
              版本 {run.version}
            </span>
          </div>
          <h1 className="mt-3 max-w-4xl text-xl font-semibold tracking-[-0.025em] text-slate-100 sm:text-2xl">
            {run.task_summary}
          </h1>
        <p className="mt-2 font-mono text-[11px] text-slate-500">
            {run.repository_ref} · 更新于 {formatDateTime(run.updated_at)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex h-9 items-center gap-2 border border-slate-800 bg-slate-950/35 px-3 font-mono text-[10px] uppercase tracking-[0.12em] text-slate-500">
            <CircleDot className="size-3 text-emerald-400" aria-hidden="true" />
            {streamStateLabel(streamState)}
          </span>
          <button
            type="button"
            className="console-button console-button-quiet"
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: ['run', runId] })
              void queryClient.invalidateQueries({ queryKey: ['run-events', runId] })
              void queryClient.invalidateQueries({ queryKey: ['run-artifacts', runId] })
            }}
          >
            <RefreshCw className={runQuery.isFetching ? 'size-4 animate-spin' : 'size-4'} aria-hidden="true" />
            刷新
          </button>
        </div>
      </header>

      <div className="hidden min-h-[42rem] gap-4 lg:grid lg:grid-cols-[18rem_minmax(0,1fr)_20rem]">
        <RunOverview run={run} />
        {eventsQuery.isPending ? (
          <LoadingState label="正在加载执行历史" />
        ) : eventsQuery.isError ? (
          <ErrorState message={eventsQuery.error.message} onRetry={() => void eventsQuery.refetch()} />
        ) : (
          <RunTimeline events={events} streamState={streamState} />
        )}
        {artifactsQuery.isPending ? (
          <LoadingState label="正在加载交付证据" />
        ) : artifactsQuery.isError ? (
          <ErrorState message={artifactsQuery.error.message} onRetry={() => void artifactsQuery.refetch()} />
        ) : (
          <RunEvidence runId={run.id} artifacts={artifactsQuery.data} />
        )}
      </div>

      <Tabs.Root defaultValue="timeline" className="lg:hidden">
        <Tabs.List
          className="grid grid-cols-3 border border-slate-800 bg-slate-900/70 p-1"
          aria-label="运行详情分区"
        >
          <DetailTab value="overview" icon={Clock3} label="概览" />
          <DetailTab value="timeline" icon={ListTree} label="时间线" />
          <DetailTab value="evidence" icon={FileCode2} label="证据" />
        </Tabs.List>
        <Tabs.Content value="overview" className="mt-4">
          <RunOverview run={run} />
        </Tabs.Content>
        <Tabs.Content value="timeline" className="mt-4">
          <RunTimeline events={events} streamState={streamState} />
        </Tabs.Content>
        <Tabs.Content value="evidence" className="mt-4">
          <RunEvidence runId={run.id} artifacts={artifactsQuery.data ?? []} />
        </Tabs.Content>
      </Tabs.Root>

      {run.status === 'WAITING_APPROVAL' ? (
        <div className="flex items-start gap-3 border border-amber-400/25 bg-amber-400/[0.04] p-4 text-sm text-amber-100/80">
          <ShieldCheck className="mt-0.5 size-4 shrink-0 text-amber-300" aria-hidden="true" />
          此运行正在等待操作员审批。审批操作将在下一阶段 V1.5 交互切片中提供；
          当前可在“概览”中查看脱敏请求预览。
        </div>
      ) : null}
    </div>
  )
}

function DetailTab({
  value,
  icon: Icon,
  label,
}: {
  value: string
  icon: typeof Clock3
  label: string
}) {
  return (
    <Tabs.Trigger
      value={value}
      className="flex min-h-11 items-center justify-center gap-2 px-2 text-xs font-medium text-slate-500 transition data-[state=active]:bg-slate-800 data-[state=active]:text-slate-100"
    >
      <Icon className="size-4" aria-hidden="true" />
      {label}
    </Tabs.Trigger>
  )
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
