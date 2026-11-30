import * as Dialog from '@radix-ui/react-dialog'
import { KeyRound, X } from 'lucide-react'
import { useState } from 'react'

import { getOperatorToken, setOperatorToken } from '../../api/client'

export function OperatorTokenDialog() {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState(() => getOperatorToken())

  function save() {
    setOperatorToken(value)
    setOpen(false)
    window.location.reload()
  }

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="ui-button-secondary w-full"
          aria-label="操作员令牌"
        >
          <KeyRound className="size-4" aria-hidden="true" />
          <span className="hidden sm:inline">操作员令牌</span>
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim-ui" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,28rem)] -translate-x-1/2 -translate-y-1/2 rounded-xl border border-line bg-panel p-6 text-ink shadow-overlay-ui">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Dialog.Title className="text-lg font-semibold text-ink">
                操作员认证
              </Dialog.Title>
              <Dialog.Description className="mt-2 text-sm leading-6 text-ink-muted">
                令牌仅保存在当前标签页的会话存储中，并以 Bearer 请求头发送。
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button type="button" className="icon-button" aria-label="关闭认证窗口">
                <X className="size-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          <label className="mt-6 block text-xs font-medium text-ink-muted">
            操作员令牌
            <input
              className="ui-input mt-2"
              type="password"
              autoComplete="off"
              value={value}
              onChange={(event) => setValue(event.target.value)}
              placeholder="本机回环开发可留空"
            />
          </label>
          <div className="mt-6 flex justify-end gap-3">
            <Dialog.Close asChild>
              <button type="button" className="ui-button-secondary">
                取消
              </button>
            </Dialog.Close>
            <button type="button" className="ui-button" onClick={save}>
              保存令牌
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
