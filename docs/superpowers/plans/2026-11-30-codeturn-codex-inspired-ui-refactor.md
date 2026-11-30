# CodeTurn Codex-inspired UI Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor the CodeTurn React workbench into a focused Session conversation surface with a light navigation rail, inline approvals, turn-level activity summaries, and an adaptive evidence drawer without changing runtime or API contracts.

**Architecture:** Keep the existing TanStack Query data flow and mutation handlers. Add frontend-only presentation state for restored sessions, theme preferences, navigation drawers, evidence drawers, and collapsed Turn events; every derived summary reads the existing `MessageResponse` and `EventResponse` collections and retains the original events in an expandable view.

**Tech Stack:** React 19, TypeScript 5.9, Vite 8, TanStack Router/Query, Tailwind CSS 4, existing Radix Dialog/Tabs/Tooltip dependencies, Vitest/Testing Library, Playwright, axe-core.

**Spec:** `docs/superpowers/specs/2026-11-30-codeturn-codex-inspired-ui-design.md`

## Global Constraints

- This is an L1 frontend refactor. Do not modify `src/codeturn`, the public API, SSE framing, Event/Approval schemas, database models, workspace lifecycle, or authentication semantics.
- Use only the existing API and frontend state. Do not add backend fields or invent missing evidence.
- Preserve send, cancel, approval, archive, unarchive, Budget, Changes, Tests, Artifact, Trace, loading, retry, and reconnect behavior.
- Use the approved “focused conversation” layout: a `248px` Session Rail plus one main work area.
- Default evidence is closed. At `>=1280px` use a `400px` inline drawer; at `768–1279px` overlay the main work area without a full-screen scrim; below `768px` use a modal bottom Sheet at approximately `55dvh`.
- Approval stays inline above the Composer and is never hidden by the evidence drawer.
- `/` restores the most recently opened valid active session, otherwise restores the newest active session, otherwise goes to `/sessions`; restore navigation uses `replace: true`.
- Theme values are `system | dark | light`; the localStorage key is exactly `codeturn.theme`; the first-use default is `system`.
- Use system Sans fonts with Chinese fallbacks, existing JetBrains Mono for code-like content, approximately `14px / 1.5` body text, and no text below `11px`.
- Use radius values `8px`, `12px`, and `16px`; reserve shadows for overlays; use no decorative grid, glow, cyan borders, or industrial status chrome.
- Use semantic color tokens only. New raw hex colors are allowed only in `web/src/index.css` token declarations and the document theme-color metadata.
- Every interactive target is at least `44px × 44px`, every icon-only control has an accessible name, and focus remains visible in both themes.
- Respect `prefers-reduced-motion`; drawer motion is `120–180ms`.
- Do not copy Codex trademarks, images, font files, proprietary components, or signature visual assets.
- All visible frontend copy, including headings, buttons, labels, empty states, errors, validation messages, and tool summaries, must be written in Chinese. Code identifiers, test names, and development documentation may remain in English.
- Do not read, modify, delete, stage, or commit `.superpowers/`; it is the user’s local visual reference.
- Do not add dependencies. Remove the now-unused IBM Plex Sans package and import; keep the existing mono package and Radix packages.
- Each task must leave `web` buildable. Run the affected checks before moving to the next task.

## Workflow and Risk Record

`docs/engineering/development-workflow.md` classifies this as **L1** because it is a user-visible frontend capability and does not cross an L2 contract, state-machine, persistence, sandbox, or API boundary.

The project workflow normally says L1 work does not create a separate plan. The user explicitly requested this implementation plan and a review checkpoint, so this file is a coordination artifact rather than an ADR or a new design source. The approved spec remains the visual source of truth.

Primary risks:

1. Route restoration can cause loops or trap Back navigation if it uses push redirects.
2. Radix Dialog focus behavior differs between non-modal desktop drawers and modal mobile Sheets.
3. Grouping events by Turn can accidentally hide events if orphan or non-visible event types are dropped.
4. A fixed mobile composer or bottom Sheet can hide focused controls.
5. Migrating 184 direct color/status usages can leave inconsistent light/dark contrast.
6. Existing E2E assertions depend on evidence being permanently visible; tests must be updated to assert the new on-demand behavior without weakening behavioral coverage.

## Preflight After User Approval

- [ ] Create `task/root/2026-11-30-codeturn-ui-refactor` from the current synchronized `main`.
- [ ] Confirm `git status --short` still shows `.superpowers/` only as an untracked local visual directory; never stage it.
- [ ] Run the current baseline checks before edits: `pnpm --dir web lint`, `pnpm --dir web test`, and `pnpm --dir web build`.
- [ ] Commit the approved spec and this plan separately from code so implementation commits stay focused:

```powershell
git add docs/superpowers/specs/2026-11-30-codeturn-codex-inspired-ui-design.md docs/superpowers/plans/2026-11-30-codeturn-codex-inspired-ui-refactor.md
git commit -m "[root] docs: 批准 CodeTurn 专注式工作台设计"
```

- [ ] Start Task 1 only after the baseline result and the staged file list contain no `.superpowers/` path.

## File Structure

| Area | Files | Responsibility |
|---|---|---|
| Theme foundation | `web/src/index.css`, `web/src/main.tsx`, `web/index.html`, `web/src/theme/theme.ts`, `web/src/theme/ThemeProvider.tsx`, `web/src/theme/ThemeToggle.tsx` | Semantic tokens, system/manual theme selection, typography, focus, and motion defaults |
| Application shell | `web/src/app/AppShell.tsx`, `web/src/features/sessions/SessionRail.tsx`, `web/src/features/sessions/SessionIndex.tsx`, `web/src/features/sessions/HistoryDrawer.tsx`, `web/src/features/auth/OperatorTokenDialog.tsx` | Two-layer desktop shell, persistent rail, narrow-screen history drawer, theme/operator controls |
| Entry and restoration | `web/src/router.tsx`, `web/src/features/sessions/SessionEntryPage.tsx`, `web/src/features/sessions/SessionsPage.tsx`, `web/src/features/sessions/session-preference.ts` | Recent-session restoration, replace navigation, focused new-task page |
| Conversation surface | `web/src/features/sessions/SessionPage.tsx`, `web/src/features/sessions/SessionHeader.tsx`, `web/src/features/sessions/ChatStream.tsx`, `web/src/features/sessions/TurnActivitySummary.tsx`, `web/src/features/sessions/session-turns.ts`, `web/src/features/sessions/ApprovalCard.tsx` | Header, Composer, inline approval, Turn grouping, collapsed activity summary |
| Evidence surface | `web/src/features/sessions/EvidenceDrawer.tsx`, `web/src/features/sessions/EvidencePanel.tsx`, `web/src/features/sessions/useMediaQuery.ts`, `web/src/features/sessions/session-evidence.ts` | Responsive drawer/Sheet, four tabs, focus lifecycle, evidence derivation |
| Evidence panels | `web/src/features/sessions/ArtifactPanel.tsx`, `BudgetPanel.tsx`, `SessionChanges.tsx`, `TestsPanel.tsx`, `ToolTrace.tsx`, `TracePanel.tsx`, `CompactionNode.tsx` | Tokenized existing evidence with complete raw-event and diff/test detail access |
| Shared states | `web/src/components/AsyncState.tsx`, `web/src/components/StatusBadge.tsx` | Low-noise loading, empty, error, status, retry, and contrast-safe presentation |
| Tests | `web/tests/*.test.tsx`, `web/tests/e2e/session-workbench.spec.ts` | Unit/component regression coverage, responsive/theme screenshots, axe and focus tests |

