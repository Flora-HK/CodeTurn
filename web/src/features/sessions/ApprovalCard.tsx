import { useState } from 'react'
import { Check, FileWarning, ShieldAlert, X } from 'lucide-react'

import type { TurnResponse } from '../../api/types'

export function ApprovalCard({
  turn,
  busy,
  decisionFailed = false,
  onDecision,
}: {
  turn: TurnResponse
  busy: boolean
  decisionFailed?: boolean
  onDecision: (decision: 'APPROVE' | 'DENY') => void
}) {
  const pending = turn.pending_approval
  const [submittedApprovalId, setSubmittedApprovalId] = useState<string | null>(
    null,
  )

  if (!pending) return null
  const decisionLocked =
    busy ||
    (submittedApprovalId === pending.approval_id && !decisionFailed)
  const preview = pending.arguments_preview
  const patchBytes =
    typeof preview.patch_bytes === 'number' ? preview.patch_bytes : null
  const changedPaths = Array.isArray(preview.changed_paths)
    ? preview.changed_paths.filter(
        (item): item is string => typeof item === 'string',
      )
    : []
  return (
    <section
      className="rounded-xl border border-warning-ui-line border-l-4 border-l-warning-ui bg-panel p-4 shadow-raised-ui"
      aria-label="工具审批"
    >
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-warning-ui-soft text-warning-ui">
          <ShieldAlert className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-ink">
            需要批准 <span className="font-mono text-warning-ui">{pending.tool_name}</span>
          </p>
          <p className="mt-1 text-xs leading-5 text-ink-muted">{pending.reason}</p>
          {changedPaths.length > 0 || patchBytes !== null ? (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {changedPaths.length > 0 ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel px-2.5 py-1 text-xs text-ink">
                  <FileWarning
                    className="size-3.5 text-warning-ui"
                    aria-hidden="true"
                  />
                  {changedPaths.length} 个文件
                </span>
              ) : null}
              {patchBytes !== null ? (
                <span className="inline-flex items-center rounded-full border border-line bg-panel px-2.5 py-1 text-xs tabular-nums text-ink">
                  {patchBytes} 字节
                </span>
              ) : null}
              {changedPaths.slice(0, 3).map((path) => (
                <span
                  key={path}
                  className="inline-flex items-center rounded-full border border-line bg-panel px-2.5 py-1 font-mono text-[11px] text-ink"
                >
                  {path}
                </span>
              ))}
            </div>
          ) : null}
          <details className="mt-3 text-xs text-ink-muted">
            <summary className="flex min-h-ctl cursor-pointer items-center">
              查看完整参数
            </summary>
            <pre className="mt-1 overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-panel-muted p-3 font-mono text-[11px] leading-5 text-ink">
              {JSON.stringify(preview, null, 2)}
            </pre>
          </details>
          <div className="mt-3 flex flex-wrap gap-3">
            <button
              type="button"
              className="ui-button ui-button-small"
              disabled={decisionLocked}
              onClick={() => {
                setSubmittedApprovalId(pending.approval_id)
                onDecision('APPROVE')
              }}
            >
              <Check className="size-4" aria-hidden="true" />
              批准并执行
            </button>
            <button
              type="button"
              className="ui-button-secondary ui-button-small"
              disabled={decisionLocked}
              onClick={() => {
                setSubmittedApprovalId(pending.approval_id)
                onDecision('DENY')
              }}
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
