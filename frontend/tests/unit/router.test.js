import { beforeEach, describe, expect, it, vi } from 'vitest'

const authMocks = vi.hoisted(() => ({
  decodeToken: vi.fn(),
  getCurrentUser: vi.fn(),
  isAuthenticated: vi.fn(),
  setToken: vi.fn(),
}))
const restoreSessionMock = vi.hoisted(() => vi.fn())
const loadPageMock = vi.hoisted(() => vi.fn())

vi.mock('@/utils/auth.js', () => authMocks)
vi.mock('@/utils/session.js', () => ({ restoreSession: restoreSessionMock }))
vi.mock('@/utils/loadPage.js', () => ({ loadPage: loadPageMock }))
// Route components are lazily imported; keep them out of the test
vi.mock('@/views/Home.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/Archive.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/Admin.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/LoginCallback.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/NotFound.vue', () => ({ default: { template: '<div />' } }))

const { default: router } = await import('@/router/index.js')
const { getSessionJson } = await import('@/utils/storage')

function login({ admin = false, id = 1 } = {}) {
  authMocks.isAuthenticated.mockReturnValue(true)
  authMocks.getCurrentUser.mockReturnValue({ id, name: 'user', is_admin: admin })
}

async function visit(path) {
  await router.push(path)
  return router.currentRoute.value.name
}

describe('router guard', () => {
  beforeEach(async () => {
    vi.clearAllMocks()
    authMocks.isAuthenticated.mockReturnValue(false)
    authMocks.getCurrentUser.mockReturnValue(null)
    // Start every test from a neutral page
    await router.push('/does-not-exist')
  })

  it('sends guests from protected pages to home', async () => {
    expect(await visit('/archive')).toBe('Home')
    expect(await visit('/admin')).toBe('Home')
  })

  it('keeps the exam of a shared link until the archive page opens it', async () => {
    const link = '/archive?course=3&archive=42'
    expect(await visit(link)).toBe('Home')
    expect(getSessionJson('shared-archive')).toEqual({ courseId: 3, archiveId: 42 })

    sessionStorage.clear()
    login()
    await router.push(link)
    expect(router.currentRoute.value.fullPath).toBe('/archive')
    expect(getSessionJson('shared-archive')).toEqual({ courseId: 3, archiveId: 42 })

    sessionStorage.clear()
    await router.push('/archive?course=3&archive=x')
    expect(getSessionJson('shared-archive')).toBeNull()
  })

  it('keeps the page a shared link was opened from in the history', async () => {
    login({ admin: true })
    await visit('/admin')
    await router.push('/archive?course=3&archive=42')
    expect(router.currentRoute.value.fullPath).toBe('/archive')
    router.back()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('Admin'))
    sessionStorage.clear()
  })

  it('opens what a push notification is about after the login', async () => {
    expect(await visit('/archive?reports=open')).toBe('Home')
    login()
    await visit('/archive')
    expect(router.currentRoute.value.fullPath).toBe('/archive?reports=open')
    // Only once
    await router.push('/does-not-exist')
    await visit('/archive')
    expect(router.currentRoute.value.fullPath).toBe('/archive')
  })

  it('sends logged-in users from home to the archive', async () => {
    login()
    expect(await visit('/')).toBe('Archive')
  })

  it('only lets admins open the admin page', async () => {
    login()
    expect(await visit('/admin')).toBe('Archive')

    login({ admin: true })
    expect(await visit('/admin')).toBe('Admin')
  })

  it('restores the login session before deciding where a new tab may go', async () => {
    restoreSessionMock.mockImplementationOnce(async () => login())
    expect(await visit('/archive')).toBe('Archive')

    // Already logged in: nothing to restore
    restoreSessionMock.mockClear()
    await visit('/nowhere')
    expect(restoreSessionMock).not.toHaveBeenCalled()
  })

  it('loads the page anew when restoring makes the tab another user', async () => {
    login({ id: 1 })
    await visit('/archive')

    // The tab's own login ended and the browser's cookie belongs to user 2 by now
    authMocks.isAuthenticated.mockReturnValue(false)
    authMocks.getCurrentUser.mockReturnValue(null)
    restoreSessionMock.mockImplementationOnce(async () => login({ id: 2 }))
    await router.push('/')
    expect(loadPageMock).toHaveBeenCalledWith('/')

    // The same user again: nothing on the page is out of place
    loadPageMock.mockClear()
    authMocks.isAuthenticated.mockReturnValue(false)
    restoreSessionMock.mockImplementationOnce(async () => login({ id: 2 }))
    expect(await visit('/')).toBe('Archive')
    expect(loadPageMock).not.toHaveBeenCalled()
  })

  it('lets another user log in after a logout without loading the page anew', async () => {
    login({ id: 1 })
    await visit('/archive')
    authMocks.isAuthenticated.mockReturnValue(false)
    authMocks.getCurrentUser.mockReturnValue(null)
    expect(await visit('/')).toBe('Home')
    login({ id: 2 })
    expect(await visit('/archive')).toBe('Archive')
    expect(loadPageMock).not.toHaveBeenCalled()
  })

  it('does not restore an old session while a new login finishes', async () => {
    restoreSessionMock.mockClear()
    expect(await visit('/login/callback?code=abc')).toBe('LoginCallback')
    expect(restoreSessionMock).not.toHaveBeenCalled()
  })

  it('lets everyone reach unknown routes', async () => {
    expect(await visit('/nowhere')).toBe('NotFound')
  })

  it('does not log in from a token in the callback URL', async () => {
    // Tokens in links would let anyone log a victim into the attacker's account
    expect(await visit('/login/callback?token=forged')).toBe('LoginCallback')
    expect(authMocks.setToken).not.toHaveBeenCalled()
  })
})
