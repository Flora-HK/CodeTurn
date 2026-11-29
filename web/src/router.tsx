import { createRootRoute, createRoute, createRouter, redirect } from '@tanstack/react-router'

import { AppShell } from './app/AppShell'
import { SessionPage } from './features/sessions/SessionPage'
import { SessionsPage } from './features/sessions/SessionsPage'

const rootRoute = createRootRoute({ component: AppShell })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  beforeLoad: () => {
    throw redirect({ to: '/sessions' })
  },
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

const routeTree = rootRoute.addChildren([indexRoute, sessionsRoute, sessionRoute])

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
