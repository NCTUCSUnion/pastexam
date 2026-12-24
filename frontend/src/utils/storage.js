export const STORAGE_KEYS = {
  local: {
    THEME_PREFERENCE: 'theme-preference',
    NOTIFICATION_LAST_SEEN: 'notification-last-seen',
    NOTIFICATION_SEEN: 'notification-seen',
    SELECTED_SUBJECT: 'selected-subject',
    ADMIN_CURRENT_TAB: 'admin-current-tab',
    // Older versions kept a copy of the token here. It is never read, only cleared.
    LEGACY_AUTH_TOKEN: 'auth-token',
    // Id of the user the refresh cookie belongs to. Scripts cannot see the cookie, so
    // this tells a new tab whether there is a login to restore.
    SESSION_USER: 'session-user',
    DISCUSSION_DESKTOP_DEFAULT_OPEN: 'discussion-desktop-default-open',
  },
  session: {
    AUTH_TOKEN: 'auth-token',
    // The shared exam to open once the archive page shows
    SHARED_ARCHIVE: 'shared-archive',
    // What a clicked push notification leads to, while the user logs in
    PUSH_TARGET: 'push-target',
  },
}

function getStore(type) {
  if (typeof window === 'undefined') return null
  return type === 'session' ? window.sessionStorage : window.localStorage
}

const getStorageItem = (type, key) => getStore(type)?.getItem(key) ?? null

const setStorageItem = (type, key, value) => getStore(type)?.setItem(key, value)

const removeStorageItem = (type, key) => getStore(type)?.removeItem(key)

function getStorageJson(type, key) {
  const raw = getStorageItem(type, key)
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch {
    return null
  }
}

const setStorageJson = (type, key, value) => setStorageItem(type, key, JSON.stringify(value))

export function getLocalItem(key) {
  return getStorageItem('local', key)
}

export function setLocalItem(key, value) {
  setStorageItem('local', key, value)
}

export function removeLocalItem(key) {
  removeStorageItem('local', key)
}

export function getLocalJson(key) {
  return getStorageJson('local', key)
}

export function setLocalJson(key, value) {
  setStorageJson('local', key, value)
}

export function getSessionItem(key) {
  return getStorageItem('session', key)
}

export function setSessionItem(key, value) {
  setStorageItem('session', key, value)
}

export function removeSessionItem(key) {
  removeStorageItem('session', key)
}

export function getSessionJson(key) {
  return getStorageJson('session', key)
}

export function setSessionJson(key, value) {
  setStorageJson('session', key, value)
}
