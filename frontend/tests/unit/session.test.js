import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const postMock = vi.hoisted(() => vi.fn())
vi.mock('axios', () => ({ default: { post: postMock } }))

import { getSessionUser, getToken, removeToken, setToken } from '@/utils/auth'
import { keepSessionAlive, refreshSession, restoreSession } from '@/utils/session'

const jwt = (uid, { expiresIn = 3600, n = 0 } = {}) =>
  `h.${btoa(JSON.stringify({ uid, n, exp: Math.floor(Date.now() / 1000) + expiresIn }))}.s`

const failure = (status) => Object.assign(new Error('failed'), status && { response: { status } })

const setLocks = (locks) =>
  Object.defineProperty(navigator, 'locks', { value: locks, configurable: true })

describe('session refresh', () => {
  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
    postMock.mockReset()
    setLocks(undefined)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('shares one refresh between concurrent callers', async () => {
    setToken(jwt(1))
    const renewed = jwt(1, { n: 1 })
    postMock.mockResolvedValue({ data: { access_token: renewed } })

    expect(await Promise.all([refreshSession(), refreshSession(), refreshSession()])).toEqual([
      true,
      true,
      true,
    ])
    expect(postMock).toHaveBeenCalledTimes(1)
    expect(postMock.mock.calls[0][0]).toMatch(/\/auth\/refresh$/)
    expect(postMock.mock.calls[0][2]).toMatchObject({ withCredentials: true })
    expect(getToken()).toBe(renewed)
  })

  it('takes turns with other tabs where Web Locks exist', async () => {
    const request = vi.fn((_name, _options, callback) => callback())
    setLocks({ request })
    setToken(jwt(1))
    postMock.mockResolvedValue({ data: { access_token: jwt(1) } })
    await refreshSession()
    expect(request).toHaveBeenCalledWith(
      'pastexam-refresh',
      expect.any(Object),
      expect.any(Function)
    )
  })

  it('stops waiting for a tab that never gives its turn back', async () => {
    vi.useFakeTimers()
    // Held by a suspended tab: only the signal ends the wait
    const request = vi.fn(
      (_name, { signal }) =>
        new Promise((_resolve, reject) =>
          signal.addEventListener('abort', () => reject(signal.reason))
        )
    )
    setLocks({ request })
    setToken(jwt(1))
    postMock.mockResolvedValue({ data: { access_token: jwt(1) } })
    const refreshed = refreshSession()
    await vi.advanceTimersByTimeAsync(14_999)
    expect(postMock).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(await refreshed).toBe(true)
    expect(postMock).toHaveBeenCalledTimes(1)
  })

  it('does not repeat a refresh that failed during its own turn', async () => {
    setLocks({ request: async (_name, _options, callback) => callback() })
    localStorage.setItem('session-user', '1')
    postMock.mockRejectedValue(failure(400))
    await expect(refreshSession()).rejects.toThrow('failed')
    expect(postMock).toHaveBeenCalledTimes(1)
  })

  it('does not ask without a session, e.g. for visitors and logins from before', async () => {
    sessionStorage.setItem('auth-token', jwt(1))
    expect(await refreshSession()).toBe(false)
    await restoreSession()
    expect(postMock).not.toHaveBeenCalled()
  })

  it('logs a new tab in', async () => {
    localStorage.setItem('session-user', '1')
    const token = jwt(1)
    postMock.mockResolvedValue({ data: { access_token: token } })
    await restoreSession()
    expect(getToken()).toBe(token)
  })

  it('forgets a session that is over', async () => {
    localStorage.setItem('session-user', '1')
    postMock.mockRejectedValue(failure(401))
    expect(await refreshSession()).toBe(false)
    expect(getSessionUser()).toBeNull()
  })

  it('keeps the session when the server cannot be asked', async () => {
    localStorage.setItem('session-user', '1')
    postMock.mockRejectedValue(failure())
    await expect(refreshSession()).rejects.toThrow('failed')
    await expect(restoreSession()).resolves.toBeUndefined()
    expect(getSessionUser()).toBe('1')
  })

  it.each([
    ['another tab was faster', 409],
    ['the response got lost', undefined],
    ['the gateway failed', 502],
  ])('asks again at once when %s', async (_reason, status) => {
    vi.useFakeTimers()
    localStorage.setItem('session-user', '1')
    postMock.mockRejectedValueOnce(failure(status))
    postMock.mockResolvedValueOnce({ data: { access_token: jwt(1) } })
    const refreshed = refreshSession()
    await vi.advanceTimersByTimeAsync(300)
    expect(await refreshed).toBe(true)
    expect(postMock).toHaveBeenCalledTimes(2)
    // Both within the 5 s in which the server still answers the old cookie
    expect(postMock.mock.calls[0][2].timeout + 300).toBeLessThan(5000)
  })

  it('finishes a refresh even if the page goes away', async () => {
    setToken(jwt(1))
    postMock.mockResolvedValue({ data: { access_token: jwt(1) } })
    await refreshSession()
    expect(postMock.mock.calls[0][2]).toMatchObject({
      adapter: 'fetch',
      fetchOptions: { keepalive: true },
    })
  })

  it('never takes over the login of another user in another tab', async () => {
    const own = jwt(1)
    setToken(own)
    // Another tab logged in as user 2: the cookie is theirs now
    localStorage.setItem('session-user', '2')
    expect(await refreshSession()).toBe(false)
    expect(postMock).not.toHaveBeenCalled()

    removeToken()
    expect(getSessionUser()).toBe('2')
  })

  it('stays logged out when the user logs out during a refresh', async () => {
    setToken(jwt(1))
    let answer
    postMock.mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const refreshed = refreshSession()
    removeToken()
    answer({ data: { access_token: jwt(1) } })
    expect(await refreshed).toBe(false)
    expect(getToken()).toBeNull()
  })

  it('renews a token about to expire as soon as the page opens', () => {
    vi.useFakeTimers()
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValueOnce('visible')
    postMock.mockResolvedValue({ data: { access_token: jwt(1) } })
    setToken(jwt(1, { expiresIn: 90 }))
    keepSessionAlive()
    expect(postMock).toHaveBeenCalledTimes(1)
  })

  it('renews shortly before expiry, only while the page is visible', async () => {
    vi.useFakeTimers()
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    postMock.mockImplementation(async () => ({
      data: { access_token: jwt(1, { expiresIn: 600 }) },
    }))
    setToken(jwt(1, { expiresIn: 600 }))
    keepSessionAlive()

    await vi.advanceTimersByTimeAsync(470_000)
    expect(postMock).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(40_000)
    expect(postMock).toHaveBeenCalledTimes(1)

    visibility.mockReturnValue('hidden')
    await vi.advanceTimersByTimeAsync(900_000)
    expect(postMock).toHaveBeenCalledTimes(1)
    visibility.mockReturnValue('visible')
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(0)
    expect(postMock).toHaveBeenCalledTimes(2)
    visibility.mockRestore()
  })
})
