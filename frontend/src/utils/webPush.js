// The browser's side of push notifications. What the server knows is in usePush.js.

const WORKER_URL = '/service-worker.js'

// `onOpen` gets the path of the page to show when a notification is clicked while the
// site is open
export async function registerServiceWorker({ onOpen }) {
  if (!('serviceWorker' in navigator)) return
  navigator.serviceWorker.addEventListener('message', ({ data }) => {
    if (data?.type === 'open') onOpen(data.url)
  })
  try {
    await navigator.serviceWorker.register(WORKER_URL)
  } catch (error) {
    console.warn('Failed to register the service worker:', error)
  }
}

function isIos() {
  // iPadOS pretends to be a Mac, but no Mac has a touch screen
  return (
    /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.userAgent.includes('Macintosh') && navigator.maxTouchPoints > 1)
  )
}

function isOpenedFromHomeScreen() {
  return (
    navigator.standalone === true ||
    window.matchMedia?.('(display-mode: standalone)').matches === true
  )
}

// 'supported', 'unsupported', or 'install' where only sites on the home screen can push
export function getPushSupport() {
  if ('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window) {
    return 'supported'
  }
  return isIos() && !isOpenedFromHomeScreen() ? 'install' : 'unsupported'
}

// Call it before awaiting anything in a click handler: browsers only ask right after a click
export async function requestPushPermission() {
  if (getPushSupport() !== 'supported') return 'unsupported'
  return Notification.requestPermission()
}

export async function getPushSubscription() {
  if (getPushSupport() !== 'supported') return null
  try {
    const registration = await navigator.serviceWorker.getRegistration()
    return (await registration?.pushManager.getSubscription()) ?? null
  } catch (error) {
    console.warn('Failed to read the push subscription:', error)
    return null
  }
}

function decodeKey(publicKey) {
  const binary = atob(publicKey.replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(binary, (char) => char.charCodeAt(0))
}

// Pushes only arrive while the server still has the key the browser subscribed with
export function isSubscribedWith(subscription, publicKey) {
  const used = subscription?.options?.applicationServerKey
  if (!used || !publicKey) return false
  return String(new Uint8Array(used)) === String(decodeKey(publicKey))
}

export async function subscribeBrowser(publicKey) {
  await navigator.serviceWorker.register(WORKER_URL)
  const { pushManager } = await navigator.serviceWorker.ready
  const current = await pushManager.getSubscription()
  if (current && !isSubscribedWith(current, publicKey)) await current.unsubscribe()
  return pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: decodeKey(publicKey),
  })
}
