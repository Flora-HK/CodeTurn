import { createRootRoute, createRoute, createRouter } from '@tanstack/react-router'

import { AppShell } from './app/AppShell'
import { SessionEntryPage } from './features/sessions/SessionEntryPage'
import { SessionPage } from './features/sessions/SessionPage'
import { SessionsPage } from './features/sessions/SessionsPage'
import { ObservabilityPage } from './features/observability/ObservabilityPage'

const rootRoute = createRootRoute({ component: AppShell })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: SessionEntryPage,
})

const sessionsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/sessions',
  component: SessionsPage,
})

const sessionRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/sessions/$sessionId',
  component: SessionPage,
})

const observabilityRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/observability',
  component: ObservabilityPage,
})

const routeTree = rootRoute.addChildren([
  indexRoute,
  sessionsRoute,
  sessionRoute,
  observabilityRoute,
])

export const router = createRouter({
  routeTree,
  defaultPreload: 'intent',
  scrollRestoration: true,
})

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
