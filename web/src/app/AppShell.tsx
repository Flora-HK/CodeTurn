import { Link, Outlet } from '@tanstack/react-router'
import { Activity, CircleDot, TerminalSquare } from 'lucide-react'

import { OperatorTokenDialog } from '../features/auth/OperatorTokenDialog'

export function AppShell() {
  return (
    <div className="min-h-screen">
      <a className="skip-link" href="#main-content">
        Skip to run console
      </a>
      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-[#08101f]/92 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-[1600px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-5">
            <Link to="/runs" className="flex min-w-0 items-center gap-3" aria-label="RepairPilot runs">
              <span className="grid size-9 shrink-0 place-items-center border border-emerald-400/35 bg-emerald-400/10 text-emerald-300">
                <TerminalSquare className="size-5" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold tracking-wide text-slate-100">
                  RepairPilot
                </span>
                <span className="block font-mono text-[10px] uppercase tracking-[0.2em] text-slate-500">
                  Run console
                </span>
              </span>
            </Link>
            <nav aria-label="Primary navigation" className="hidden sm:block">
              <Link
                to="/runs"
                className="inline-flex items-center gap-2 px-3 py-2 text-sm text-slate-400 transition hover:text-slate-100"
                activeProps={{ className: 'text-slate-100' }}
              >
                <Activity className="size-4" aria-hidden="true" />
                Runs
              </Link>
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-2 font-mono text-[11px] text-slate-500 md:flex">
              <CircleDot className="size-3 text-emerald-400" aria-hidden="true" />
              local workspace
            </span>
            <OperatorTokenDialog />
          </div>
        </div>
      </header>
      <main id="main-content" className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-8">
        <Outlet />
      </main>
    </div>
  )
}
