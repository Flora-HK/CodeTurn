import type { TurnStatus } from '../api/types'

const dateFormatter = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium',
  timeStyle: 'short',
})

export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? '—' : dateFormatter.format(date)
}

export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  const remaining = seconds % 60
  return remaining ? `${minutes}m ${remaining}s` : `${minutes}m`
}

export function shortId(value: string): string {
  return value.slice(0, 8)
}

export function turnStatusLabel(status: TurnStatus): string {
  return {
    QUEUED: '排队中',
    RUNNING: '执行中',
    WAITING_APPROVAL: '等待审批',
    COMPLETED: '已完成',
    FAILED: '失败',
    CANCELLED: '已停止',
  }[status]
}

export function testStatusLabel(status: string): string {
  return status.toLowerCase()
}
