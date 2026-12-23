import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ getState: vi.fn(), saveDevice: vi.fn(), removeDevice: vi.fn() }))
const browser = vi.hoisted(() => ({
  getPushSubscription: vi.fn(),
  isSubscribedWith: vi.fn(() => true),
  subscribeBrowser: vi.fn(),
}))
vi.mock('@/api', () => ({ pushService: api }))
vi.mock('@/utils/webPush', () => browser)

import { usePush } from '@/utils/usePush'

const answer = (preferences, public_key = 'key') => ({
  data: { public_key, preferences, courses: [] },
})

describe('usePush', () => {
  const push = usePush()
  const subscription = { endpoint: 'e', unsubscribe: vi.fn(async () => true), toJSON: () => ({}) }

  beforeEach(() => {
    vi.clearAllMocks()
    push.reset()
    browser.getPushSubscription.mockResolvedValue(subscription)
    browser.subscribeBrowser.mockResolvedValue(subscription)
  })

  it('ends the subscription another user left in this browser', async () => {
    api.getState.mockResolvedValue(answer(null))
    await push.load()
    expect(subscription.unsubscribe).toHaveBeenCalledTimes(1)
    expect(push.state.preferences).toBeNull()
  })

  it('keeps the own one, and any while the server has push disabled', async () => {
    api.getState.mockResolvedValueOnce(answer({ announcement: true }))
    await push.load()
    expect(push.state.preferences).toEqual({ announcement: true })
    api.getState.mockResolvedValueOnce(answer(null, null))
    await push.load()
    expect(subscription.unsubscribe).not.toHaveBeenCalled()
  })

  it('does not end the one that another tab is saving', async () => {
    // Web Locks: one callback at a time
    let last = Promise.resolve()
    const request = vi.fn((_name, _options, callback) => (last = last.then(callback)))
    vi.stubGlobal('navigator', { locks: { request } })
    let saved
    api.saveDevice.mockReturnValue(new Promise((resolve) => (saved = resolve)))
    api.getState.mockResolvedValue(answer({ announcement: true }))

    const enabling = push.enableDevice({ announcement: true })
    const loading = push.load()
    await vi.waitFor(() => expect(api.saveDevice).toHaveBeenCalled())
    expect(api.getState).not.toHaveBeenCalled()
    saved()
    await Promise.all([enabling, loading])
    vi.unstubAllGlobals()

    expect(new Set(request.mock.calls.map(([name]) => name)).size).toBe(1)
    expect(subscription.unsubscribe).not.toHaveBeenCalled()
    expect(push.state.preferences).toEqual({ announcement: true })
  })

  it('does not wait for ever for a tab that keeps its turn', async () => {
    vi.useFakeTimers()
    const request = (_name, { signal }) =>
      new Promise((_resolve, reject) =>
        signal.addEventListener('abort', () => reject(signal.reason))
      )
    vi.stubGlobal('navigator', { locks: { request } })
    api.getState.mockResolvedValue(answer({ announcement: true }))
    const loading = push.load()
    await vi.advanceTimersByTimeAsync(15_000)
    await loading
    vi.unstubAllGlobals()
    vi.useRealTimers()
    expect(api.getState).toHaveBeenCalledTimes(1)
  })

  it('asks for nothing when the user logged out while waiting for the turn', async () => {
    let start
    const request = (_name, _options, callback) =>
      new Promise((resolve) => (start = () => resolve(callback())))
    vi.stubGlobal('navigator', { locks: { request } })
    const loading = push.load()
    push.reset()
    start()
    await loading
    vi.unstubAllGlobals()
    expect(api.getState).not.toHaveBeenCalled()
  })
})
