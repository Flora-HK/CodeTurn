import { FlaskConical } from 'lucide-react'

import type { EventResponse } from '../../api/types'
import { latestTestEvidence } from './session-evidence'

export function TestsPanel({ events }: { events: EventResponse[] }) {
  const evidence = latestTestEvidence(events)

  if (!evidence) {
    return (
      <div className="rounded-lg bg-panel-muted p-3">
        <p className="flex items-center gap-2 text-xs font-medium text-ink">
          <FlaskConical className="size-4 text-ink-muted" aria-hidden="true" />
          尚无测试证据
        </p>
        <p className="mt-2 text-xs leading-5 text-ink-muted">
          测试通过审批并执行后，命令、退出码和结果会显示在这里。
        </p>
      </div>
    )
  }

  return (
    <div className="rounded-lg bg-panel-muted p-3">
      <p className="flex items-center gap-2 text-xs font-medium text-ink">
        <FlaskConical className="size-4 text-accent-ui" aria-hidden="true" />
        最近一次测试
      </p>
      <dl className="mt-3 space-y-2 text-xs">
        <Fact
          label="命令"
          value={evidence.command ?? '未记录命令'}
          mono
        />
        <Fact label="退出码" value={evidence.exitCode} />
        <Fact label="通过" value={evidence.passed} />
        <Fact label="失败" value={evidence.failed} />
        <Fact label="超时" value={evidence.timedOut} />
        <Fact label="证据文件" value={String(evidence.artifactCount)} />
      </dl>
      <p className="mt-3 break-words border-t border-line pt-3 text-xs leading-5 text-ink-muted">
        {evidence.summary}
      </p>
    </div>
  )
}

function Fact({
  label,
  value,
  mono = false,
}: {
  label: string
  value: string
  mono?: boolean
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-ink-muted">{label}</dt>
      <dd
        className={`max-w-[13rem] break-words text-right text-ink ${
          mono ? 'font-mono text-[11px]' : ''
        }`}
      >
        {value}
      </dd>
    </div>
  )
}
