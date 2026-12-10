import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  ArrowRight,
  Boxes,
  Clock3,
  Coins,
  RefreshCw,
  Search,
  ShieldCheck,
  TriangleAlert,
  Wrench,
} from 'lucide-react'
import { useState } from 'react'

import { getObservabilityMetrics, getTrace } from '../../api/client'
import { ErrorState, LoadingState } from '../../components/AsyncState'
import { formatDateTime, formatRelativeTime } from '../../lib/format'

export function ObservabilityPage() {
  const [traceInput, setTraceInput] = useState('')
  const [traceId, setTraceId] = useState('')
  const metricsQuery = useQuery({
    queryKey: ['observability-metrics'],
    queryFn: getObservabilityMetrics,
    refetchInterval: 10_000,
  })
  const traceQuery = useQuery({
    queryKey: ['observability-trace', traceId],
    queryFn: () => getTrace(traceId),
    enabled: Boolean(traceId),
    retry: false,
  })

  if (metricsQuery.isPending) return <LoadingState label="正在加载运行指标" />
  if (metricsQuery.isError) {
    return (
      <ErrorState
        message={metricsQuery.error.message}
        onRetry={() => void metricsQuery.refetch()}
      />
    )
  }

  const metrics = metricsQuery.data
  return (
    <div className="h-full overflow-auto bg-canvas">
      <div className="mx-auto max-w-6xl px-5 py-7 sm:px-8 lg:py-10">
        <header className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-6">
          <div>
            <div className="mb-2 inline-flex items-center gap-2 text-xs font-medium text-accent-ui">
              <Activity className="size-4" aria-hidden="true" />
              本地运行观测
            </div>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">运行观测</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-ink-muted">
              从持久 Event 聚合 Turn、模型、工具和审批指标，并用同一个 Trace ID
              追查请求路径。
            </p>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-ink-muted">
              更新于{' '}
              <time
                dateTime={metrics.generated_at}
                title={formatDateTime(metrics.generated_at)}
              >
                {formatRelativeTime(metrics.generated_at)}
              </time>
            </span>
            <button
              type="button"
              className="ui-button-secondary"
              onClick={() => void metricsQuery.refetch()}
              disabled={metricsQuery.isFetching}
            >
              <RefreshCw
                className={`size-4 ${metricsQuery.isFetching ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              刷新
            </button>
          </div>
        </header>

        <section
          className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
          aria-label="核心指标"
        >
          <MetricCard
            icon={Boxes}
            label="Turns"
            value={String(metrics.turns.total)}
            detail={`${metrics.turns.completed} 完成 · ${metrics.turns.failed} 失败`}
            tone={metrics.turns.failed > 0 ? 'danger' : 'default'}
          />
          <MetricCard
            icon={Activity}
            label="模型请求"
            value={String(metrics.models.requests)}
            detail={`${metrics.models.errors} 错误 · P95 ${formatLatency(metrics.models.latency_ms.p95_ms)}`}
            tone={metrics.models.errors > 0 ? 'danger' : 'default'}
          />
          <MetricCard
            icon={Wrench}
            label="工具调用"
            value={String(metrics.tools.started)}
            detail={`${metrics.tools.succeeded} 成功 · ${metrics.tools.failed} 失败`}
            tone={metrics.tools.failed > 0 ? 'warning' : 'default'}
          />
          <MetricCard
            icon={Coins}
            label="模型成本"
            value={`$${metrics.models.cost_usd}`}
            detail={`${formatCompactNumber(metrics.models.input_tokens)} 输入 Token`}
          />
        </section>

        <div className="mt-4 grid gap-4 lg:grid-cols-[1.2fr_0.8fr]">
          <section className="ui-card p-5" aria-labelledby="model-health-title">
            <SectionTitle
              id="model-health-title"
              icon={Clock3}
              title="延迟与失败边界"
              detail="只统计已持久化 Event，不代表生产 SLA"
            />
            <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Fact label="HTTP P95" value={formatLatency(metrics.http.latency_ms.p95_ms)} />
              <Fact label="模型 P95" value={formatLatency(metrics.models.latency_ms.p95_ms)} />
              <Fact label="工具 P95" value={formatLatency(metrics.tools.latency_ms.p95_ms)} />
              <Fact
                label="审批等待"
                value={formatLatency(metrics.approvals.wait_ms.p95_ms)}
              />
            </div>
            <dl className="mt-5 grid gap-3 border-t border-line pt-4 text-sm sm:grid-cols-2">
              <StatusLine
                icon={TriangleAlert}
                label="工具参数错误"
                value={metrics.tools.invalid_arguments}
                danger={metrics.tools.invalid_arguments > 0}
              />
              <StatusLine
                icon={ShieldCheck}
                label="待审批"
                value={metrics.approvals.pending}
                danger={metrics.approvals.pending > 0}
              />
              <StatusLine
                icon={TriangleAlert}
                label="超时"
                value={metrics.tools.timeouts + metrics.models.errors}
                danger={metrics.tools.timeouts > 0}
              />
              <StatusLine
                icon={Activity}
                label="预算耗尽"
                value={metrics.context.budget_exhaustions}
                danger={metrics.context.budget_exhaustions > 0}
              />
            </dl>
          </section>

          <section className="ui-card p-5" aria-labelledby="context-health-title">
            <SectionTitle
              id="context-health-title"
              icon={Boxes}
              title="上下文与压缩"
              detail="原始 Event 保留，指标可重复计算"
            />
            <div className="mt-5 grid grid-cols-2 gap-3">
              <Fact label="压缩开始" value={String(metrics.context.compactions_started)} />
              <Fact label="压缩完成" value={String(metrics.context.compactions_completed)} />
              <Fact label="压缩失败" value={String(metrics.context.compaction_failures)} />
              <Fact label="请求总数" value={String(metrics.http.requests_total)} />
            </div>
          </section>
        </div>

        <section className="ui-card mt-4 p-5" aria-labelledby="trace-title">
          <SectionTitle
            id="trace-title"
            icon={Search}
            title="Trace 查询"
            detail="输入 X-Trace-ID，核对请求对应的完整 Event 链"
          />
          <form
            className="mt-5 flex flex-col gap-3 sm:flex-row"
            onSubmit={(event) => {
              event.preventDefault()
              const normalized = traceInput.trim()
              if (normalized) setTraceId(normalized)
            }}
          >
            <label className="min-w-0 flex-1">
              <span className="mb-1.5 block text-xs font-medium text-ink-muted">Trace ID</span>
              <input
                className="ui-input w-full font-mono text-xs"
                value={traceInput}
                onChange={(event) => setTraceInput(event.target.value)}
                placeholder="33333333-3333-4333-8333-333333333333"
              />
            </label>
            <button className="ui-button self-end" type="submit" disabled={!traceInput.trim()}>
              查询 trace
              <ArrowRight className="size-4" aria-hidden="true" />
            </button>
          </form>

          {traceQuery.isPending && traceId ? <TraceLoading /> : null}
          {traceQuery.isError ? (
            <p className="mt-4 text-sm text-danger-ui" role="alert">
              {traceQuery.error.message}
            </p>
          ) : null}
          {traceQuery.data ? (
            <TraceResults trace={traceQuery.data} />
          ) : (
            <p className="mt-5 rounded-xl border border-dashed border-line px-4 py-8 text-center text-sm text-ink-muted">
              尚无 trace 查询。每条事件响应和 SSE 都携带 `X-Trace-ID`。
            </p>
          )}
        </section>
      </div>
    </div>
  )
}

function MetricCard({
  icon: Icon,
  label,
  value,
  detail,
  tone = 'default',
}: {
  icon: typeof Activity
  label: string
  value: string
  detail: string
  tone?: 'default' | 'warning' | 'danger'
}) {
  return (
    <article className="ui-card p-5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium uppercase tracking-[0.14em] text-ink-muted">
          {label}
        </span>
        <Icon
          className={
            tone === 'danger'
              ? 'size-4 text-danger-ui'
              : tone === 'warning'
                ? 'size-4 text-warning-ui'
                : 'size-4 text-accent-ui'
          }
          aria-hidden="true"
        />
      </div>
      <p className="mt-4 text-3xl font-semibold tracking-tight tabular-nums text-ink">{value}</p>
      <p className="mt-2 text-xs leading-5 text-ink-muted">{detail}</p>
    </article>
  )
}

function SectionTitle({
  id,
  icon: Icon,
  title,
  detail,
}: {
  id: string
  icon: typeof Activity
  title: string
  detail: string
}) {
  return (
    <div className="flex items-start gap-3">
      <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-ui-soft text-accent-ui">
        <Icon className="size-4" aria-hidden="true" />
      </span>
      <div>
        <h2 id={id} className="text-base font-semibold">
          {title}
        </h2>
        <p className="mt-1 text-xs leading-5 text-ink-muted">{detail}</p>
      </div>
    </div>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-panel-muted px-3 py-3">
      <span className="block text-[11px] text-ink-muted">{label}</span>
      <span className="mt-1 block text-sm font-medium tabular-nums text-ink">{value}</span>
    </div>
  )
}

function StatusLine({
  icon: Icon,
  label,
  value,
  danger,
}: {
  icon: typeof Activity
  label: string
  value: number
  danger: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="inline-flex items-center gap-2 text-ink-muted">
        <Icon className={danger ? 'size-4 text-danger-ui' : 'size-4'} aria-hidden="true" />
        {label}
      </dt>
      <dd className={danger ? 'tabular-nums text-danger-ui' : 'tabular-nums text-ink'}>{value}</dd>
    </div>
  )
}

function TraceLoading() {
  return (
    <div className="mt-4 h-24 animate-pulse rounded-xl bg-panel-muted" aria-label="正在加载 trace" />
  )
}

function TraceResults({
  trace,
}: {
  trace: Awaited<ReturnType<typeof getTrace>>
}) {
  return (
    <div className="mt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Trace {trace.trace_id}</h3>
        <span className="text-xs text-ink-muted">{trace.events.length} 个 Event</span>
      </div>
      {trace.events.length === 0 ? (
        <p className="mt-4 rounded-xl border border-dashed border-line px-4 py-8 text-center text-sm text-ink-muted">
          该 Trace ID 下没有 Event。
        </p>
      ) : (
        <ol className="mt-4 space-y-2">
          {trace.events.map((event) => (
            <li
              key={event.event_id}
              className="grid gap-1 rounded-xl border border-line px-3 py-3 sm:grid-cols-[90px_180px_minmax(0,1fr)] sm:items-center"
            >
              <span className="font-mono text-xs text-ink-muted">#{event.sequence}</span>
              <span className="font-mono text-xs font-medium text-accent-ui">{event.type}</span>
              <span className="truncate text-xs text-ink-muted">
                {formatDateTime(event.created_at)} · Turn {event.turn_id ?? '—'}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

function formatLatency(value: number | null): string {
  if (value === null) return '—'
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}s`
  return `${Math.round(value)}ms`
}

function formatCompactNumber(value: number): string {
  if (value >= 1_000_000) return `${trimZero(value / 1_000_000)}m`
  if (value >= 1_000) return `${trimZero(value / 1_000)}k`
  return String(value)
}

function trimZero(value: number): string {
  return value.toFixed(1).replace(/\.0$/, '')
}
