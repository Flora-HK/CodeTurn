import { CheckCircle2, CircleDashed, LoaderCircle, Pause, ShieldAlert, XCircle } from 'lucide-react'

import type { TurnStatus } from '../api/types'
import { cn } from '../lib/cn'
import { turnStatusLabel } from '../lib/format'

const tones: Record<TurnStatus, { className: string; icon: typeof CircleDashed }> = {
  QUEUED: {
    className: 'border-[#70818c]/40 bg-[#70818c]/10 text-[#b8c4ca]',
    icon: CircleDashed,
  },
  RUNNING: {
    className: 'border-[#52a6a0]/50 bg-[#52a6a0]/10 text-[#80cbc5]',
    icon: LoaderCircle,
  },
  WAITING_APPROVAL: {
    className: 'border-[#e0a15c]/50 bg-[#e0a15c]/10 text-[#f0bd83]',
    icon: ShieldAlert,
  },
  COMPLETED: {
    className: 'border-[#8eb39d]/45 bg-[#8eb39d]/10 text-[#b4d0bd]',
    icon: CheckCircle2,
  },
  FAILED: {
    className: 'border-[#df735f]/50 bg-[#df735f]/10 text-[#f09a89]',
    icon: XCircle,
  },
  CANCELLED: {
    className: 'border-[#8a9aa5]/40 bg-[#8a9aa5]/10 text-[#b5c0c7]',
    icon: Pause,
  },
}

export function StatusBadge({ status }: { status: TurnStatus }) {
  const tone = tones[status]
  const Icon = tone.icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 border px-2.5 py-1 text-xs font-medium',
        tone.className,
      )}
    >
      <Icon className={cn('size-3.5', status === 'RUNNING' && 'animate-spin')} aria-hidden="true" />
      {turnStatusLabel(status)}
    </span>
  )
}
