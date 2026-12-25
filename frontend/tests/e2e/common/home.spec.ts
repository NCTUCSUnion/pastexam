import { test, expect } from '@playwright/test'
import { clickWhenVisible } from '../support/ui'

const STAT_LABELS = ['使用者總數', '總下載次數', '線上人數', '考古題總數', '課程總數', '今日活躍']

test.describe('Home page', () => {
  test('login button opens the login dialog with NYCU OAuth', async ({ page }) => {
    await page.route('**/api/auth/providers', async (route) => {
      await route.fulfill({ json: { google: false } })
    })
    await page.route('**/api/auth/oauth/login', async (route) => {
      await route.fulfill({
        status: 200,
        body: '<html><body>OAuth Mock</body></html>',
        headers: { 'content-type': 'text/html' },
      })
    })

    await page.goto('/')

    const loginButton = page.getByRole('button', { name: '登入' })
    await expect(loginButton).toBeVisible({ timeout: 15000 })
    await clickWhenVisible(loginButton)

    const loginDialog = page.getByRole('dialog', { name: '登入' })
    await expect(loginDialog).toBeVisible()
    // Without Google configured only the NYCU option is offered
    await expect(loginDialog.getByRole('button', { name: 'Google OAuth' })).toHaveCount(0)
    const nycuButton = loginDialog.getByRole('button', { name: 'NYCU OAuth' })

    await Promise.all([page.waitForURL('**/api/auth/oauth/login'), clickWhenVisible(nycuButton)])

    await expect(page).toHaveURL(/\/api\/auth\/oauth\/login$/)
  })

  test('login dialog offers Google OAuth when it is configured', async ({ page }) => {
    await page.route('**/api/auth/providers', async (route) => {
      await route.fulfill({ json: { google: true } })
    })
    await page.route('**/api/auth/google/login', async (route) => {
      await route.fulfill({
        status: 200,
        body: '<html><body>Google Mock</body></html>',
        headers: { 'content-type': 'text/html' },
      })
    })

    await page.goto('/')

    const loginButton = page.getByRole('button', { name: '登入' })
    await expect(loginButton).toBeVisible({ timeout: 15000 })
    await clickWhenVisible(loginButton)

    const loginDialog = page.getByRole('dialog', { name: '登入' })
    await expect(loginDialog).toBeVisible()
    await expect(loginDialog.getByRole('button', { name: 'NYCU OAuth' })).toBeVisible()
    const googleButton = loginDialog.getByRole('button', { name: 'Google OAuth' })

    await Promise.all([page.waitForURL('**/api/auth/google/login'), clickWhenVisible(googleButton)])
    await expect(page).toHaveURL(/\/api\/auth\/google\/login$/)
  })

  test('shows which header button the keyboard is on', async ({ page }) => {
    await page.goto('/')
    const themeToggle = page.locator(
      '.navbar button:has(.pi.pi-sun), .navbar button:has(.pi.pi-moon)'
    )
    await expect(themeToggle).toBeVisible()
    const outline = () => themeToggle.evaluate((button) => getComputedStyle(button).outlineStyle)

    await themeToggle.click()
    expect(await outline()).toBe('none')
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Tab')
    await expect(themeToggle).toBeFocused()
    expect(await outline()).toBe('solid')
  })

  test('renders hero section with backend data and interactive navbar', async ({ page }) => {
    await page.goto('/')

    const navbar = page.locator('.navbar')
    await expect(navbar).toBeVisible()
    await expect(navbar.locator('img')).toBeVisible()
    const loginButton = page.getByRole('button', { name: '登入' })
    await expect(loginButton).toBeVisible({ timeout: 15000 })

    const themeToggle = navbar.locator('button:has(.pi.pi-sun), button:has(.pi.pi-moon)').first()
    await expect(themeToggle).toBeVisible()
    const initialTheme = await page.evaluate(() =>
      document.documentElement.classList.contains('dark')
    )
    await clickWhenVisible(themeToggle)
    await expect
      .poll(async () => page.evaluate(() => document.documentElement.classList.contains('dark')))
      .not.toBe(initialTheme)

    await expect(page.getByRole('heading', { name: '交大資工考古題系統' })).toBeVisible()

    await clickWhenVisible(loginButton)
    const loginDialog = page.getByRole('dialog', { name: '登入' })
    await expect(loginDialog).toBeVisible()
    const closeButton = page.getByRole('button', { name: 'Close' })
    await expect(closeButton).toBeVisible()
    await clickWhenVisible(closeButton)
    await expect(loginDialog).toBeHidden({ timeout: 5000 })

    const loader = page.getByText('Initializing source...', { exact: false })
    await expect(loader).toBeHidden({ timeout: 15000 })

    const codeBlock = page.locator('.code-container code')
    await expect(codeBlock).toHaveText(/\S/, { timeout: 15000 })
    await expect(codeBlock).not.toContainText('API connection failed')

    const languageBadge = page.locator('.language-badge')
    await expect(languageBadge).toHaveText(/[a-z]+/i)

    const statCards = page.locator('.stat-card')
    await expect(statCards).toHaveCount(STAT_LABELS.length, { timeout: 15000 })

    for (const label of STAT_LABELS) {
      const card = statCards.filter({ hasText: label })
      await expect(card, `${label} card should be visible`).toBeVisible()
      const value = card.locator('.text-xs').last()
      await expect(value).toHaveText(/^[0-9]+$/, { timeout: 15000 })
    }
  })

  test('keeps the statistics below the code on a phone held sideways', async ({ page }) => {
    await page.setViewportSize({ width: 740, height: 360 })
    await page.route('**/api/meme', (route) =>
      route.fulfill({ json: { content: 'a = 1\n'.repeat(12), language: 'python' } })
    )
    await page.goto('/')
    await expect(page.locator('.code-container code')).toHaveText(/(a = 1\s*){12}/, {
      timeout: 15000,
    })
    await expect(page.locator('.stat-card')).toHaveCount(STAT_LABELS.length)

    const code = await page.locator('.code-container pre').boundingBox()
    const cards = await page.locator('.statistics-panel').boundingBox()
    expect(cards!.y).toBeGreaterThanOrEqual(code!.y + code!.height)
    await page.locator('.stat-card').last().scrollIntoViewIfNeeded()
    await expect(page.locator('.stat-card').last()).toBeInViewport()
  })
})
