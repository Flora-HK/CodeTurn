import { AlertTriangle, CheckCircle2, CircleDashed, LoaderCircle, ShieldAlert, XCircle } from 'lucide-react'

import type { RunStatus } from '../api/types'
import { cn } from '../lib/cn'
import { statusLabel } from '../lib/format'

const tones: Record<RunStatus, { className: string; icon: typeof CircleDashed }> = {
  CREATED: {
    className: 'border-slate-500/40 bg-slate-500/10 text-slate-300',
    icon: CircleDashed,
  },
  RUNNING: {
    className: 'border-sky-400/40 bg-sky-400/10 text-sky-300',
    icon: LoaderCircle,
  },
  WAITING_APPROVAL: {
    className: 'border-amber-400/40 bg-amber-400/10 text-amber-300',
    icon: ShieldAlert,
  },
  COMPLETED: {
    className: 'border-emerald-400/40 bg-emerald-400/10 text-emerald-300',
    icon: CheckCircle2,
  },
  FAILED: {
    className: 'border-rose-400/40 bg-rose-400/10 text-rose-300',
    icon: XCircle,
  },
  CANCELLED: {
    className: 'border-slate-400/30 bg-slate-400/10 text-slate-400',
    icon: AlertTriangle,
  },
}

export function StatusBadge({ status }: { status: RunStatus }) {
  const tone = tones[status]
  const Icon = tone.icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[11px] font-medium uppercase tracking-[0.08em]',
        tone.className,
      )}
    >
      <Icon className={cn('size-3.5', status === 'RUNNING' && 'animate-spin')} aria-hidden="true" />
      {statusLabel(status)}
    </span>
  )
}
