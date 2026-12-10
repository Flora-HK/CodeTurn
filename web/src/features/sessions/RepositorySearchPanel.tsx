import { Radar } from 'lucide-react'

import type { EventResponse } from '../../api/types'
import {
  latestRepositorySearchEvidence,
  type RepositorySearchEvidence,
} from './session-evidence'

export function RepositorySearchPanel({ events }: { events: EventResponse[] }) {
  const evidence = latestRepositorySearchEvidence(events)

  return (
    <section data-repository-search-evidence>
      <h2 className="flex items-center gap-2 text-xs font-semibold">
        <Radar className="size-4 text-accent-ui" aria-hidden="true" />
        仓库检索
      </h2>
      {evidence ? (
        <RepositorySearchDetails evidence={evidence} />
      ) : (
        <p className="mt-3 text-xs text-ink-muted">尚未执行仓库检索</p>
      )}
    </section>
  )
}

function RepositorySearchDetails({
  evidence,
}: {
  evidence: RepositorySearchEvidence
}) {
  return (
    <div className="mt-3 space-y-3 text-xs">
      <dl className="space-y-2">
        <Fact label="策略" value={evidence.strategy} mono />
        <Fact
          label="状态"
          value={
            evidence.noResult
              ? '未找到相关代码'
              : evidence.degraded
              ? `降级：${evidence.missingChannels.join('、') || '未知通道'}`
              : '完整'
          }
        />
        <Fact
          label="候选"
          value={
            Object.entries(evidence.candidateCounts)
              .map(([name, count]) => `${name} ${count}`)
              .join(' · ') || '—'
          }
          mono
        />
        <Fact label="证据 Artifact" value={String(evidence.artifactCount)} />
      </dl>
      <ul className="space-y-2" aria-label="仓库检索命中">
        {evidence.hits.map((hit) => (
          <li
            key={`${hit.path}:${hit.startLine}:${hit.endLine}`}
            className="rounded-ui border border-line bg-panel-muted/50 p-2.5"
          >
            <p className="break-all font-mono text-[11px] text-ink">
              {hit.path}:{hit.startLine}–{hit.endLine}
            </p>
            <p className="mt-1 text-ink-muted">
              {hit.symbol ?? 'module'}
              {hit.artifactId ? ` · ${hit.artifactId}` : ''}
            </p>
          </li>
        ))}
      </ul>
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
    <div className="flex items-start justify-between gap-4">
      <dt className="text-ink-muted">{label}</dt>
      <dd
        className={`max-w-[12rem] break-words text-right text-ink ${
          mono ? 'font-mono text-[11px]' : ''
        }`}
      >
        {value}
      </dd>
    </div>
  )
}
