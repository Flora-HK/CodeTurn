import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { basename, join } from 'node:path'

import type {
  EventResponse,
  SessionDetailResponse,
  SessionResponse,
  TurnResponse,
} from '../../src/api/types'

const FIXED_SESSION_ID = '00000000-0000-4000-8000-000000000801'
const FIXED_TURN_ID = '00000000-0000-4000-8000-000000000802'
const NOW = '2026-11-30T10:00:00Z'

function makeTurn(sessionId: string): TurnResponse {
  return {
    id: FIXED_TURN_ID,
    session_id: sessionId,
    user_message_id: '00000000-0000-4000-8000-000000000803',
    status: 'COMPLETED',
    base_commit: 'a'.repeat(40),
    result_commit: 'b'.repeat(40),
    current_step: 1,
    tool_call_count: 1,
    last_event_sequence: 4,
    budget: {
      max_steps: 16,
      max_tool_calls: 24,
      max_input_tokens: 48_000,
      max_output_tokens: 8_000,
      max_cost_usd: '0.25',
      max_wall_time_seconds: 900,
      no_progress_limit: 3,
    },
    budget_usage: {
      steps_completed: 1,
      tool_calls_completed: 1,
      input_tokens: 120,
      output_tokens: 40,
      cost_usd: '0',
      elapsed_seconds: 2,
    },
    pending_approval: null,
    outcome: null,
    failure_code: null,
    version: 2,
    created_at: NOW,
    updated_at: NOW,
    completed_at: NOW,
  }
}

function makeSession(
  overrides: Partial<SessionDetailResponse> = {},
): SessionDetailResponse {
  return {
    id: FIXED_SESSION_ID,
    mode: 'PROJECT',
    title: '证据工作台',
    repository_ref: 'projects/repairpilot',
    base_commit: 'a'.repeat(40),
    workspace_state: 'READY',
    status: 'ACTIVE',
    active_turn_id: null,
    session_context_artifact_id: null,
    last_event_sequence: 5,
    version: 3,
    created_at: NOW,
    updated_at: NOW,
    latest_turn: makeTurn(FIXED_SESSION_ID),
    messages: [
      {
        message_id: '00000000-0000-4000-8000-000000000803',
        session_id: FIXED_SESSION_ID,
        turn_id: FIXED_TURN_ID,
        role: 'USER',
        content: '请检查仓库结构。',
        event_sequence: 1,
        created_at: NOW,
      },
      {
        message_id: '00000000-0000-4000-8000-000000000804',
        session_id: FIXED_SESSION_ID,
        turn_id: FIXED_TURN_ID,
        role: 'ASSISTANT',
        content: '已检查仓库结构，并记录了工具调用。',
        event_sequence: 5,
        created_at: NOW,
      },
    ],
    ...overrides,
  }
}

function makeEvents(sessionId: string): EventResponse[] {
  return [
    {
      event_id: 'event-2',
      session_id: sessionId,
      turn_id: FIXED_TURN_ID,
      step_id: null,
      sequence: 2,
      type: 'TOOL_STARTED',
      schema_version: 'codeturn-v1',
      created_at: NOW,
      payload: {
        tool_call_id: 'fixed-tool-call',
        tool_name: 'list_files',
      },
      causation_id: null,
      correlation_id: null,
    },
    {
      event_id: 'event-3',
      session_id: sessionId,
      turn_id: FIXED_TURN_ID,
      step_id: null,
      sequence: 3,
      type: 'TOOL_FINISHED',
      schema_version: 'codeturn-v1',
      created_at: NOW,
      payload: {
        tool_call_id: 'fixed-tool-call',
        tool_name: 'list_files',
        observation: {
          status: 'SUCCEEDED',
          summary: '已列出 12 个文件',
          artifact_refs: [],
        },
      },
      causation_id: null,
      correlation_id: null,
    },
    {
      event_id: 'event-4',
      session_id: sessionId,
      turn_id: FIXED_TURN_ID,
      step_id: null,
      sequence: 4,
      type: 'TURN_COMPLETED',
      schema_version: 'codeturn-v1',
      created_at: NOW,
      payload: { summary: '检查完成' },
      causation_id: null,
      correlation_id: null,
    },
  ]
}

