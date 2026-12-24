self.addEventListener('install', () => self.skipWaiting())

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys()
      await Promise.all(keys.map((k) => caches.delete(k)))
      await self.clients.claim()
    })()
  )
})

// The message is built in backend/app/utils/push.py
self.addEventListener('push', (event) => {
  const { title, body, url, tag } = event.data?.json() ?? {}
  // Browsers require every push to show something
  event.waitUntil(
    self.registration.showNotification(title || '交大資工考古題系統', {
      body,
      tag,
      icon: '/favicon-bright/android-chrome-192x192.png',
      lang: 'zh-TW',
      data: { url: url || '/archive' },
    })
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const { url } = event.notification.data
  event.waitUntil(
    (async () => {
      const tabs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const tab = tabs.find((client) => client.focused) ?? tabs[0]
      if (!tab) {
        await self.clients.openWindow(url)
        return
      }
      await tab.focus()
      // The page goes there itself: loading it anew would lose what the user was doing
      tab.postMessage({ type: 'open', url })
    })()
  )
})
