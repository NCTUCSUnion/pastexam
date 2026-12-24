import { readFileSync } from 'node:fs'
import { describe, it, expect, vi, beforeEach } from 'vitest'

const source = readFileSync('public/service-worker.js', 'utf8')

describe('service worker', () => {
  let handlers, worker, caches

  beforeEach(() => {
    handlers = {}
    worker = {
      addEventListener: (name, handler) => {
        handlers[name] = handler
      },
      skipWaiting: vi.fn(),
      registration: { showNotification: vi.fn() },
      clients: {
        claim: vi.fn(),
        matchAll: vi.fn(async () => []),
        openWindow: vi.fn(),
      },
    }
    caches = { keys: vi.fn(async () => ['old']), delete: vi.fn() }
    new Function('self', 'caches', source)(worker, caches)
  })

  // Resolves when the work passed to waitUntil is done
  async function fire(name, event = {}) {
    let work
    handlers[name]({ ...event, waitUntil: (promise) => (work = promise) })
    await work
  }

  it('clears old caches and never answers requests itself', async () => {
    await fire('activate')
    expect(caches.delete).toHaveBeenCalledWith('old')
    expect(handlers.fetch).toBeUndefined()
  })

  it('shows a push, replacing the one with the same tag', async () => {
    const message = { title: '微積分', body: '新考古題', url: '/archive?course=1', tag: 'course-1' }
    await fire('push', { data: { json: () => message } })
    expect(worker.registration.showNotification).toHaveBeenCalledWith(
      '微積分',
      expect.objectContaining({
        body: '新考古題',
        tag: 'course-1',
        data: { url: '/archive?course=1' },
      })
    )

    await fire('push', { data: null })
    expect(worker.registration.showNotification).toHaveBeenLastCalledWith(
      '交大資工考古題系統',
      expect.objectContaining({ data: { url: '/archive' } })
    )
  })

  it('opens the site, or uses the tab that has it open', async () => {
    const notification = { close: vi.fn(), data: { url: '/archive?course=1&archive=2' } }
    await fire('notificationclick', { notification })
    expect(notification.close).toHaveBeenCalled()
    expect(worker.clients.openWindow).toHaveBeenCalledWith('/archive?course=1&archive=2')

    worker.clients.openWindow.mockClear()
    const tab = () => ({ focused: false, focus: vi.fn(), postMessage: vi.fn() })
    const [first, second] = [tab(), { ...tab(), focused: true }]
    worker.clients.matchAll.mockResolvedValue([first, second])
    await fire('notificationclick', { notification })
    expect(worker.clients.openWindow).not.toHaveBeenCalled()
    expect(first.focus).not.toHaveBeenCalled()
    expect(second.focus).toHaveBeenCalled()
    expect(second.postMessage).toHaveBeenCalledWith({
      type: 'open',
      url: '/archive?course=1&archive=2',
    })
  })
})