async function mockSessionWorkspace(
  page: Page,
  session: SessionDetailResponse = makeSession(),
  sessions: SessionResponse[] = [session],
) {
  await page.route('**/api/v1/sessions', async (route) => {
    if (route.request().method() !== 'GET') {
      await route.continue()
      return
    }
    await route.fulfill({ json: sessions })
  })
  await page.route(`**/api/v1/sessions/${session.id}`, async (route) => {
    await route.fulfill({ json: session })
  })
  await page.route(
    `**/api/v1/sessions/${session.id}/events?*`,
    async (route) => {
      await route.fulfill({ json: makeEvents(session.id) })
    },
  )
  await page.route(
    `**/api/v1/sessions/${session.id}/events/stream?*`,
    async (route) => {
      await route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: ': connected\n\n',
      })
    },
  )
  await page.route(
    `**/api/v1/sessions/${session.id}/artifacts`,
    async (route) => {
      await route.fulfill({ json: [] })
    },
  )
}

test('person starts a new chat from the central composer and opens Turn evidence', async ({
  page,
}, testInfo) => {
  const message = '请解释 Turn 与 Event 的关系。'
  const title = '请解释 Turn 与 Event 的关系'
  await page.goto('/sessions')
  await expect(page.getByRole('heading', { name: '新聊天' })).toBeVisible()
  await expect(
    page.getByRole('button', { name: '仓库', exact: true }),
  ).toHaveCount(0)

  await page.getByRole('textbox', { name: '首条消息' }).fill(message)
  await page.getByRole('button', { name: '开始会话' }).click()
  await expect(page).toHaveURL(/\/sessions\/[0-9a-f-]+$/)
  await expect(page.getByRole('heading', { name: title })).toBeVisible({
    timeout: 30_000,
  })

  await expect(page.getByText(message, { exact: true })).toBeVisible()
  await expect(
    page
      .getByText(/当前未配置真实模型。CodeTurn Session、Turn、Event 和工具证据已可用。/)
      .first(),
  ).toBeVisible()
  await expect(page.getByText('实时连接').first()).toBeVisible()
  const historyLink = page
    .getByRole('link', { name: new RegExp(title) })
    .first()
  const historyTrigger = page.getByRole('button', { name: '历史会话' })
  if (await historyTrigger.isVisible()) {
    await historyTrigger.click()
    await expect(historyLink).toBeVisible()
    await page.keyboard.press('Escape')
  } else {
    await expect(historyLink).toBeVisible()
  }

  const summary = page.getByRole('button', { name: /展开执行摘要/ }).first()
  await summary.click()
  await expect(page.getByText('TURN_STARTED').first()).toBeVisible()
  await expect(page.getByText('TURN_COMPLETED').first()).toBeVisible()

  const accessibility = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze()
  expect(accessibility.violations).toEqual([])

  await page.screenshot({
    path: testInfo.outputPath('session-workbench.png'),
    fullPage: true,
  })
})

test('person creates a project session and inspects its evidence drawer', async ({
  page,
}, testInfo) => {
  const e2eRoot =
    process.env.CODETURN_E2E_ROOT ??
    (process.platform === 'win32' ? 'E:/Projects' : '/tmp/codeturn-e2e')
  mkdirSync(e2eRoot, { recursive: true })
  const repo = mkdtempSync(join(e2eRoot, 'codeturn-e2e-'))
  try {
    mkdirSync(join(repo, 'src'))
    writeFileSync(join(repo, 'README.md'), '# E2E repository\n', 'utf-8')
    writeFileSync(
      join(repo, 'src', 'sample.py'),
      'def answer() -> int:\n    return 42\n',
      'utf-8',
    )
    execFileSync('git', ['init', '-b', 'main', repo])
    execFileSync('git', ['-C', repo, 'config', 'user.name', 'CodeTurn E2E'])
    execFileSync('git', ['-C', repo, 'config', 'user.email', 'codeturn@example.invalid'])
    execFileSync('git', ['-C', repo, 'add', '.'])
    execFileSync('git', ['-C', repo, 'commit', '-m', 'initial'])

    await page.route(
      '**/api/v1/workspaces/pick-repository',
      async (route) => {
        await route.fulfill({
          json: {
            repository_path: basename(repo),
            cancelled: false,
          },
        })
      },
    )
    await page.goto('/sessions')
    await page.getByRole('button', { name: '选择仓库' }).click()
    await expect(page.getByText(basename(repo))).toBeVisible()
    await page
      .getByRole('textbox', { name: '首条消息' })
      .fill('请分析这个仓库的目录结构。')
    await page.getByRole('button', { name: '开始会话' }).click()

    await expect(
      page.getByRole('heading', { name: '请分析这个仓库的目录结构' }),
    ).toBeVisible({
      timeout: 30_000,
    })

    await page.getByRole('button', { name: '执行记录' }).click()
    const drawer = page.getByRole('dialog', { name: '执行记录' })
    await expect(drawer).toBeVisible()
    await expect(drawer.getByText('READY', { exact: true })).toBeVisible()
    await drawer.getByRole('button', { name: '关闭执行记录' }).click()

    await expect(page.getByText(/隔离仓库中的可见文件/).first()).toBeVisible({
      timeout: 30_000,
    })

    await page.getByRole('button', { name: '执行记录' }).click()
    await drawer.getByRole('tab', { name: '轨迹' }).click()
    await expect(drawer.getByText('repository_overview').first()).toBeVisible()

    const accessibility = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze()
    expect(accessibility.violations).toEqual([])

    await page.screenshot({
      path: testInfo.outputPath('project-session.png'),
      fullPage: true,
    })
  } finally {
    rmSync(repo, { recursive: true, force: true })
  }
})

