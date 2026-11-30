import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import type { SessionResponse } from '../../api/types'

export function RenameSessionDialog({
  session,
  open,
  onOpenChange,
  onRename,
  busy,
  error,
}: {
  session: SessionResponse
  open: boolean
  onOpenChange: (open: boolean) => void
  onRename: (title: string) => void
  busy: boolean
  error: string | null
}) {
  const [title, setTitle] = useState(session.title)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const normalized = title.trim()
    if (!normalized || busy) return
    onRename(normalized)
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim-ui" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,26rem)] -translate-x-1/2 -translate-y-1/2 rounded-xl border border-line bg-panel p-6 text-ink shadow-overlay-ui">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Dialog.Title className="text-base font-semibold">
                重命名会话
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-muted">
                新名称会显示在当前会话和最近会话列表中。
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button type="button" className="icon-button" aria-label="关闭重命名窗口">
                <X className="size-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>

          <form onSubmit={submit} className="mt-5">
            <label className="block text-sm font-medium">
              会话名称
              <input
                className="ui-input mt-2"
                value={title}
                maxLength={200}
                autoFocus
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <p className="mt-1 text-xs text-ink-muted">
              建议不超过 40 个中文字符。
            </p>

            {error ? (
              <p className="mt-3 text-sm text-danger-ui" role="alert">
                {error}
              </p>
            ) : null}

            <div className="mt-6 flex justify-end gap-3">
              <Dialog.Close asChild>
                <button type="button" className="ui-button-secondary">
                  取消
                </button>
              </Dialog.Close>
              <button
                type="submit"
                className="ui-button"
                disabled={busy || !title.trim()}
              >
                {busy ? '正在保存' : '保存名称'}
              </button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
