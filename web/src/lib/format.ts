import type { TurnStatus } from '../api/types'

const dateFormatter = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium',
  timeStyle: 'short',
})

const relativeFormatter = new Intl.RelativeTimeFormat('zh-CN', {
  numeric: 'auto',
})

export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? '—' : dateFormatter.format(date)
}

/**
 * 列表与消息里用相对时间，完整时间放在 title 属性里。
 * 超过一周回退到完整日期，避免「3 周前」这类模糊表达。
 */
export function formatRelativeTime(
  value: string | null,
  now: Date = new Date(),
): string {
  if (!value) return '—'
  const timestamp = new Date(value).valueOf()
  if (Number.isNaN(timestamp)) return '—'
  const diffSeconds = Math.round((timestamp - now.valueOf()) / 1000)
  const magnitude = Math.abs(diffSeconds)
  if (magnitude < 60) return '刚刚'
  if (magnitude < 3_600) {
    return relativeFormatter.format(Math.round(diffSeconds / 60), 'minute')
  }
  if (magnitude < 86_400) {
    return relativeFormatter.format(Math.round(diffSeconds / 3_600), 'hour')
  }
  if (magnitude < 604_800) {
    return relativeFormatter.format(Math.round(diffSeconds / 86_400), 'day')
  }
  return formatDateTime(value)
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