test('person reviews and approves a pending write tool inline', async ({
  page,
}, testInfo) => {
  const sessionId = '00000000-0000-4000-8000-000000000901'
  const turnId = '00000000-0000-4000-8000-000000000902'
  const approvalId = '00000000-0000-4000-8000-000000000903'
  const pendingTurn = {
    ...makeTurn(sessionId),
    id: turnId,
    status: 'WAITING_APPROVAL' as const,
    result_commit: null,
    completed_at: null,
    pending_approval: {
      approval_id: approvalId,
      tool_call_id: '00000000-0000-4000-8000-000000000905',
      tool_name: 'apply_patch',
      arguments_digest: 'b'.repeat(64),
      arguments_preview: {
        patch_bytes: 121,
        changed_paths: ['src/value.py'],
      },
      reason: 'Apply reviewed patch',
      requested_at: NOW,
    },
    version: 3,
  }
  const session = makeSession({
    id: sessionId,
    title: '审核待执行补丁',
    active_turn_id: turnId,
    latest_turn: pendingTurn,
    messages: [],
    last_event_sequence: 8,
  })
  let approvalPayload: Record<string, unknown> | null = null

  await mockSessionWorkspace(page, session)
  await page.unroute(
    `**/api/v1/sessions/${sessionId}/events?*`,
  )
  await page.route(`**/api/v1/sessions/${sessionId}/events?*`, async (route) => {
    await route.fulfill({
      json: [
        {
          event_id: '00000000-0000-4000-8000-000000000906',
          session_id: sessionId,
          turn_id: turnId,
          step_id: null,
          sequence: 7,
          type: 'CONTEXT_COMPACTED',
          schema_version: 'codeturn-v1',
          created_at: NOW,
          payload: {
            summary_artifact_id: '00000000-0000-4000-8000-000000000907',
            source_event_range: [1, 6],
          },
          causation_id: null,
          correlation_id: null,
        },
      ],
    })
  })
  await page.route(
    `**/api/v1/sessions/${sessionId}/artifacts/00000000-0000-4000-8000-000000000907`,
    async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          goal: '保留解析器目标并完成修复',
          open_questions: ['失败 fixture 的根因是什么？'],
        }),
      })
    },
  )
  await page.route(
    `**/api/v1/sessions/${sessionId}/approvals/${approvalId}`,
    async (route) => {
      approvalPayload = route.request().postDataJSON() as Record<string, unknown>
      await route.fulfill({ status: 202, json: pendingTurn })
    },
  )

  await page.goto(`/sessions/${sessionId}`)
  await expect(page.getByText('需要批准')).toBeVisible()
  await page.getByRole('button', { name: /展开执行摘要/ }).click()
  await expect(page.getByText('上下文已压缩').first()).toBeVisible()
  await expect(page.getByText(/保留解析器目标/)).toBeVisible()

  const accessibility = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze()
  expect(accessibility.violations).toEqual([])
  await page.screenshot({
    path: testInfo.outputPath('approval-card.png'),
    fullPage: true,
  })

  await page.getByRole('button', { name: '批准并执行' }).click()
  expect(approvalPayload).toEqual({
    decision: 'APPROVE',
    expected_turn_version: 3,
    reason: 'operator approved',
  })
})

