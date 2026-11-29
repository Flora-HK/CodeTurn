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
          className="console-button console-button-quiet"
          aria-label="Operator token"
        >
          <KeyRound className="size-4" aria-hidden="true" />
          <span className="hidden sm:inline">Operator token</span>
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/75 backdrop-blur-sm" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,28rem)] -translate-x-1/2 -translate-y-1/2 border border-slate-700 bg-slate-900 p-6 shadow-2xl shadow-black/40">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Dialog.Title className="text-lg font-semibold text-slate-100">
                Operator authentication
              </Dialog.Title>
              <Dialog.Description className="mt-2 text-sm leading-6 text-slate-400">
                The token stays in this tab&apos;s session storage and is sent as a Bearer header.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button type="button" className="icon-button" aria-label="Close authentication dialog">
                <X className="size-4" aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          <label className="mt-6 block text-xs font-medium uppercase tracking-[0.12em] text-slate-400">
            Operator token
            <input
              className="console-input mt-2"
              type="password"
              autoComplete="off"
              value={value}
              onChange={(event) => setValue(event.target.value)}
              placeholder="Optional for loopback development"
            />
          </label>
          <div className="mt-6 flex justify-end gap-3">
            <Dialog.Close asChild>
              <button type="button" className="console-button console-button-quiet">
                Cancel
              </button>
            </Dialog.Close>
            <button type="button" className="console-button" onClick={save}>
              Save token
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