## Task 1: Theme Foundation and Visual Tokens

**Files:**
- Create: `web/src/theme/theme.ts`
- Create: `web/src/theme/ThemeProvider.tsx`
- Create: `web/src/theme/ThemeToggle.tsx`
- Modify: `web/src/index.css:1-229`
- Modify: `web/src/main.tsx`
- Modify: `web/index.html`
- Modify: `web/package.json`
- Modify: `web/pnpm-lock.yaml`
- Test: `web/tests/theme.test.tsx`

**Interfaces:**
- Produces: `type ThemePreference = 'system' | 'dark' | 'light'`
- Produces: `type ResolvedTheme = 'dark' | 'light'`
- Produces: `THEME_STORAGE_KEY: 'codeturn.theme'`
- Produces: `readThemePreference(): ThemePreference`
- Produces: `resolveTheme(preference: ThemePreference, systemDark: boolean): ResolvedTheme`
- Produces: `applyTheme(theme: ResolvedTheme): void`
- Produces: `initializeTheme(): ThemePreference`
- Produces: `ThemeProvider({ children }: PropsWithChildren)`
- Produces: `useTheme(): { preference: ThemePreference; resolvedTheme: ResolvedTheme; setPreference(value: ThemePreference): void }`

- [ ] **Step 1: Write failing theme behavior tests**

```tsx
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'

import { ThemeProvider, useTheme } from '../src/theme/ThemeProvider'
import { readThemePreference, resolveTheme } from '../src/theme/theme'

function Probe() {
  const { preference, resolvedTheme, setPreference } = useTheme()
  return (
    <button
      onClick={() => setPreference(preference === 'system' ? 'light' : 'dark')}
    >
      {preference}:{resolvedTheme}
    </button>
  )
}

describe('theme system', () => {
  beforeEach(() => {
    localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
  })

  it('uses system as the first preference and resolves it from matchMedia', () => {
    expect(readThemePreference()).toBe('system')
    expect(resolveTheme('system', true)).toBe('dark')
    expect(resolveTheme('system', false)).toBe('light')
  })

  it('persists a manual choice and applies it to the root element', async () => {
    const user = userEvent.setup()
    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    )

    await user.click(screen.getByRole('button'))
    expect(localStorage.getItem('codeturn.theme')).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })
})
```

- [ ] **Step 2: Run the test and verify the theme modules are missing**

Run: `pnpm --dir web test -- tests/theme.test.tsx`

Expected: FAIL because `../src/theme/ThemeProvider` and `../src/theme/theme` do not exist.

- [ ] **Step 3: Implement the pure preference helpers**

```ts
export const THEME_STORAGE_KEY = 'codeturn.theme'
export type ThemePreference = 'system' | 'dark' | 'light'
export type ResolvedTheme = 'dark' | 'light'

export function readThemePreference(): ThemePreference {
  const value = window.localStorage.getItem(THEME_STORAGE_KEY)
  return value === 'dark' || value === 'light' || value === 'system'
    ? value
    : 'system'
}

export function resolveTheme(
  preference: ThemePreference,
  systemDark: boolean,
): ResolvedTheme {
  return preference === 'system' ? (systemDark ? 'dark' : 'light') : preference
}

export function applyTheme(theme: ResolvedTheme): void {
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme
}

export function initializeTheme(): ThemePreference {
  const preference = readThemePreference()
  applyTheme(
    resolveTheme(
      preference,
      window.matchMedia('(prefers-color-scheme: dark)').matches,
    ),
  )
  return preference
}
```

- [ ] **Step 4: Implement the provider and accessible three-option toggle**

`ThemeProvider` reads the preference once, subscribes to `matchMedia('(prefers-color-scheme: dark)')`, calls `applyTheme()` whenever the resolved theme changes, and stores every selected valid value in `localStorage`. `main.tsx` calls `initializeTheme()` before `createRoot()` so the first paint uses the stored or system theme. `ThemeToggle` is a visibly labeled native `<select>` with options `跟随系统`, `深色`, and `浅色`, a minimum height of `44px`, and change handling through `setPreference`.

```tsx
<label className="flex min-h-11 items-center gap-2 text-xs text-ink-muted">
  <span>主题</span>
  <select
    aria-label="主题"
    className="min-h-11 rounded-lg bg-transparent text-ink"
    value={preference}
    onChange={(event) =>
      setPreference(event.target.value as ThemePreference)
    }
  >
    <option value="system">跟随系统</option>
    <option value="dark">深色</option>
    <option value="light">浅色</option>
  </select>
</label>
```

- [ ] **Step 5: Replace the global CSS with semantic tokens**

Use these starting values in `web/src/index.css`; verify every final foreground/background pair with axe and keep them in the token layer:

```css
:root,
:root[data-theme='light'] {
  --color-bg: #f7f7f4;
  --color-sidebar: #f1f1ed;
  --color-surface: #ffffff;
  --color-surface-muted: #ecedea;
  --color-text: #1e2320;
  --color-text-muted: #5d6660;
  --color-border: #d6dad5;
  --color-accent: #4e725e;
  --color-accent-soft: #e5eee8;
  --color-success: #3f7056;
  --color-warning: #855b25;
  --color-danger: #a34239;
  --color-focus: #527b64;
  --color-scrim: rgb(0 0 0 / 0.35);
  color-scheme: light;
}

:root[data-theme='dark'] {
  --color-bg: #111412;
  --color-sidebar: #151815;
  --color-surface: #1b1f1c;
  --color-surface-muted: #232824;
  --color-text: #e9ece8;
  --color-text-muted: #9aa49c;
  --color-border: #363d37;
  --color-accent: #8fb39c;
  --color-accent-soft: #25342a;
  --color-success: #8dbb9d;
  --color-warning: #d0a66f;
  --color-danger: #df9087;
  --color-focus: #a0c9ae;
  --color-scrim: rgb(0 0 0 / 0.55);
  color-scheme: dark;
}

@theme inline {
  --color-canvas: var(--color-bg);
  --color-rail: var(--color-sidebar);
  --color-panel: var(--color-surface);
  --color-panel-muted: var(--color-surface-muted);
  --color-ink: var(--color-text);
  --color-ink-muted: var(--color-text-muted);
  --color-line: var(--color-border);
  --color-accent-ui: var(--color-accent);
  --color-accent-ui-soft: var(--color-accent-soft);
  --color-success-ui: var(--color-success);
  --color-warning-ui: var(--color-warning);
  --color-danger-ui: var(--color-danger);
  --color-focus-ui: var(--color-focus);
  --color-scrim-ui: var(--color-scrim);
}
```

Set the system Sans stack to `ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif`. Keep JetBrains Mono only for paths, IDs, commands, diffs, and traces. Remove the radial gradients, grid background, cyan focus color, and IBM Plex import. Replace shared control classes with token-based `ui-button`, `ui-button-secondary`, `icon-button`, `segmented-button`, `ui-input`, and `skip-link` classes; all buttons and inputs have a minimum height of `44px`.