test('restores the last valid active session with replace navigation', async ({
  page,
}) => {
  const oldSession = makeSession({
    id: 'old-id',
    title: '旧会话',
    updated_at: '2026-11-30T09:00:00Z',
    latest_turn: null,
    messages: [],
  })
  const newSession = makeSession({
    id: 'new-id',
    title: '新会话',
    updated_at: '2026-11-30T10:00:00Z',
    latest_turn: null,
    messages: [],
  })
  await mockSessionWorkspace(page, oldSession, [oldSession, newSession])
  await page.route('**/api/v1/sessions/new-id', async (route) => {
    await route.fulfill({ json: newSession })
  })
  await page.route('**/api/v1/sessions/new-id/events?*', async (route) => {
    await route.fulfill({ json: [] })
  })
  await page.addInitScript(() =>
    localStorage.setItem('codeturn.last-session', 'old-id'),
  )

  await page.goto('/sessions')
  await page.goto('/')
  await expect(page).toHaveURL(/\/sessions\/old-id$/)
  await expect(page.getByRole('heading', { name: '旧会话' })).toBeVisible()

  await page.goBack()
  await expect(page).toHaveURL(/\/sessions$/)
})

test('opens the new chat page when no active session exists', async ({
  page,
}, testInfo) => {
  await page.route('**/api/v1/sessions', async (route) => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: [] })
      return
    }
    await route.continue()
  })

  await page.goto('/')
  await expect(page).toHaveURL(/\/sessions$/)
  await expect(page.getByRole('heading', { name: '新聊天' })).toBeVisible()
  await page.screenshot({
    path: testInfo.outputPath('new-chat.png'),
    fullPage: true,
  })
})

test('restores the unsent prompt and repository draft', async ({ page }) => {
  await mockSessionWorkspace(page)
  await page.route(
    '**/api/v1/workspaces/pick-repository',
    async (route) => {
      await route.fulfill({
        json: {
          repository_path: 'company/demo',
          cancelled: false,
        },
      })
    },
  )

  await page.goto('/sessions')
  await page.getByRole('textbox', { name: '首条消息' }).fill('先保留这段草稿')
  await page.getByRole('button', { name: '选择仓库' }).click()
  await expect(page.getByText('company/demo')).toBeVisible()

  await page.goto(`/sessions/${FIXED_SESSION_ID}`)
  const historyTrigger = page.getByRole('button', { name: '历史会话' })
  if (await historyTrigger.isVisible()) {
    await historyTrigger.click()
  }
  await page.getByRole('link', { name: '新聊天' }).click()
  await expect(page).toHaveURL(/\/sessions$/)

  await expect(page.getByRole('textbox', { name: '首条消息' })).toHaveValue(
    '先保留这段草稿',
  )
  await expect(page.getByText('company/demo')).toBeVisible()
})

test('preserves the new chat draft when atomic start fails', async ({ page }) => {
  await page.route('**/api/v1/sessions', async (route) => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: [] })
    } else {
      await route.continue()
    }
  })
  await page.route('**/api/v1/sessions/start', async (route) => {
    await route.fulfill({
      status: 500,
      json: {
        error: {
          code: "INTERNAL_ERROR",
          message: "暂时无法创建会话",
        },
      },
    })
  })

  await page.goto('/sessions')
  await page.getByRole('textbox', { name: '首条消息' }).fill('不要丢掉这段内容')
  await page.getByRole('button', { name: '开始会话' }).click()

  await expect(page.getByText('暂时无法创建会话')).toBeVisible()
  await expect(page.getByRole('textbox', { name: '首条消息' })).toHaveValue(
    '不要丢掉这段内容',
  )
  await expect(page.getByRole('heading', { name: '新聊天' })).toBeVisible()
})

