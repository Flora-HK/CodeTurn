import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { basename, join } from 'node:path'

test('person creates a session, sends a message, and sees execution evidence', async ({
  page,
}, testInfo) => {
  const suffix = `${testInfo.project.name}-${Date.now()}`
  const title = `Runtime walkthrough ${suffix}`
  const created = await page.request.post('/api/v1/sessions', {
    headers: { 'Idempotency-Key': `create-ui-session-${suffix}` },
    data: { mode: 'CHAT', title },
  })
  expect(created.ok()).toBeTruthy()
  const session = (await created.json()) as { id: string }

  await page.goto(`/sessions/${session.id}`)
  await expect(page.getByRole('heading', { name: title })).toBeVisible()

  const message = '请解释 Turn 与 Event 的关系。'
  await page.getByRole('textbox', { name: '发送消息' }).fill(message)
  await page.getByRole('button', { name: '发送消息' }).click()

  await expect(page.getByText(message, { exact: true })).toBeVisible()
  await expect(
    page
      .getByText(/当前未配置真实模型。CodeTurn Session、Turn、Event 和工具证据已可用。/)
      .first(),
  ).toBeVisible()
  await expect(page.getByText('实时连接')).toBeVisible()

  const accessibility = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze()
  expect(accessibility.violations).toEqual([])

  await page.screenshot({
    path: testInfo.outputPath('session-workbench.png'),
    fullPage: true,
  })
})

test('person creates a project session and inspects the bound repository', async ({
  page,
}, testInfo) => {
  const title = `Repository walkthrough ${testInfo.project.name}-${Date.now()}`
  const repo = mkdtempSync(join('E:/Projects', 'codeturn-e2e-'))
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

    await page.goto('/sessions')
    await page.getByRole('button', { name: '仓库' }).click()
    await page.getByLabel('仓库相对路径').fill(basename(repo))
    await page.getByRole('textbox', { name: '新建会话' }).fill(title)
    await page.getByRole('button', { name: '创建会话' }).click()

    await expect(page.getByRole('heading', { name: title })).toBeVisible({
      timeout: 30_000,
    })
    await expect(page.getByText('READY', { exact: true })).toBeVisible()

    await page
      .getByRole('textbox', { name: '发送消息' })
      .fill('请分析这个仓库的目录结构。')
    await page.getByRole('button', { name: '发送消息' }).click()

    await expect(page.getByText(/隔离仓库中的可见文件/).first()).toBeVisible({
      timeout: 30_000,
    })
    await expect(page.getByText('list_files').first()).toBeVisible()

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

test('person reviews and approves a pending write tool', async ({ page }, testInfo) => {
  const sessionId = '00000000-0000-4000-8000-000000000901'
  const turnId = '00000000-0000-4000-8000-000000000902'
  const approvalId = '00000000-0000-4000-8000-000000000903'
  const pendingTurn = {
    id: turnId,
    session_id: sessionId,
    user_message_id: '00000000-0000-4000-8000-000000000904',
    status: 'WAITING_APPROVAL',
    base_commit: 'a'.repeat(40),
    result_commit: null,
    current_step: 1,
    tool_call_count: 0,
    last_event_sequence: 8,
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
      tool_calls_completed: 0,
      input_tokens: 20,
      output_tokens: 10,
      cost_usd: '0',
      elapsed_seconds: 1,
    },
    pending_approval: {
      approval_id: approvalId,
      tool_call_id: '00000000-0000-4000-8000-000000000905',
      tool_name: 'apply_patch',
      arguments_digest: 'b'.repeat(64),
      arguments_preview: { patch_bytes: 121, changed_paths: ['src/value.py'] },
      reason: 'Apply reviewed patch',
      requested_at: '2026-11-29T12:00:00Z',
    },
    outcome: null,
    failure_code: null,
    version: 3,
    created_at: '2026-11-29T12:00:00Z',
    updated_at: '2026-11-29T12:00:01Z',
    completed_at: null,
  }
  const session = {
    id: sessionId,
    mode: 'PROJECT',
    title: 'Review pending patch',
    repository_ref: 'local:repairpilot',
    base_commit: 'a'.repeat(40),
    workspace_state: 'READY',
    status: 'ACTIVE',
    active_turn_id: turnId,
    session_context_artifact_id: null,
    last_event_sequence: 8,
    version: 2,
    created_at: '2026-11-29T12:00:00Z',
    updated_at: '2026-11-29T12:00:01Z',
    latest_turn: pendingTurn,
    messages: [],
  }
  let approvalPayload: Record<string, unknown> | null = null

  await page.route(`**/api/v1/sessions/${sessionId}`, async (route) => {
    await route.fulfill({ json: session })
  })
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
          created_at: '2026-11-29T12:00:00Z',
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
    `**/api/v1/sessions/${sessionId}/events/stream?*`,
    async (route) => {
      await route.fulfill({
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
        body: ': connected\n\n',
      })
    },
  )
  await page.route(`**/api/v1/sessions/${sessionId}/artifacts`, async (route) => {
    await route.fulfill({ json: [] })
  })
  await page.route(
    '**/api/v1/sessions/' +
      sessionId +
      '/artifacts/00000000-0000-4000-8000-000000000907',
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
  await expect(page.getByText('apply_patch')).toBeVisible()
  await expect(page.getByText('上下文已压缩')).toBeVisible()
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
