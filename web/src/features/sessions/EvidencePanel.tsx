import * as Tabs from '@radix-ui/react-tabs'
import {
  Archive,
  ArchiveRestore,
  CircleGauge,
  ServerCog,
  Square,
} from 'lucide-react'

import type { EventResponse, SessionDetailResponse } from '../../api/types'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDateTime, shortId } from '../../lib/format'
import { ArtifactPanel } from './ArtifactPanel'
import { BudgetPanel } from './BudgetPanel'
import { RepositorySearchPanel } from './RepositorySearchPanel'
import { SessionChanges } from './SessionChanges'
import { TestsPanel } from './TestsPanel'
import { ToolTrace } from './ToolTrace'
import { TracePanel } from './TracePanel'

type EvidencePanelProps = {
  session: SessionDetailResponse
  events: EventResponse[]
  archiving: boolean
  onToggleArchive: () => void
  canCancel: boolean
  cancelling: boolean
  onCancel: () => void
}

const TAB_TRIGGER_CLASS =
  'min-h-ctl border-b-2 border-transparent px-2 text-xs font-medium text-ink-muted data-[state=active]:border-accent-ui data-[state=active]:text-ink'

export function EvidencePanel(props: EvidencePanelProps) {
  return (
    <Tabs.Root defaultValue="overview" className="flex min-h-0 flex-1 flex-col">
      <Tabs.List
        aria-label="执行记录分类"
        className="grid grid-cols-4 border-b border-line px-2"
      >
        <Tabs.Trigger value="overview" className={TAB_TRIGGER_CLASS}>
          概览
        </Tabs.Trigger>
        <Tabs.Trigger value="changes" className={TAB_TRIGGER_CLASS}>
          变更
        </Tabs.Trigger>
        <Tabs.Trigger value="tests" className={TAB_TRIGGER_CLASS}>
          测试
        </Tabs.Trigger>
        <Tabs.Trigger value="trace" className={TAB_TRIGGER_CLASS}>
          轨迹
        </Tabs.Trigger>
      </Tabs.List>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <Tabs.Content value="overview" className="p-4">
          <OverviewTab {...props} />
        </Tabs.Content>
        <Tabs.Content value="changes" className="p-4">
          <ChangesTab session={props.session} />
        </Tabs.Content>
        <Tabs.Content value="tests" className="p-4">
          <TestsTab events={props.events} />
        </Tabs.Content>
        <Tabs.Content value="trace" className="p-4">
          <TraceTab events={props.events} />
        </Tabs.Content>
      </div>
    </Tabs.Root>
  )
}

function OverviewTab({
  session,
  events,
  archiving,
  onToggleArchive,
  canCancel,
  cancelling,
  onCancel,
}: EvidencePanelProps) {
  const turn = session.latest_turn
  const used = turn?.budget_usage.steps_completed ?? 0
  const limit = turn?.budget.max_steps ?? 0
  const progress = limit > 0 ? Math.min(100, (used / limit) * 100) : 0

  return (
    <div className="space-y-6">
      <section>
        <div className="flex items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-xs font-semibold">
            <CircleGauge className="size-4 text-accent-ui" aria-hidden="true" />
            当前轮次
          </h2>
          {turn ? <StatusBadge status={turn.status} /> : null}
        </div>
        <dl className="mt-3 space-y-2.5 text-xs">
          <Fact label="轮次" value={turn ? shortId(turn.id) : '尚未开始'} mono />
          <Fact label="步骤" value={turn ? `${used} / ${limit}` : '0'} numeric />
          <Fact
            label="工具调用"
            value={String(turn?.tool_call_count ?? 0)}
            numeric
          />
          <Fact
            label="Token 用量"
            value={
              turn
                ? String(
                    turn.budget_usage.input_tokens +
                      turn.budget_usage.output_tokens,
                  )
                : '0'
            }
            numeric
          />
        </dl>
        <div
          className="mt-3 h-1 overflow-hidden rounded-full bg-panel-muted"
          role="progressbar"
          aria-label="步骤预算使用进度"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(progress)}
        >
          <div
            className="h-full rounded-full bg-accent-ui"
            style={{ width: `${progress}%` }}
          />
        </div>
      </section>

      <section>
        <h2 className="flex items-center gap-2 text-xs font-semibold">
          <CircleGauge className="size-4 text-accent-ui" aria-hidden="true" />
          预算
        </h2>
        <div className="mt-3">
          <BudgetPanel turn={turn} />
        </div>
      </section>

      <section>
        <h2 className="flex items-center gap-2 text-xs font-semibold">
          <ServerCog className="size-4 text-accent-ui" aria-hidden="true" />
          会话绑定
        </h2>
        <dl className="mt-3 space-y-2.5 text-xs">
          <Fact
            label="工作区"
            value={session.workspace_state ?? '不适用'}
            mono
          />
          <Fact
            label="事件序号"
            value={String(session.last_event_sequence)}
            mono
          />
          <Fact label="更新时间" value={formatDateTime(session.updated_at)} />
        </dl>
      </section>

      <section>
        <h2 className="text-xs font-semibold">产物</h2>
        <ArtifactPanel sessionId={session.id} />
      </section>

      <RepositorySearchPanel events={events} />

      <section className="space-y-2 border-t border-line pt-4">
        <button
          type="button"
          className="ui-button-secondary ui-button-small w-full"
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
            className="ui-button-secondary ui-button-small w-full"
            onClick={onCancel}
            disabled={cancelling}
          >
            <Square className="size-3.5" aria-hidden="true" />
            {cancelling ? '正在停止' : '停止当前轮次'}
          </button>
        ) : null}
      </section>
    </div>
  )
}

function ChangesTab({ session }: { session: SessionDetailResponse }) {
  const turn = session.latest_turn
  return (
    <div>
      <dl className="space-y-2 text-xs">
        <Fact
          label="结果提交"
          value={turn?.result_commit ? shortId(turn.result_commit) : '尚未产生'}
          mono
        />
        <Fact
          label="基线提交"
          value={
            turn?.base_commit
              ? shortId(turn.base_commit)
              : session.base_commit
                ? shortId(session.base_commit)
                : '不适用'
          }
          mono
        />
      </dl>
      <SessionChanges sessionId={session.id} />
    </div>
  )
}

function TestsTab({ events }: { events: EventResponse[] }) {
  return <TestsPanel events={events} />
}

function TraceTab({ events }: { events: EventResponse[] }) {
  return (
    <div className="space-y-6">
      <section>
        <h2 className="text-xs font-semibold">工具调用</h2>
        <ToolTrace events={events} />
      </section>
      <section>
        <h2 className="text-xs font-semibold">原始事件</h2>
        <TracePanel events={events} />
      </section>
    </div>
  )
}

function Fact({
  label,
  value,
  mono = false,
  numeric = false,
}: {
  label: string
  value: string
  mono?: boolean
  numeric?: boolean
}) {
  return (
    <div className="flex items-start justify-between gap-4">
      <dt className="text-ink-muted">{label}</dt>
      <dd
        className={`max-w-[11rem] break-words text-right text-ink ${
          mono ? 'font-mono text-[11px]' : ''
        } ${numeric ? 'tabular-nums' : ''}`}
      >
        {value}
      </dd>
    </div>
  )
}
