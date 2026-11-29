import { Link, Outlet } from '@tanstack/react-router'
import { Braces, Radio } from 'lucide-react'

import { OperatorTokenDialog } from '../features/auth/OperatorTokenDialog'

export function AppShell() {
  return (
    <div className="min-h-screen">
      <a className="skip-link" href="#main-content">
        跳到会话内容
      </a>
      <header className="sticky top-0 z-30 border-b border-[#31414b]/80 bg-[#0c1116]/95 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-[1680px] items-center justify-between gap-5 px-4 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-6">
            <Link to="/sessions" className="flex min-w-0 items-center gap-3" aria-label="CodeTurn 会话">
              <span className="grid size-9 shrink-0 place-items-center border border-[#52a6a0]/45 bg-[#52a6a0]/10 text-[#87d2cc]">
                <Braces className="size-5" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block text-[15px] font-semibold tracking-[-0.01em] text-[#ece7db]">
                  CodeTurn
                </span>
                <span className="block text-[11px] text-[#84949e]">
                  session-first coding runtime
                </span>
              </span>
            </Link>
            <nav aria-label="主导航" className="hidden sm:block">
              <Link
                to="/sessions"
                className="inline-flex items-center gap-2 px-3 py-2 text-sm text-[#93a2ab] transition hover:text-[#ece7db]"
                activeProps={{ className: 'text-[#ece7db]' }}
              >
                <Radio className="size-4" aria-hidden="true" />
                会话
              </Link>
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-xs text-[#70818c] md:inline">
              Event 为核心 · Workspace 隔离
            </span>
            <OperatorTokenDialog />
          </div>
        </div>
      </header>
      <main
        id="main-content"
        className="mx-auto w-full max-w-[1680px] px-3 py-4 sm:px-5 sm:py-5 lg:px-7"
      >
        <Outlet />
      </main>
    </div>
  )
}
