import { test as base, expect } from '@playwright/test'
import { JSON_HEADERS } from './constants'
import { buildJwt } from './jwt'

const userTest = base.extend({
  context: async ({ browser }, use) => {
    const context = await browser.newContext()

    const token = buildJwt({
      uid: 2,
      email: 'user@example.com',
      name: '一般使用者',
      is_admin: false,
      exp: Math.floor(Date.now() / 1000) + 3600,
    })

    await context.addInitScript((value: string) => {
      window.sessionStorage.setItem('auth-token', value)
    }, token)

    // The token above is not real, so the backend would answer 401 and log the user out
    await context.route('**/api/push/state', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({ public_key: null, preferences: null, courses: [] }),
      })
    })
    await context.route('**/api/users/me/archives', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({ favorites: { items: [], ids: [] }, recent: [] }),
      })
    })

    await use(context)
  },
})

export { userTest }
export { expect }