- [ ] **Step 6: Wrap the router and remove the unused IBM Plex dependency**

```tsx
initializeTheme()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </ThemeProvider>
  </StrictMode>,
)
```

Run: `pnpm --dir web remove @fontsource-variable/ibm-plex-sans`

Update `web/index.html` so the meta description names the session workbench rather than a monitoring console and keep `lang="zh-CN"`, `page-type=software`, and `site-kind=software`.

- [ ] **Step 7: Verify and commit**

Run:

```powershell
pnpm --dir web test -- tests/theme.test.tsx
pnpm --dir web lint
pnpm --dir web build
```

Expected: all three commands pass.

```powershell
git add web/src/theme web/src/index.css web/src/main.tsx web/index.html web/package.json web/pnpm-lock.yaml web/tests/theme.test.tsx
git commit -m "[root] refactor: 建立 CodeTurn 主题与语义视觉令牌"
```

## Task 2: Application Shell, Session Rail, and Narrow Navigation

**Files:**
- Modify: `web/src/app/AppShell.tsx:1-55`
- Create: `web/src/features/sessions/SessionRail.tsx`
- Create: `web/src/features/sessions/HistoryDrawer.tsx`
- Modify: `web/src/features/sessions/SessionIndex.tsx:1-107`
- Modify: `web/src/features/auth/OperatorTokenDialog.tsx:1-72`
- Test: `web/tests/e2e/session-workbench.spec.ts`

**Interfaces:**
- Produces: `SessionRail({ mode: 'permanent' | 'drawer' })`
- Produces: `HistoryDrawer({ trigger: ReactNode })`
- `SessionIndex` keeps `({ activeSessionId }: { activeSessionId?: string })` and owns the existing `listSessions()` query, but renders a borderless list suitable for either rail context.

- [ ] **Step 1: Add the shell E2E assertions before changing layout**

```ts
test('uses a persistent rail on wide screens and a history drawer below 1200px', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/sessions')
  await expect(page.getByRole('navigation', { name: '会话导航' })).toBeVisible()
  await expect(page.getByRole('button', { name: '历史会话' })).toBeHidden()

  await page.setViewportSize({ width: 1024, height: 768 })
  await expect(page.getByRole('button', { name: '历史会话' })).toBeVisible()
  await page.getByRole('button', { name: '历史会话' }).click()
  await expect(page.getByRole('dialog', { name: '历史会话' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: '历史会话' })).toBeFocused()
})
```

- [ ] **Step 2: Run the new test and verify the old global header fails it**

Run: `pnpm --dir web test:e2e -- --grep "persistent rail"`

Expected: FAIL because the current shell has a global header and no `历史会话` button.

- [ ] **Step 3: Rebuild `AppShell` as a two-layer full-height shell**

```tsx
export function AppShell() {
  return (
    <div className="min-h-dvh bg-canvas text-ink">
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>
      <div className="grid min-h-dvh grid-rows-[1fr] min-[1200px]:grid-cols-[248px_minmax(0,1fr)]">
        <div className="hidden min-h-0 min-[1200px]:block">
          <SessionRail mode="permanent" />
        </div>
        <div className="flex min-h-dvh min-w-0 flex-col">
          <MobileShellBar />
          <main id="main-content" className="min-h-0 flex-1">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  )
}
```

`MobileShellBar` is visible below `1200px`, is no taller than `56px`, contains the CodeTurn text mark and a `44px` “历史会话” button, and does not duplicate project title or session status.

- [ ] **Step 4: Implement the rail and reusable navigation content**

`SessionRail` renders a `<nav aria-label="会话导航">` containing:

1. A compact CodeTurn wordmark and non-branded geometric mark.
2. A full-width `新建任务` link to `/sessions`.
3. `SessionIndex` in a `min-h-0 flex-1 overflow-y-auto` region.
4. `ThemeToggle` and `OperatorTokenDialog` in a bottom utility section separated by a low-contrast line.

The permanent rail uses `bg-rail` and `border-r border-line`; the drawer uses the same content without a second logo header. No session list item uses a full border. A selected item uses `bg-panel-muted text-ink` and `aria-current="page"`.

- [ ] **Step 5: Refactor `SessionIndex` into the approved two-view list**

- Keep `ACTIVE` and `ARCHIVED` views only.
- Sort each visible list by descending `updated_at`.
- Show title, mode (`普通会话` or repository ref), updated time, and archive state.
- Keep the list scroll independent of the main work area.
- Use at least `56px` row height and `11px` minimum metadata text.
- Loading, empty, and retry states use compact inline layouts rather than full-screen cards.
- Empty active view includes a `新建任务` link.

```tsx
const visible = useMemo(
  () =>
    [...(query.data ?? [])]
      .filter((session) => session.status === view)
      .sort((left, right) => right.updated_at.localeCompare(left.updated_at)),
  [query.data, view],
)
```

- [ ] **Step 6: Implement the narrow history drawer**

Use the existing `@radix-ui/react-dialog` package. At `768–1199px` show a `320px` left overlay with no page scrim; below `768px` use a full-height edge Sheet. Keep Radix’s modal focus trap, Escape close, close button accessible name, and automatic focus return to the trigger.

```tsx
<Dialog.Root>
  <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>
  <Dialog.Portal>
    <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim-ui min-[768px]:bg-transparent" />
    <Dialog.Content className="fixed inset-y-0 left-0 z-50 w-[min(20rem,88vw)] bg-rail shadow-xl">
      <Dialog.Title className="sr-only">历史会话</Dialog.Title>
      <SessionRail mode="drawer" />
      <Dialog.Close
        className="icon-button absolute right-2 top-2"
        aria-label="关闭历史会话"
      >
        <X aria-hidden="true" />
      </Dialog.Close>
    </Dialog.Content>
  </Dialog.Portal>
</Dialog.Root>
```

On a mobile screen the Sheet fills the viewport height and keeps internal list scrolling. Theme and operator controls remain reachable at its bottom.

- [ ] **Step 7: Tokenize the operator dialog and verify the slice**

Replace hard-coded slate colors with `surface`, `ink`, `ink-muted`, `line`, `focus`, and `danger` tokens. Keep token names, `type="password"`, current sessionStorage behavior, reload-on-save behavior, and accessible labels unchanged.

Run:

```powershell
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e -- --grep "persistent rail"
```

Expected: all commands pass and the initial 1440×900 view has only the rail and one main work area.

```powershell
git add web/src/app/AppShell.tsx web/src/features/sessions/SessionRail.tsx web/src/features/sessions/HistoryDrawer.tsx web/src/features/sessions/SessionIndex.tsx web/src/features/auth/OperatorTokenDialog.tsx web/tests/e2e/session-workbench.spec.ts
git commit -m "[root] refactor: 建立专注式会话外壳与历史导航"
```

## Task 3: Session Restoration and Focused New-Task Page

**Files:**
- Create: `web/src/features/sessions/session-preference.ts`
- Create: `web/src/features/sessions/SessionEntryPage.tsx`
- Modify: `web/src/router.tsx:1-41`
- Modify: `web/src/features/sessions/SessionsPage.tsx:1-199`
- Modify: `web/src/features/sessions/SessionPage.tsx:1-213`
- Test: `web/tests/session-preference.test.ts`
- Test: `web/tests/e2e/session-workbench.spec.ts`

