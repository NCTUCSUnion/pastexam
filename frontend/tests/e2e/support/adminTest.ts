import { test as base, expect } from '@playwright/test'
import { E2E_TOKEN_KEY } from './constants'

const AUTH_FILE = 'playwright/.auth/admin.json'

const adminTest = base.extend({
  context: async ({ browser }, use) => {
    const context = await browser.newContext({
      storageState: AUTH_FILE,
    })

    await context.addInitScript((key: string) => {
      const token = window.localStorage.getItem(key)
      if (token) {
        window.sessionStorage.setItem('auth-token', token)
      }
    }, E2E_TOKEN_KEY)

    await use(context)
  },
})

export { adminTest }
export { expect }