test('renames a session and updates history', async ({ page }) => {
  const session = makeSession({
    title: '临时标题',
    latest_turn: null,
    messages: [],
  })
  await mockSessionWorkspace(page, session, [session])
  await page.unroute(`**/api/v1/sessions/${session.id}`)
  await page.route(`**/api/v1/sessions/${session.id}`, async (route) => {
    if (route.request().method() === 'PATCH') {
      const body = route.request().postDataJSON() as {
        title: string
        expected_session_version: number
      }
      session.title = body.title
      session.version = body.expected_session_version + 1
      await route.fulfill({ json: session })
      return
    }
    await route.fulfill({ json: session })
  })

  await page.goto(`/sessions/${session.id}`)
  await page.getByRole('button', { name: '重命名会话' }).click()
  const input = page.getByRole('textbox', { name: '会话名称' })
  await input.fill('手动名称')
  await page.getByRole('button', { name: '保存名称' }).click()

  await expect(page.getByRole('heading', { name: '手动名称' })).toBeVisible()
  const historyTrigger = page.getByRole('button', { name: '历史会话' })
  if (await historyTrigger.isVisible()) {
    await historyTrigger.click()
  }
  await expect(
    page.getByRole('link', { name: /手动名称/ }).first(),
  ).toBeVisible()
})

test('refreshes an automatic title when its event arrives', async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop', '标题事件只需单次覆盖')
  const session = makeSession({ title: '临时标题' })
  await mockSessionWorkspace(page, session, [session])
  await page.unroute(`**/api/v1/sessions/${session.id}`)
  await page.route(`**/api/v1/sessions/${session.id}`, async (route) => {
    await route.fulfill({ json: session })
  })
  await page.unroute(`**/api/v1/sessions/${session.id}/events?*`)
  await page.route(
    `**/api/v1/sessions/${session.id}/events?*`,
    async (route) => {
      await route.fulfill({ json: makeEvents(session.id) })
    },
  )
  await page.unroute(`**/api/v1/sessions/${session.id}/events/stream?*`)
  await page.route(
    `**/api/v1/sessions/${session.id}/events/stream?*`,
    async (route) => {
      session.title = '自动标题'
      await route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: `data: ${JSON.stringify({
          event_id: 'event-title',
          session_id: session.id,
          turn_id: null,
          step_id: null,
          sequence: 6,
          type: 'SESSION_TITLE_UPDATED',
          schema_version: 'codeturn-v1',
          created_at: NOW,
          payload: {
            old_title: '临时标题',
            title: '自动标题',
            source: 'AUTO',
          },
          causation_id: null,
          correlation_id: null,
        })}\n\n`,
      })
    },
  )

  await page.goto(`/sessions/${session.id}`)
  await expect(page.getByRole('heading', { name: '自动标题' })).toBeVisible({
    timeout: 10_000,
  })
})

test('evidence drawer adapts, traps focus when modal, and restores focus', async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop', '单次矩阵运行')
  await mockSessionWorkspace(page)
  await page.goto(`/sessions/${FIXED_SESSION_ID}`)

  for (const [viewport, expectedMode] of [
    [{ width: 1440, height: 900 }, 'push'],
    [{ width: 1024, height: 768 }, 'overlay'],
    [{ width: 390, height: 844 }, 'sheet'],
  ] as const) {
    await page.setViewportSize(viewport)
    await page.reload()
    const trigger = page.getByRole('button', { name: '执行记录' })
    await trigger.click()
    const drawer = page.getByRole('dialog', { name: '执行记录' })
    await expect(drawer).toHaveAttribute('data-evidence-mode', expectedMode)
    await expect(drawer.getByRole('tab', { name: '概览' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    if (expectedMode === 'push') {
      await page.screenshot({
        path: testInfo.outputPath('session-evidence-light.png'),
        fullPage: true,
      })
    }
    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(trigger).toBeFocused()
  }
})

test('light and dark layouts pass the required viewport matrix', async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop', '单次矩阵运行')
  await mockSessionWorkspace(page)
  await page.goto(`/sessions/${FIXED_SESSION_ID}`)

  const viewports = [
    { width: 1440, height: 900, name: '1440x900' },
    { width: 1024, height: 768, name: '1024x768' },
    { width: 768, height: 1024, name: '768x1024' },
    { width: 390, height: 844, name: '390x844' },
    { width: 320, height: 844, name: '320x844' },
  ] as const

  for (const theme of ['light', 'dark'] as const) {
    await page.evaluate(
      (selectedTheme) =>
        localStorage.setItem('codeturn.theme', selectedTheme),
      theme,
    )

    for (const viewport of viewports) {
      await page.setViewportSize(viewport)
      await page.reload()
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme)

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      )
      expect(overflow).toBe(false)

      const accessibility = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa'])
        .analyze()
      expect(accessibility.violations).toEqual([])

      await page.screenshot({
        path: testInfo.outputPath(
          `${theme}-${viewport.name}.png`,
        ),
        fullPage: true,
      })
    }
  }
})