**Interfaces:**
- Produces: `LAST_SESSION_STORAGE_KEY: 'codeturn.last-session'`
- Produces: `pickRestorableSession(lastSessionId: string | null, sessions: SessionResponse[]): SessionResponse | null`
- Produces: `rememberLastSession(sessionId: string): void`
- `SessionEntryPage` consumes only `listSessions()` and TanStack navigation.

- [ ] **Step 1: Write failing restoration tests**

```ts
import { describe, expect, it } from 'vitest'

import type { SessionResponse } from '../src/api/types'
import { pickRestorableSession } from '../src/features/sessions/session-preference'

const base = {
  mode: 'CHAT' as const,
  repository_ref: null,
  base_commit: null,
  workspace_state: null,
  status: 'ACTIVE' as const,
  active_turn_id: null,
  session_context_artifact_id: null,
  last_event_sequence: 0,
  version: 1,
  created_at: '2026-11-30T08:00:00Z',
}

const sessions: SessionResponse[] = [
  { ...base, id: 'old', title: 'Old', updated_at: '2026-11-30T09:00:00Z' },
  { ...base, id: 'new', title: 'New', updated_at: '2026-11-30T10:00:00Z' },
  {
    ...base,
    id: 'archived',
    title: 'Archived',
    status: 'ARCHIVED',
    updated_at: '2026-11-30T11:00:00Z',
  },
]

describe('pickRestorableSession', () => {
  it('prefers the last valid active session', () => {
    expect(pickRestorableSession('old', sessions)?.id).toBe('old')
  })

  it('falls back to the newest active session', () => {
    expect(pickRestorableSession('missing', sessions)?.id).toBe('new')
  })

  it('does not restore an archived session', () => {
    expect(pickRestorableSession('archived', sessions)?.id).toBe('new')
  })
})
```

- [ ] **Step 2: Run the helper test and verify it fails**

Run: `pnpm --dir web test -- tests/session-preference.test.ts`

Expected: FAIL because `session-preference.ts` does not exist.

- [ ] **Step 3: Implement the pure selection and persistence helpers**

```ts
export const LAST_SESSION_STORAGE_KEY = 'codeturn.last-session'

export function pickRestorableSession(
  lastSessionId: string | null,
  sessions: SessionResponse[],
): SessionResponse | null {
  const active = sessions
    .filter((session) => session.status === 'ACTIVE')
    .sort((left, right) => right.updated_at.localeCompare(left.updated_at))
  return (
    active.find((session) => session.id === lastSessionId) ??
    active.at(0) ??
    null
  )
}

export function rememberLastSession(sessionId: string): void {
  window.localStorage.setItem(LAST_SESSION_STORAGE_KEY, sessionId)
}
```

- [ ] **Step 4: Implement `/` with one replace redirect**

Replace the unconditional `beforeLoad` redirect with a `SessionEntryPage` route component. It queries `['sessions']`, shows the lightweight loading state while pending, shows an inline retry on error, and navigates once after success:

```tsx
const destination = pickRestorableSession(
  window.localStorage.getItem(LAST_SESSION_STORAGE_KEY),
  query.data ?? [],
)
navigate({
  to: destination ? '/sessions/$sessionId' : '/sessions',
  ...(destination ? { params: { sessionId: destination.id } } : {}),
  replace: true,
})
```

Use a boolean ref guard so React Strict Mode cannot issue a second navigation. On a successful loaded `SessionPage`, call `rememberLastSession(session.id)` only when the session status is `ACTIVE`.

- [ ] **Step 5: Replace the new-task marketing panel**

`SessionsPage` renders one compact column with:

- `h1` text `新建任务`.
- A visible, associated `任务标题` label and input with `maxLength={200}`.
- An accessible `普通 / 仓库` segmented control using `aria-pressed`.
- In repository mode, a visible `仓库相对路径` label and input, plus `python -m pytest -q` as the current fixed test command summary.
- A primary `创建会话` button.
- Mutation failure text directly below the form with `role="alert"`.
- Up to three real recent active sessions from `listSessions()`, each a `44px` shortcut back to its session.

Keep the existing payload exactly:

```ts
mutation.mutate({
  mode,
  title: normalized,
  ...(mode === 'PROJECT'
    ? {
        repository_path: repositoryPath.trim(),
        test_command: ['python', '-m', 'pytest', '-q'],
      }
    : {}),
})
```

Keep create disabled for blank title, blank repository path in project mode, and in-flight submission. Do not add a second settings flow or invented repository data.

- [ ] **Step 6: Add an E2E restoration test**

```ts
test('restores the last valid active session with replace navigation', async ({
  page,
}) => {
  await page.route('**/api/v1/sessions', async (route) => {
    if (route.request().method() !== 'GET') return route.continue()
    await route.fulfill({
      json: [
        { id: 'old-id', title: 'Old', status: 'ACTIVE', updated_at: '2026-11-30T09:00:00Z', mode: 'CHAT', repository_ref: null, base_commit: null, workspace_state: null, active_turn_id: null, session_context_artifact_id: null, last_event_sequence: 0, version: 1, created_at: '2026-11-30T08:00:00Z' },
        { id: 'new-id', title: 'New', status: 'ACTIVE', updated_at: '2026-11-30T10:00:00Z', mode: 'CHAT', repository_ref: null, base_commit: null, workspace_state: null, active_turn_id: null, session_context_artifact_id: null, last_event_sequence: 0, version: 1, created_at: '2026-11-30T08:00:00Z' },
      ],
    })
  })
  await page.addInitScript(() =>
    localStorage.setItem('codeturn.last-session', 'old-id'),
  )
  await page.goto('/sessions')
  await page.goto('/')
  await expect(page).toHaveURL(/\/sessions\/old-id$/)
  await page.goBack()
  await expect(page).toHaveURL(/\/sessions$/)
})
```

Route the subsequent session-detail/events/artifact/stream requests with the same fixture shape used by the existing approval test so the test remains deterministic.

Add a second route-restoration test with an empty sessions response and assert that `/` lands on `/sessions` with the visible heading `新建任务`.

- [ ] **Step 7: Verify and commit**

Run:

```powershell
pnpm --dir web test -- tests/session-preference.test.ts
pnpm --dir web test:e2e -- --grep "restores the last valid active session"
pnpm --dir web lint
pnpm --dir web build
```

Expected: helper and E2E restoration tests pass; lint and build pass.

```powershell
git add web/src/features/sessions/session-preference.ts web/src/features/sessions/SessionEntryPage.tsx web/src/router.tsx web/src/features/sessions/SessionsPage.tsx web/src/features/sessions/SessionPage.tsx web/tests/session-preference.test.ts web/tests/e2e/session-workbench.spec.ts
git commit -m "[root] feat: 恢复最近会话并收敛新建任务体验"
```

## Task 4: Focused Conversation, Turn Summary, and Inline Composer

