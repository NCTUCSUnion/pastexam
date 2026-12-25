import { test as setup, expect } from '@playwright/test'
import { clickWhenVisible } from './support/ui'
import { E2E_TOKEN_KEY } from './support/constants'

const AUTH_FILE = 'playwright/.auth/admin.json'

const resolveEnv = () => {
  const globalProcess = (globalThis as { process?: { env?: Record<string, string | undefined> } })
    .process
  return globalProcess?.env ?? {}
}

const env = resolveEnv()
const ADMIN_USERNAME = env.PLAYWRIGHT_ADMIN_USERNAME ?? 'admin'
const ADMIN_PASSWORD = env.PLAYWRIGHT_ADMIN_PASSWORD ?? 'admin'

setup('authenticate as admin', async ({ page }) => {
  await page.goto('/')

  const loginButton = page.getByRole('button', { name: '登入' })
  await expect(loginButton).toBeVisible({ timeout: 15000 })
  await clickWhenVisible(loginButton)

  const loginDialog = page.getByRole('dialog', { name: '登入' })
  await expect(loginDialog).toBeVisible()

  const usernameInput = loginDialog.locator('input#username')
  const passwordInput = loginDialog.locator('input[type="password"]')
  await expect(usernameInput).toBeVisible()
  await expect(passwordInput).toBeVisible()

  await usernameInput.fill(ADMIN_USERNAME)
  await passwordInput.fill(ADMIN_PASSWORD)

  const submitButton = loginDialog.getByRole('button', { name: '登入' })
  await clickWhenVisible(submitButton)

  await page.waitForURL('**/archive', { timeout: 15000 })
  await expect(page).toHaveURL(/\/archive$/)

  // storageState only keeps localStorage, so park the session token under a test-only key;
  // adminTest copies it back into sessionStorage, where the app reads it
  const token = await page.evaluate(() => window.sessionStorage.getItem('auth-token'))
  if (token) {
    await page.evaluate(
      ([key, value]) => {
        window.localStorage.setItem(key, value)
      },
      [E2E_TOKEN_KEY, token]
    )
  } else {
    throw new Error('Expected auth token after login but none was found')
  }

  await page.context().storageState({ path: AUTH_FILE })
})

export {}
