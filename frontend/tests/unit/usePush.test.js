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

  it('does not end the one that is being saved', async () => {
    let saved
    api.saveDevice.mockReturnValue(new Promise((resolve) => (saved = resolve)))
    let answered
    api.getState.mockReturnValueOnce(new Promise((resolve) => (answered = resolve)))
    const early = push.load()
    await vi.waitFor(() => expect(api.getState).toHaveBeenCalled())

    const enabling = push.enableDevice({ announcement: true })
    answered(answer(null))
    await early
    const late = push.load()
    api.getState.mockResolvedValueOnce(answer({ announcement: true }))
    saved()
    await Promise.all([enabling, late])
    expect(subscription.unsubscribe).not.toHaveBeenCalled()
    expect(push.state.preferences).toEqual({ announcement: true })
  })
})