**Files:**
- Create: `web/src/features/sessions/session-turns.ts`
- Create: `web/src/features/sessions/TurnActivitySummary.tsx`
- Create: `web/src/features/sessions/SessionHeader.tsx`
- Modify: `web/src/features/sessions/ChatStream.tsx:1-205`
- Modify: `web/src/features/sessions/SessionPage.tsx`
- Modify: `web/src/features/sessions/ApprovalCard.tsx:1-60`
- Modify: `web/src/components/StatusBadge.tsx:1-48`
- Test: `web/tests/session-chat.test.tsx`
- Test: `web/tests/approval-card.test.tsx`

**Interfaces:**
- Produces: `groupConversation(messages, events): { turns: ConversationTurn[]; orphanEvents: EventResponse[] }`
- Produces: `type ConversationTurn = { turnId: string; sequence: number; messages: MessageResponse[]; events: EventResponse[] }`
- Produces: `summarizeTurn(events): { toolCount: number; text: string }`
- Produces: `TurnActivitySummary({ events }: { events: EventResponse[] })`
- Produces: `SessionHeader({ session, streamState, evidenceTriggerRef, evidenceOpen, onToggleEvidence })`
- `ChatStream` stops owning the project header and stream indicator; it renders grouped messages and activity within a scroll region.

- [ ] **Step 1: Write failing Turn grouping and collapse tests**

```tsx
it('groups a Turn, collapses events by default, and exposes every original event', async () => {
  const user = userEvent.setup()
  render(<ChatStream session={session} events={events} />)

  expect(screen.getByText('What is a Turn?')).toBeVisible()
  expect(screen.getByText('A Turn is one complete user request lifecycle.'))
    .toBeVisible()
  expect(screen.getByRole('button', { name: /展开执行摘要/ })).toHaveAttribute(
    'aria-expanded',
    'false',
  )
  expect(screen.queryByText('TURN_STARTED')).not.toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: /展开执行摘要/ }))
  expect(screen.getByText('TURN_STARTED')).toBeVisible()
  expect(screen.getByText('TURN_COMPLETED')).toBeVisible()
})
```

- [ ] **Step 2: Run the test and verify the old one-sequence-spine behavior fails**

Run: `pnpm --dir web test -- tests/session-chat.test.tsx`

Expected: FAIL because events are currently rendered directly and the stream indicator is inside `ChatStream`.

- [ ] **Step 3: Implement grouping without dropping events**

Group all messages and all events by `turn_id`. Sort each group by the minimum member sequence. Preserve every event in `ConversationTurn.events`; events with no `turn_id` go into `orphanEvents` and are rendered after the Turn list. Do not filter by `VISIBLE_EVENTS`.

```ts
const turns = new Map<string, ConversationTurn>()
const orphanEvents: EventResponse[] = []

for (const message of messages) {
  const turn = ensureTurn(turns, message.turn_id, message.event_sequence)
  turn.messages.push(message)
}

for (const event of events) {
  if (!event.turn_id) {
    orphanEvents.push(event)
    continue
  }
  const turn = ensureTurn(turns, event.turn_id, event.sequence)
  turn.events.push(event)
}

return {
  turns: [...turns.values()]
    .map((turn) => ({
      ...turn,
      messages: turn.messages.sort((a, b) => a.event_sequence - b.event_sequence),
      events: turn.events.sort((a, b) => a.sequence - b.sequence),
    }))
    .sort((a, b) => a.sequence - b.sequence),
  orphanEvents: orphanEvents.sort((a, b) => a.sequence - b.sequence),
}
```

- [ ] **Step 4: Implement the compact Turn activity summary**

Derive, rather than persist, the summary:

- Unique `TOOL_STARTED` `tool_call_id` values produce the tool count.
- Known tool names map to `读取文件`, `搜索代码`, `修改文件`, `运行测试`, and `列出文件`; unknown names remain visible in mono text.
- A `run_tests` observation with numeric `tests_passed` appends `${count} tests passed`.
- Failed tools append `失败`; no tool activity falls back to `Turn 已记录`.
- The button has `aria-expanded`, `aria-controls`, an accessible name ending in `展开执行摘要` or `收起执行摘要`, a `44px` minimum height, and a chevron that rotates only while the state changes.
- Expanded content renders every event as a compact row with type, sequence, timestamp, and the existing event detail mapping. This is the raw-event recovery path for the Turn.

- [ ] **Step 5: Rebuild message presentation**

- User messages use `max-w-[88%]`, `bg-panel-muted`, `rounded-xl`, `break-words`, and no avatar or timeline spine.
- Assistant messages use no card border or thick background, appear directly on `bg-canvas`, and preserve line breaks with `whitespace-pre-wrap`.
- Render user messages before the activity summary and assistant messages after it within each Turn.
- Long IDs, paths, JSON, and command text use `break-words` or `overflow-x-auto` and cannot widen the page.
- Metadata is at least `11px`; body is `14px / 1.5`.

- [ ] **Step 6: Move project status and evidence entry into `SessionHeader`**

`SessionHeader` is the only place showing title, repository/ordinary mode, Turn status, connection text, and `执行记录`. Use a compact status dot plus text for connection; do not add a banner. Pass a real button ref upward so the drawer can restore focus after closing.

```tsx
<header className="flex min-h-14 items-center gap-3 border-b border-line px-4">
  <div className="min-w-0 flex-1">
    <h1 className="truncate text-sm font-semibold">{session.title}</h1>
    <p className="truncate font-mono text-xs text-ink-muted">
      {session.mode === 'CHAT' ? '普通会话' : session.repository_ref}
    </p>
  </div>
  {session.latest_turn ? <StatusBadge status={session.latest_turn.status} /> : null}
  <span className="text-xs text-ink-muted">{streamLabel}</span>
  <button
    ref={evidenceTriggerRef}
    className="ui-button-secondary"
    aria-expanded={evidenceOpen}
    aria-haspopup="dialog"
    onClick={onToggleEvidence}
  >
    <PanelRight aria-hidden="true" />
    执行记录
  </button>
</header>
```

- [ ] **Step 7: Keep approval inline and rebuild the Composer**

The Session body remains a column: header, scrolling `ChatStream`, then the Composer form. Put `ApprovalCard` inside the form above the textarea so it is always between conversation and input.

- Preserve `Enter` send and `Shift+Enter` newline, but do not submit while `event.nativeEvent.isComposing`.
- Preserve `expected_session_version`, disabled archived state, mutation state, and inline errors.
- Use `rounded-xl`, `bg-panel`, `border-line`, `focus-within:ring-2`, and a `44px` send button.
- On mobile add `pb-[max(0.75rem,env(safe-area-inset-bottom))]`; do not add a fixed bar that overlaps conversation content.
- Tokenize `ApprovalCard` with warning/accent surfaces while keeping exact labels `批准并执行` and `拒绝`.
- Update the status badge to use tokenized background/text pairs and keep the existing `turnStatusLabel()` text.

- [ ] **Step 8: Verify and commit**

Run:

```powershell
pnpm --dir web test -- tests/session-chat.test.tsx tests/approval-card.test.tsx
pnpm --dir web lint
pnpm --dir web build
pnpm --dir web test:e2e -- --grep "person creates a session"
```

Expected: group/collapse and approval tests pass; the user message, assistant message, execution summary toggle, and inline approval are all visible and keyboard-operable.

