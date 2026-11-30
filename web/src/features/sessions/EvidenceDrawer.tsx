import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { type RefObject, useRef } from 'react'

import type { EventResponse, SessionDetailResponse } from '../../api/types'
import { EvidencePanel } from './EvidencePanel'
import { useMediaQuery } from './useMediaQuery'

export type EvidenceDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  triggerRef: RefObject<HTMLButtonElement | null>
  session: SessionDetailResponse
  events: EventResponse[]
  archiving: boolean
  onToggleArchive: () => void
  canCancel: boolean
  cancelling: boolean
  onCancel: () => void
}

export function EvidenceDrawer({
  open,
  onOpenChange,
  triggerRef,
  session,
  events,
  archiving,
  onToggleArchive,
  canCancel,
  cancelling,
  onCancel,
}: EvidenceDrawerProps) {
  const titleRef = useRef<HTMLHeadingElement>(null)
  const isWide = useMediaQuery('(min-width: 1280px)')
  const isDesktop = useMediaQuery('(min-width: 768px)')
  const mode = isWide ? 'push' : isDesktop ? 'overlay' : 'sheet'
  const modeClass =
    mode === 'push'
      ? 'h-full w-full border-l border-line min-[1280px]:w-[400px]'
      : mode === 'overlay'
        ? 'fixed inset-y-0 right-0 z-50 w-[min(400px,calc(100vw-2rem))] border-l border-line shadow-overlay-ui'
        : 'fixed inset-x-0 bottom-0 z-50 h-[55dvh] max-h-[calc(100dvh-1rem)] rounded-t-2xl border-t border-line shadow-overlay-ui'

  const content = (
    <Dialog.Content
      data-evidence-mode={mode}
      className={`flex min-h-0 flex-col bg-panel ${modeClass}`}
      onOpenAutoFocus={(event) => {
        event.preventDefault()
        titleRef.current?.focus()
      }}
      onCloseAutoFocus={(event) => {
        event.preventDefault()
        triggerRef.current?.focus()
      }}
    >
      <header className="flex min-h-14 items-center gap-3 border-b border-line px-4">
        <div className="min-w-0 flex-1">
          <Dialog.Title
            ref={titleRef}
            tabIndex={-1}
            className="text-sm font-semibold"
          >
            执行记录
          </Dialog.Title>
          <Dialog.Description className="mt-0.5 text-xs text-ink-muted">
            查看本轮执行、变更、测试与事件轨迹。
          </Dialog.Description>
        </div>
        <Dialog.Close asChild>
          <button
            type="button"
            className="icon-button"
            aria-label="关闭执行记录"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </Dialog.Close>
      </header>

      <EvidencePanel
        session={session}
        events={events}
        archiving={archiving}
        onToggleArchive={onToggleArchive}
        canCancel={canCancel}
        cancelling={cancelling}
        onCancel={onCancel}
      />
    </Dialog.Content>
  )

  return (
    <Dialog.Root
      modal={mode === 'sheet'}
      open={open}
      onOpenChange={onOpenChange}
    >
      {open && mode === 'push' ? content : null}
      {open && mode !== 'push' ? (
        <Dialog.Portal>
          {mode === 'sheet' ? (
            <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim-ui" />
          ) : null}
          {content}
        </Dialog.Portal>
      ) : null}
    </Dialog.Root>
  )
}
