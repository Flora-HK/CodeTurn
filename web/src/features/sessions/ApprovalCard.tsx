import { Check, FileWarning, ShieldAlert, X } from 'lucide-react'

import type { TurnResponse } from '../../api/types'

export function ApprovalCard({
  turn,
  busy,
  onDecision,
}: {
  turn: TurnResponse
  busy: boolean
  onDecision: (decision: 'APPROVE' | 'DENY') => void
}) {
  const pending = turn.pending_approval
  if (!pending) return null
  return (
    <section
      className="rounded-xl border border-warning-ui bg-panel p-4"
      aria-label="工具审批"
    >
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-panel-muted text-warning-ui">
          <ShieldAlert className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-ink">
            需要批准 <span className="font-mono text-warning-ui">{pending.tool_name}</span>
          </p>
          <p className="mt-1 text-xs leading-5 text-ink-muted">{pending.reason}</p>
          <div className="mt-3 flex items-start gap-2 rounded-lg bg-panel-muted p-3 text-[11px] text-ink-muted">
            <FileWarning className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span className="min-w-0 break-words font-mono">
              {JSON.stringify(pending.arguments_preview, null, 2)}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap gap-3">
            <button
              type="button"
              className="ui-button ui-button-small"
              disabled={busy}
              onClick={() => onDecision('APPROVE')}
            >
              <Check className="size-4" aria-hidden="true" />
              批准并执行
            </button>
            <button
              type="button"
              className="ui-button-secondary ui-button-small"
              disabled={busy}
              onClick={() => onDecision('DENY')}
            >
              <X className="size-4" aria-hidden="true" />
              拒绝
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}