```powershell
git add web/src/features/sessions/session-turns.ts web/src/features/sessions/TurnActivitySummary.tsx web/src/features/sessions/SessionHeader.tsx web/src/features/sessions/ChatStream.tsx web/src/features/sessions/SessionPage.tsx web/src/features/sessions/ApprovalCard.tsx web/src/components/StatusBadge.tsx web/tests/session-chat.test.tsx web/tests/approval-card.test.tsx web/tests/e2e/session-workbench.spec.ts
git commit -m "[root] refactor: 聚合 Turn 执行摘要并突出对话"
```

## Task 5: Adaptive Evidence Drawer and Four Evidence Tabs

**Files:**
- Create: `web/src/features/sessions/EvidenceDrawer.tsx`
- Create: `web/src/features/sessions/useMediaQuery.ts`
- Modify: `web/src/features/sessions/EvidencePanel.tsx:1-170`
- Modify: `web/src/features/sessions/SessionPage.tsx`
- Modify: `web/src/features/sessions/SessionHeader.tsx`
- Test: `web/tests/e2e/session-workbench.spec.ts`

**Interfaces:**
- Produces: `useMediaQuery(query: string): boolean`
- Produces: `EvidenceDrawer({ open, onOpenChange, triggerRef, session, events, archiving, onToggleArchive, canCancel, cancelling, onCancel })`
- `EvidencePanel` becomes the tabbed body inside the drawer and keeps all existing mutation callbacks.
- Drawer content exposes `data-evidence-mode="push" | "overlay" | "sheet"` for layout assertions.

- [ ] **Step 1: Add focused E2E coverage for drawer space and focus behavior**

```ts
test('closes evidence with Escape and returns focus to its trigger', async ({
  page,
}) => {
  const created = await page.request.post('/api/v1/sessions', {
    headers: { 'Idempotency-Key': `evidence-drawer-${Date.now()}` },
    data: { mode: 'CHAT', title: 'Evidence drawer focus' },
  })
  const { id } = (await created.json()) as { id: string }
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/sessions/${id}`)

  const trigger = page.getByRole('button', { name: '执行记录' })
  await trigger.click()
  const drawer = page.getByRole('dialog', { name: '执行记录' })
  await expect(drawer).toBeVisible()
  await expect(drawer).toHaveAttribute('data-evidence-mode', 'push')
  await expect(drawer.getByRole('tab', { name: '概览' })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  await page.keyboard.press('Escape')
  await expect(drawer).toBeHidden()
  await expect(trigger).toBeFocused()
})
```

- [ ] **Step 2: Run the test and verify the permanent evidence column fails it**

Run: `pnpm --dir web test:e2e -- --grep "closes evidence"`

Expected: FAIL because evidence is currently always present and has no dialog mode.

- [ ] **Step 3: Implement media-query state without a new dependency**

Use `useSyncExternalStore` around `window.matchMedia(query)`. Return the current `matches` value and subscribe to `change`. The drawer selects one of three explicit modes:

```ts
const isWide = useMediaQuery('(min-width: 1280px)')
const isDesktop = useMediaQuery('(min-width: 768px)')
const mode = isWide ? 'push' : isDesktop ? 'overlay' : 'sheet'
```

- [ ] **Step 4: Implement the responsive Radix drawer**

Use one controlled `Dialog.Root` with `modal={mode === 'sheet'}`:

- `push`: content is rendered as the second column of the Session workspace; width `400px`; no scrim; main conversation shrinks.
- `overlay`: content is fixed to the right with width `min(400px, calc(100vw - 2rem))`; no full-screen scrim; main conversation remains visually behind it.
- `sheet`: content is fixed to the bottom, `height: 55dvh`, `max-height: calc(100dvh - 1rem)`, rounded top corners, with a scrim; the dialog traps focus and uses safe-area padding.
- All modes: title receives initial focus, Escape closes, the close button has a `44px` target and accessible name, and `onCloseAutoFocus` prevents Radix’s fallback then focuses `triggerRef.current`.
- The drawer is absent from the DOM when closed.

```tsx
const contentProps = {
  'data-evidence-mode': mode,
  className: drawerModeClass(mode),
  onOpenAutoFocus: (event: Event) => {
    event.preventDefault()
    titleRef.current?.focus()
  },
  onCloseAutoFocus: (event: Event) => {
    event.preventDefault()
    triggerRef.current?.focus()
  },
}

