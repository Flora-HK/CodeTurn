import { CheckCircle2, CircleDashed, LoaderCircle, Pause, ShieldAlert, XCircle } from 'lucide-react'

import type { TurnStatus } from '../api/types'
import { cn } from '../lib/cn'
import { turnStatusLabel } from '../lib/format'

const tones: Record<TurnStatus, { className: string; icon: typeof CircleDashed }> = {
  QUEUED: {
    className: 'border-line bg-panel-muted text-ink-muted',
    icon: CircleDashed,
  },
  RUNNING: {
    className: 'border-accent-ui bg-accent-ui-soft text-accent-ui',
    icon: LoaderCircle,
  },
  WAITING_APPROVAL: {
    className: 'border-warning-ui bg-panel text-warning-ui',
    icon: ShieldAlert,
  },
  COMPLETED: {
    className: 'border-success-ui bg-panel text-success-ui',
    icon: CheckCircle2,
  },
  FAILED: {
    className: 'border-danger-ui bg-panel text-danger-ui',
    icon: XCircle,
  },
  CANCELLED: {
    className: 'border-line bg-panel-muted text-ink-muted',
    icon: Pause,
  },
}

export function StatusBadge({ status }: { status: TurnStatus }) {
  const tone = tones[status]
  const Icon = tone.icon
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium',
        tone.className,
      )}
    >
      <Icon className={cn('size-3.5', status === 'RUNNING' && 'animate-spin')} aria-hidden="true" />
      {turnStatusLabel(status)}
    </span>
  )
}
