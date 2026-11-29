import { AlertTriangle, Inbox, LoaderCircle, RefreshCw } from 'lucide-react'

export function LoadingState({ label = '正在加载控制台数据' }: { label?: string }) {
  return (
    <div className="flex min-h-48 items-center justify-center gap-3 text-sm text-slate-400" role="status">
      <LoaderCircle className="size-5 animate-spin" aria-hidden="true" />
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
    <div className="flex min-h-48 flex-col items-center justify-center gap-4 border border-rose-400/20 bg-rose-400/[0.04] p-8 text-center">
      <AlertTriangle className="size-7 text-rose-300" aria-hidden="true" />
      <div>
        <h2 className="text-base font-semibold text-slate-100">当前视图加载失败</h2>
        <p className="mt-1 max-w-lg text-sm text-slate-400">{message}</p>
      </div>
      {onRetry ? (
        <button type="button" className="console-button" onClick={onRetry}>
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
    <div className="flex min-h-56 flex-col items-center justify-center gap-3 border border-dashed border-slate-700 bg-slate-950/25 p-8 text-center">
      <Inbox className="size-7 text-slate-500" aria-hidden="true" />
      <h2 className="text-base font-semibold text-slate-200">{title}</h2>
      <p className="max-w-md text-sm text-slate-500">{detail}</p>
    </div>
  )
}