<Dialog.Root modal={mode === 'sheet'} open={open} onOpenChange={onOpenChange}>
  {mode === 'push' ? (
    <Dialog.Content {...contentProps}>
      <Dialog.Title ref={titleRef} tabIndex={-1}>执行记录</Dialog.Title>
      <Dialog.Close className="icon-button" aria-label="关闭执行记录"><X /></Dialog.Close>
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
  ) : (
    <Dialog.Portal>
      {mode === 'sheet' ? <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim-ui" /> : null}
      <Dialog.Content {...contentProps}>
        <Dialog.Title ref={titleRef} tabIndex={-1}>执行记录</Dialog.Title>
        <Dialog.Close className="icon-button" aria-label="关闭执行记录"><X /></Dialog.Close>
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
    </Dialog.Portal>
  )}
</Dialog.Root>
```

For push mode, render the drawer as a sibling column only when open. Do not leave an empty third column when closed.

- [ ] **Step 5: Convert `EvidencePanel` to four Radix tabs**

Use `Tabs.Root defaultValue="overview"` and a horizontally scrollable tab list:

1. `概览`: current Turn, elapsed/status facts, Budget, Workspace/binding, event sequence, Artifact, archive/reopen action, and cancel action when active.
2. `变更`: `SessionChanges`, latest result commit, and real affected-file/diff data from existing artifacts.
3. `测试`: `TestsPanel` command, exit code, pass/fail/timeout, summary, and available log artifacts.
4. `Trace`: `ToolTrace` plus every raw Event; no sample data and no fixed “last 30” truncation.

Each tab trigger is at least `44px` high, has visible focus, and keeps content scrollable inside the drawer. The default tab is `概览` each time the drawer mounts.

```tsx
<Tabs.Root defaultValue="overview" className="flex min-h-0 flex-1 flex-col">
  <Tabs.List aria-label="执行记录分类" className="grid grid-cols-4 border-b border-line">
    <Tabs.Trigger value="overview" className="min-h-11 text-xs">概览</Tabs.Trigger>
    <Tabs.Trigger value="changes" className="min-h-11 text-xs">变更</Tabs.Trigger>
    <Tabs.Trigger value="tests" className="min-h-11 text-xs">测试</Tabs.Trigger>
    <Tabs.Trigger value="trace" className="min-h-11 text-xs">Trace</Tabs.Trigger>
  </Tabs.List>
  <div className="min-h-0 flex-1 overflow-y-auto">
    <Tabs.Content value="overview">
      <OverviewTab
        session={session}
        archiving={archiving}
        onToggleArchive={onToggleArchive}
        canCancel={canCancel}
        cancelling={cancelling}
        onCancel={onCancel}
      />
    </Tabs.Content>
    <Tabs.Content value="changes">
      <ChangesTab session={session} />
    </Tabs.Content>
    <Tabs.Content value="tests">
      <TestsTab events={events} />
    </Tabs.Content>
    <Tabs.Content value="trace">
      <TraceTab events={events} />
    </Tabs.Content>
  </div>
</Tabs.Root>
```

Define `OverviewTab`, `ChangesTab`, `TestsTab`, and `TraceTab` as local components in `EvidencePanel.tsx`. Their props are limited to the explicit values shown above, so each tab has one responsibility without adding another state store.

- [ ] **Step 6: Connect drawer state to `SessionPage` without removing actions**

`SessionPage` owns `const [evidenceOpen, setEvidenceOpen] = useState(false)` and `const evidenceTriggerRef = useRef<HTMLButtonElement>(null)`. Pass the existing archive/cancel mutation handlers unchanged to `EvidenceDrawer`. Approval remains outside the drawer and directly above the Composer.

- [ ] **Step 7: Verify space and focus at all breakpoints**

Run:

```powershell
pnpm --dir web test:e2e -- --grep "evidence|approval"
pnpm --dir web lint
pnpm --dir web build
```

Expected: `1440` reports `push`, `1024` reports `overlay`, `390` reports `sheet`; focus enters the drawer title and returns to `执行记录`; approval remains visible when the drawer is closed and is never relocated into evidence.

```powershell
git add web/src/features/sessions/EvidenceDrawer.tsx web/src/features/sessions/EvidencePanel.tsx web/src/features/sessions/useMediaQuery.ts web/src/features/sessions/SessionPage.tsx web/src/features/sessions/SessionHeader.tsx web/tests/e2e/session-workbench.spec.ts
git commit -m "[root] refactor: 将执行证据迁入自适应抽屉"
```

## Task 6: Evidence Detail Completeness and Shared-State Polish

**Files:**
- Create: `web/src/features/sessions/session-evidence.ts`
- Modify: `web/src/features/sessions/SessionChanges.tsx:1-64`
- Modify: `web/src/features/sessions/TestsPanel.tsx:1-50`
- Modify: `web/src/features/sessions/ToolTrace.tsx:1-113`
- Modify: `web/src/features/sessions/TracePanel.tsx:1-24`
- Modify: `web/src/features/sessions/ArtifactPanel.tsx:1-60`
- Modify: `web/src/features/sessions/BudgetPanel.tsx:1-38`
- Modify: `web/src/features/sessions/CompactionNode.tsx:1-82`
- Modify: `web/src/components/AsyncState.tsx:1-50`
- Test: `web/tests/session-evidence.test.tsx`

**Interfaces:**
- Produces: `parseDiffPaths(content: string): string[]`
- Produces: `latestTestEvidence(events): { command: string | null; exitCode: string; passed: string; failed: string; timedOut: string; summary: string } | null`
- Produces: `rawEventLabel(type: string): string`

- [ ] **Step 1: Write failing evidence extraction tests**

```tsx
it('extracts real diff paths and the latest test command without inventing values', () => {
  expect(
    parseDiffPaths(
      'diff --git a/src/value.py b/src/value.py\n' +
        'diff --git a/tests/test_value.py b/tests/test_value.py\n',
    ),
  ).toEqual(['src/value.py', 'tests/test_value.py'])

  expect(
    latestTestEvidence([
      makeEvent('TOOL_STARTED', 10, {
        tool_name: 'run_tests',
        arguments: { command: ['python', '-m', 'pytest', '-q'] },
      }),
      makeEvent('TOOL_FINISHED', 11, {
        tool_name: 'run_tests',
        observation: {
          summary: '8 tests passed',
          structured_data: { exit_code: 0, tests_passed: 8, tests_failed: 0 },
        },
      }),
    ]),
  ).toMatchObject({
    command: 'python -m pytest -q',
    exitCode: '0',
    passed: '8',
    failed: '0',
    summary: '8 tests passed',
  })
})
```

Define the event fixture in the same test file:

```ts
import type { EventResponse } from '../src/api/types'

function makeEvent(
  type: string,
  sequence: number,
  payload: Record<string, unknown>,
): EventResponse {
  return {
    event_id: `event-${sequence}`,
    session_id: 'session-1',
    turn_id: 'turn-1',
    step_id: null,
    sequence,
    type,
    schema_version: 'codeturn-v1',
    created_at: '2026-11-30T10:00:00Z',
    payload,
    causation_id: null,
    correlation_id: null,
  }
}
```

- [ ] **Step 2: Run the evidence test and verify the helpers are missing**

Run: `pnpm --dir web test -- tests/session-evidence.test.tsx`

Expected: FAIL because `session-evidence.ts` does not exist.

- [ ] **Step 3: Implement exact evidence helpers**

```ts
export function parseDiffPaths(content: string): string[] {
  const paths = new Set<string>()
  for (const match of content.matchAll(/^diff --git a\/(.+?) b\/(.+)$/gm)) {
    paths.add(match[2] ?? match[1])
  }
  return [...paths]
}
```

`latestTestEvidence` walks events backward, pairs the latest `run_tests` finish with its matching start by `tool_call_id`, reads `arguments.command` and `observation.structured_data`, and returns `null` when no real finish exists. It uses `—` for absent facts rather than inventing command output.

- [ ] **Step 4: Complete the Changes tab**

- Show `latest_turn.result_commit` or the real base commit in mono text.
- Render up to the existing four `PATCH`/`DIFF` artifacts without changing the artifact API.
- When a diff is opened, parse its affected paths and show them above the diff preview.
- Preserve the full preview inside a horizontally and vertically scrollable `<pre>`.
- Use plain text empty states and no decorative file grid.

- [ ] **Step 5: Complete the Tests and Trace tabs**

- Tests show the latest real command, exit code, pass/fail counts, timeout state, summary, and artifact references when present.
- Trace shows every `events` item, sorted by sequence, with type, sequence, timestamp, and a collapsible `<details>` containing the complete payload JSON.
- Keep `ToolTrace` as the typed summary above raw events; it must not replace the raw stream.
- Unknown event types remain visible as their literal type string.
- All disclosure summary rows are at least `44px` high and keyboard-operable.

```tsx
<details className="border-b border-line py-1">
  <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-3">
    <span className="font-mono text-xs">{event.type}</span>
    <span className="font-mono text-[11px] text-ink-muted">#{event.sequence}</span>
  </summary>
  <pre className="overflow-x-auto bg-panel-muted p-3 text-[11px]">
    {JSON.stringify(event.payload, null, 2)}
  </pre>
</details>
```

- [ ] **Step 6: Tokenize all shared states and evidence panels**

- Replace direct slate/cyan/rose/amber colors with semantic token utilities.
- Loading state uses centered text and a small spinner, not a large card.
- Error and empty states are compact, low-noise, and inline; error retry remains a `44px` button.
- Artifact and diff selection rows remain buttons with accessible text and at least `44px` height.
- Budget values remain formatted from existing fields; do not rename API fields or add calculations that imply unavailable evidence.
- Compaction markdown labels remain factual and use the same muted surface system.

- [ ] **Step 7: Add a source-level color guard and verify**

Run:

```powershell
rg -n "#[0-9a-fA-F]{3,8}|(?:bg|text|border|shadow)-(?:slate|rose|cyan|emerald|amber|zinc|neutral|stone)-" web/src --glob '!index.css'
```

Expected: no matches. Raw colors remain only in `web/src/index.css`; the SVG favicon is outside this guard.

Run:

```powershell
pnpm --dir web test -- tests/session-evidence.test.tsx tests/approval-card.test.tsx
pnpm --dir web lint
pnpm --dir web build
```

Expected: all commands pass.

```powershell
git add web/src/features/sessions/session-evidence.ts web/src/features/sessions/SessionChanges.tsx web/src/features/sessions/TestsPanel.tsx web/src/features/sessions/ToolTrace.tsx web/src/features/sessions/TracePanel.tsx web/src/features/sessions/ArtifactPanel.tsx web/src/features/sessions/BudgetPanel.tsx web/src/features/sessions/CompactionNode.tsx web/src/components/AsyncState.tsx web/tests/session-evidence.test.tsx
git commit -m "[root] refactor: 补齐抽屉证据与低噪声状态"
```

## Task 7: Responsive, Theme, Accessibility, and Release-Gate Verification

**Files:**
- Modify: `web/tests/e2e/session-workbench.spec.ts`
- Modify: `web/playwright.config.ts` only if shared viewport/theme helpers cannot live in the spec
- Modify: `web/src/index.css` only for verified contrast, overflow, or reduced-motion fixes

**Interfaces:**
- Produces test helper: `setThemePreference(page: Page, preference: ThemePreference)`
- Produces test helper: `assertNoHorizontalOverflow(page: Page)`

- [ ] **Step 1: Update existing E2E scenarios for the new information architecture**

- The project-session test opens `执行记录`, selects `概览`, and then asserts `READY`.
- The tool-trace assertion opens the Turn activity summary or the `Trace` tab before checking `list_files`.
- The compaction assertion opens the relevant Turn summary or Trace tab before checking `上下文已压缩` and the summary artifact.
- Approval remains asserted while the evidence drawer is closed, proving it is inline and independent.
- Keep the existing request-payload assertion for approval exactly unchanged.

- [ ] **Step 2: Add the required viewport/theme matrix**

For each preference in `light` and `dark`, and each viewport in the specified list, set the preference before load, inspect the page, run axe, assert no horizontal overflow, and write a screenshot:

```ts
const viewports = [
  { width: 1440, height: 900, name: '1440x900' },
  { width: 1024, height: 768, name: '1024x768' },
  { width: 768, height: 1024, name: '768x1024' },
  { width: 390, height: 844, name: '390x844' },
  { width: 320, height: 844, name: '320x844' },
] as const

for (const theme of ['light', 'dark'] as const) {
  for (const viewport of viewports) {
    await page.addInitScript(
      ({ selectedTheme }) =>
        localStorage.setItem('codeturn.theme', selectedTheme),
      { selectedTheme: theme },
    )
    await page.setViewportSize(viewport)
    await page.reload()

    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true)

    const accessibility = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze()
    expect(accessibility.violations).toEqual([])

    await page.screenshot({
      path: testInfo.outputPath(`${theme}-${viewport.name}.png`),
      fullPage: true,
    })
  }
}
```

- [ ] **Step 3: Add explicit responsive evidence assertions**

```ts
for (const [viewport, expectedMode] of [
  [{ width: 1440, height: 900 }, 'push'],
  [{ width: 1024, height: 768 }, 'overlay'],
  [{ width: 390, height: 844 }, 'sheet'],
] as const) {
  await page.setViewportSize(viewport)
  await page.getByRole('button', { name: '执行记录' }).click()
  await expect(
    page.getByRole('dialog', { name: '执行记录' }),
  ).toHaveAttribute('data-evidence-mode', expectedMode)
  await page.keyboard.press('Escape')
}
```

At `1440×900`, assert the Composer remains visible and its right edge is left of the open drawer. At `320px`, assert the Composer, approval controls, session history trigger, and evidence tabs do not overflow horizontally.

- [ ] **Step 4: Verify keyboard behavior**

- Skip link is the first Tab stop.
- History drawer and mobile evidence Sheet trap focus and return it on close.
- Desktop evidence drawer does not lock background Tab order, but its title receives focus on open and Escape returns focus to the trigger.
- Tab through theme, new-task mode, session rows, Composer, approval, evidence tabs, evidence disclosure rows, and close controls.
- Confirm visible focus in both themes and no focused control is fully obscured by persistent UI.

- [ ] **Step 5: Apply the design-skill acceptance pass**

Before UI implementation review, read these design-taste references in full: `copy.md`, `copy-voice.md`, `system.md`, `layout-v4.md`, and `sections.md`. Read `pro-rules.md` before final app-UI delivery. Apply the applicable software/product rules: one visual system, plain operational copy, real product UI, equal edges, no captions, no marketing sections, no scroll reveal, no decorative loops, no copied reference assets.

Use `ui-ux-pro-max` outcome searches already performed for:

- Non-modal drawer focus and focus return.
- Modal Sheet focus trap and touch sizing.
- Dark/light contrast and visible focus.
- Inline approval and validation placement.

The React stack search returned no verified database row for this responsive-layout query; use the project's existing React/Tailwind conventions plus the verified UX rules rather than persisting a fabricated stack recommendation.

Inspect every generated screenshot against:

- One rail and one main visual region by default.
- The conversation is the largest area.
- No persistent evidence column, decorative grid, glow, cyan border, or dense nested-card treatment.
- Activity summaries are one line when collapsed and expand to complete original events.
- Approval is visible above the Composer without opening evidence.
- At `320px`, no clipped title, command, ID, payload, drawer tab, or action.

- [ ] **Step 6: Run the final frontend gate**

Run each command from `E:\Projects\repairpilot`:

```powershell
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
pnpm --dir web test:e2e
git diff --check
git status --short
```

Expected:

- Lint exits `0`.
- All Vitest suites pass.
- TypeScript and Vite build exit `0`.
- Playwright desktop/mobile projects and the viewport/theme matrix pass.
- Every axe analysis returns `violations: []`.
- Screenshots exist for both themes at all five required widths.
- `git diff --check` is clean.
- `.superpowers/` remains untracked and unstaged; no feature commit includes it.

- [ ] **Step 7: Commit only after the full gate passes**

```powershell
git add web/tests/e2e/session-workbench.spec.ts web/playwright.config.ts web/src/index.css
git commit -m "[root] test: 验证 CodeTurn 工作台主题与响应式门禁"
```

## Spec Coverage Review

| Spec area | Plan coverage |
|---|---|
| Focused layout and Session Rail | Task 2 |
| Recent-session restoration and new-task page | Task 3 |
| Session header, conversation, composer, inline approval | Task 4 |
| Turn collapse with original Event recovery | Task 4 and Task 6 |
| Overview / Changes / Tests / Trace drawer | Task 5 and Task 6 |
| Push / overlay / bottom Sheet breakpoints | Task 5 and Task 7 |
| Theme persistence and system following | Task 1 |
| Semantic colors, typography, radius, motion | Task 1 and Task 6 |
| Keyboard, focus return, 44px targets, reduced motion | Tasks 1, 2, 4, 5, 6, 7 |
| Loading, error, empty and SSE states | Tasks 2, 3, 4, 6 |
| Preserve send, approval, cancel, archive, Budget, Changes, Tests, Artifact, Trace | Tasks 4, 5, 6, 7 |
| Required desktop/mobile/light/dark axe and screenshots | Task 7 |
| No Runtime/API/SSE/Event contract changes | Global Constraints and all task boundaries |
| `.superpowers/` exclusion | Global Constraints and final status check |
