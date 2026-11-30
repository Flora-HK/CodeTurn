import { AlertTriangle, Inbox, LoaderCircle, RefreshCw } from 'lucide-react'

export function LoadingState({
  label = '正在加载',
}: {
  label?: string
}) {
  return (
    <div
      className="flex min-h-56 items-center justify-center gap-2 text-sm text-ink-muted"
      role="status"
    >
      <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="flex min-h-56 flex-col items-center justify-center gap-3 px-6 text-center">
      <AlertTriangle className="size-5 text-danger-ui" aria-hidden="true" />
      <div>
        <h2 className="text-base font-semibold">当前视图加载失败</h2>
        <p className="mt-1 max-w-lg text-sm leading-6 text-ink-muted" role="alert">
          {message}
        </p>
      </div>
      {onRetry ? (
        <button type="button" className="ui-button-secondary" onClick={onRetry}>
          <RefreshCw className="size-4" aria-hidden="true" />
          重试
        </button>
      ) : null}
    </div>
  )
}

export function EmptyState({
  title,
  detail,
}: {
  title: string
  detail: string
}) {
  return (
    <div className="flex min-h-56 flex-col items-center justify-center gap-2 px-6 text-center">
      <Inbox className="size-5 text-ink-muted" aria-hidden="true" />
      <h2 className="text-base font-semibold">{title}</h2>
      <p className="max-w-md text-sm leading-6 text-ink-muted">{detail}</p>
    </div>
  )
}
