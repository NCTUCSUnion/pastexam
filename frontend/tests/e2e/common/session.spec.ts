import { test, expect } from '@playwright/test'
import { clickWhenVisible } from '../support/ui'

const env =
  (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {}

test('a login carries over to new tabs until the user logs out', async ({ page, context }) => {
  await page.goto('/')
  await clickWhenVisible(page.getByRole('button', { name: '登入' }), { timeout: 15000 })
  const loginDialog = page.getByRole('dialog', { name: '登入' })
  await loginDialog.locator('input#username').fill(env.PLAYWRIGHT_ADMIN_USERNAME ?? 'admin')
  await loginDialog.locator('input[type="password"]').fill(env.PLAYWRIGHT_ADMIN_PASSWORD ?? 'admin')
  await clickWhenVisible(loginDialog.getByRole('button', { name: '登入' }))
  await page.waitForURL('**/archive', { timeout: 15000 })

  const secondTab = await context.newPage()
  await secondTab.goto('/')
  await expect(secondTab).toHaveURL(/\/archive$/)

  await clickWhenVisible(page.getByRole('button', { name: '登出' }))
  await expect(page).toHaveURL(/\/$/)

  // Logging out ends the whole session, also for the tab that is still open
  await secondTab.reload()
  await expect(secondTab).toHaveURL(/\/$/)
  const thirdTab = await context.newPage()
  await thirdTab.goto('/archive')
  await expect(thirdTab).toHaveURL(/\/$/)
})
