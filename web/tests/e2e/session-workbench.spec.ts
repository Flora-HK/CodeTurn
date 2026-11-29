import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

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
  await page.goto('/sessions')
  await page.getByRole('button', { name: '仓库' }).click()
  await page.getByLabel('仓库相对路径').fill('repairpilot')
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
})
