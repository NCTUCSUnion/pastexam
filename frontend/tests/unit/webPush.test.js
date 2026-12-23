import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import {
  getPushSubscription,
  getPushSupport,
  registerServiceWorker,
  requestPushPermission,
  subscribeBrowser,
} from '@/utils/webPush'

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1'
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605.1.15'
// "key1" and "key2" in base64url
const KEY = 'a2V5MQ'
const OTHER_KEY = new TextEncoder().encode('key2').buffer

const pushManager = { getSubscription: vi.fn(), subscribe: vi.fn() }
const registration = { pushManager }
const serviceWorker = {
  register: vi.fn(async () => registration),
  getRegistration: vi.fn(async () => registration),
  ready: Promise.resolve(registration),
  addEventListener: vi.fn(),
}

function setNavigator({ userAgent = 'Chrome', maxTouchPoints = 0, standalone, push = true } = {}) {
  vi.stubGlobal('navigator', { userAgent, maxTouchPoints, standalone, serviceWorker })
  if (push) {
    vi.stubGlobal('PushManager', class {})
    vi.stubGlobal('Notification', { requestPermission: vi.fn(async () => 'granted') })
  }
}

describe('webPush', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    pushManager.getSubscription.mockResolvedValue(null)
    pushManager.subscribe.mockResolvedValue({ endpoint: 'new' })
  })
  afterEach(() => vi.unstubAllGlobals())

  it.each([
    ['a browser with push', {}, 'supported'],
    ['a browser without push', { push: false }, 'unsupported'],
    ['an iPhone tab', { userAgent: IPHONE, push: false }, 'install'],
    ['an iPad tab', { userAgent: MAC, maxTouchPoints: 5, push: false }, 'install'],
    ['a Mac without push', { userAgent: MAC, push: false }, 'unsupported'],
    ['an old iPhone', { userAgent: IPHONE, standalone: true, push: false }, 'unsupported'],
    ['the home screen', { userAgent: IPHONE, standalone: true }, 'supported'],
  ])('knows whether %s supports push', (_name, options, expected) => {
    setNavigator(options)
    expect(getPushSupport()).toBe(expected)
  })

  it('does not ask for a permission that is of no use', async () => {
    setNavigator({ push: false })
    await expect(requestPushPermission()).resolves.toBe('unsupported')
    setNavigator()
    await expect(requestPushPermission()).resolves.toBe('granted')
  })

  it('has no subscription where push is missing or failing', async () => {
    setNavigator({ push: false })
    await expect(getPushSubscription()).resolves.toBeNull()

    vi.spyOn(console, 'warn').mockImplementation(() => {})
    setNavigator()
    pushManager.getSubscription.mockRejectedValueOnce(new Error('AbortError'))
    await expect(getPushSubscription()).resolves.toBeNull()
    serviceWorker.getRegistration.mockResolvedValueOnce(undefined)
    await expect(getPushSubscription()).resolves.toBeNull()
  })

  it('replaces a subscription made with an older server key', async () => {
    setNavigator()
    const old = { options: { applicationServerKey: OTHER_KEY }, unsubscribe: vi.fn() }
    pushManager.getSubscription.mockResolvedValue(old)
    await expect(subscribeBrowser(KEY)).resolves.toEqual({ endpoint: 'new' })
    expect(old.unsubscribe).toHaveBeenCalled()
    const options = pushManager.subscribe.mock.calls[0][0]
    expect(options.userVisibleOnly).toBe(true)
    expect(new TextDecoder().decode(options.applicationServerKey)).toBe('key1')

    const current = {
      options: { applicationServerKey: new TextEncoder().encode('key1').buffer },
      unsubscribe: vi.fn(),
    }
    pushManager.getSubscription.mockResolvedValue(current)
    await subscribeBrowser(KEY)
    expect(current.unsubscribe).not.toHaveBeenCalled()
  })

  it('opens the page of a clicked notification', async () => {
    setNavigator()
    const onOpen = vi.fn()
    await registerServiceWorker({ onOpen })
    expect(serviceWorker.register).toHaveBeenCalledWith('/service-worker.js')
    const [event, listener] = serviceWorker.addEventListener.mock.calls[0]
    expect(event).toBe('message')
    listener({ data: { type: 'other' } })
    listener({ data: { type: 'open', url: '/archive?course=1&archive=2' } })
    expect(onOpen.mock.calls).toEqual([['/archive?course=1&archive=2']])
  })
})
