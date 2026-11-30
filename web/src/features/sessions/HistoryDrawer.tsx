import * as Dialog from '@radix-ui/react-dialog'
import { History, X } from 'lucide-react'
import { type ReactNode, useState } from 'react'

export function HistoryDrawer({
  children,
  currentPath,
}: {
  children: ReactNode
  currentPath: string
}) {
  const [open, setOpen] = useState(false)
  const [openedAtPath, setOpenedAtPath] = useState(currentPath)
  const visible = open && openedAtPath === currentPath

  return (
    <Dialog.Root
      open={visible}
      onOpenChange={(nextOpen) => {
        setOpenedAtPath(currentPath)
        setOpen(nextOpen)
      }}
    >
      <Dialog.Trigger asChild>
        <button type="button" className="ui-button-secondary">
          <History className="size-4" aria-hidden="true" />
          历史会话
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim-ui min-[768px]:bg-transparent" />
        <Dialog.Content className="fixed inset-y-0 left-0 z-50 flex w-[min(20rem,88vw)] flex-col bg-rail shadow-overlay-ui max-[767px]:w-screen">
          <Dialog.Title className="sr-only">历史会话</Dialog.Title>
          <Dialog.Description className="sr-only">
            选择新聊天或继续最近的会话。
          </Dialog.Description>
          <Dialog.Close asChild>
            <button
              type="button"
              className="icon-button absolute right-2 top-2 z-10"
              aria-label="关闭历史会话"
            >
              <X className="size-4" aria-hidden="true" />
            </button>
          </Dialog.Close>
          <div className="min-h-0 flex-1">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
