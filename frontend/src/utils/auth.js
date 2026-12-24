import {
  STORAGE_KEYS,
  getLocalItem,
  getSessionItem,
  setLocalItem,
  setSessionItem,
  removeSessionItem,
  removeLocalItem,
} from './storage'

const TOKEN_KEY = STORAGE_KEYS.session.AUTH_TOKEN

export function decodeToken(token) {
  if (!token) return null

  try {
    const base64Url = token.split('.')[1]
    const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/')
    const jsonPayload = decodeURIComponent(
      atob(base64)
        .split('')
        .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
        .join('')
    )

    return JSON.parse(jsonPayload)
  } catch (error) {
    console.error('Error decoding token:', error)
    return null
  }
}

export function getCurrentUser() {
  const token = getSessionItem(TOKEN_KEY)
  if (!token) return null

  const decoded = decodeToken(token)
  if (!decoded) return null

  return {
    id: decoded.uid,
    email: decoded.email,
    name: decoded.name,
    is_admin: decoded.is_admin || false,
  }
}

// For what is kept per user, not per token: a refreshed token is still the same user's
export const getCurrentUserId = () => getCurrentUser()?.id ?? null

export function isAuthenticated() {
  const token = getSessionItem(TOKEN_KEY)
  if (!token) return false

  const decoded = decodeToken(token)
  if (!decoded) return false

  const currentTime = Math.floor(Date.now() / 1000)
  const bufferTime = 60

  return decoded.exp - bufferTime > currentTime
}

// The user whose login session the browser's refresh cookie holds, as a string
export function getSessionUser() {
  return getLocalItem(STORAGE_KEYS.local.SESSION_USER)
}

// Every login and refresh sets the cookie along with the token
export function setToken(token) {
  setSessionItem(TOKEN_KEY, token)
  const userId = decodeToken(token)?.uid
  if (userId) setLocalItem(STORAGE_KEYS.local.SESSION_USER, String(userId))
}

export function getToken() {
  return getSessionItem(TOKEN_KEY)
}

export function removeToken() {
  // Another tab may be logged in as someone else; that session goes on
  const user = getCurrentUser()
  if (!user || String(user.id) === getSessionUser()) {
    removeLocalItem(STORAGE_KEYS.local.SESSION_USER)
  }
  removeSessionItem(TOKEN_KEY)
  removeLocalItem(STORAGE_KEYS.local.LEGACY_AUTH_TOKEN)
}
