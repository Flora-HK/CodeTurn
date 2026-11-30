import {
  Link,
  Outlet,
  useParams,
  useRouterState,
} from '@tanstack/react-router'

import { HistoryDrawer } from '../features/sessions/HistoryDrawer'
import { SessionRail } from '../features/sessions/SessionRail'

export function AppShell() {
  const { sessionId } = useParams({ strict: false }) as {
    sessionId?: string
  }
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  })

  return (
    <div className="h-dvh max-h-dvh bg-canvas text-ink">
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>
      <div className="grid h-full grid-cols-1 min-[1200px]:grid-cols-[248px_minmax(0,1fr)]">
        <aside className="hidden min-h-0 border-r border-line min-[1200px]:block">
          <SessionRail activeSessionId={sessionId} />
        </aside>
        <div className="flex h-full min-h-0 min-w-0 flex-col">
          <header className="flex min-h-14 items-center justify-between gap-3 border-b border-line bg-canvas px-3 min-[1200px]:hidden">
            <Link
              to="/"
              className="flex min-w-0 items-center gap-2 rounded-lg px-2"
              aria-label="CodeTurn 首页"
            >
              <span
                className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent-ui-soft font-mono text-xs font-semibold text-accent-ui"
                aria-hidden="true"
              >
                CT
              </span>
              <span className="truncate text-sm font-semibold">CodeTurn</span>
            </Link>
            <HistoryDrawer currentPath={pathname}>
              <SessionRail activeSessionId={sessionId} />
            </HistoryDrawer>
          </header>
          <main id="main-content" className="min-h-0 flex-1">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  )
}
