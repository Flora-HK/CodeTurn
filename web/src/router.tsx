import { createRootRoute, createRoute, createRouter, redirect } from '@tanstack/react-router'

import { AppShell } from './app/AppShell'
import { RunDetailPage } from './features/runs/RunDetailPage'
import { RunsPage } from './features/runs/RunsPage'

const rootRoute = createRootRoute({ component: AppShell })

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  beforeLoad: () => {
    throw redirect({ to: '/runs' })
  },
})

const runsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/runs',
  component: RunsPage,
})

const runRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/runs/$runId',
  component: RunDetailPage,
})

const routeTree = rootRoute.addChildren([indexRoute, runsRoute, runRoute])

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
