import axios from 'axios'
import { decodeToken, getCurrentUser, getSessionUser, getToken, setToken } from './auth'
import { STORAGE_KEYS, removeLocalItem } from './storage'

// The access token in sessionStorage is short-lived. A refresh token in an HttpOnly
// cookie, which scripts cannot see, renews it for as long as the login session lasts.
// All tabs share that cookie but each keeps its own access token.

const REFRESH_TIMEOUT_MS = 10_000
const CHECK_INTERVAL_MS = 30_000
// Longer than the buffer of isAuthenticated(), so the page never sees it run out
const RENEW_BEFORE_EXPIRY_SECONDS = 120

let refreshing = null

async function requestRefresh({ retry = true } = {}) {
  const user = getSessionUser()
  const current = getCurrentUser()
  // No session to renew, or another tab logged in as someone else and the cookie is theirs
  if (!user || (current && String(current.id) !== user)) return false

  try {
    const { data } = await axios.post(`${import.meta.env.VITE_API_BASE_URL}/auth/refresh`, null, {
      withCredentials: true,
      timeout: REFRESH_TIMEOUT_MS,
    })
    // Logged out, here or in another tab, while waiting for the answer
    if (getSessionUser() !== user) return false
    if (String(decodeToken(data.access_token)?.uid) !== user) return false
    setToken(data.access_token)
    return true
  } catch (error) {
    const status = error.response?.status
    if (status === 409 && retry) {
      // Another tab was faster; the browser has a newer cookie by now
      await new Promise((resolve) => setTimeout(resolve, 300))
      return requestRefresh({ retry: false })
    }
    if (status === 401 || status === 403) {
      removeLocalItem(STORAGE_KEYS.local.SESSION_USER)
      return false
    }
    throw error
  }
}

// Gets a new access token. Resolves to false when the user has to log in again and
// rejects when the server could not be asked, which says nothing about the session.
export function refreshSession() {
  if (!refreshing) {
    // Tabs take turns, so each sends the cookie the previous one received. Without
    // Web Locks the server's grace period covers two tabs refreshing at once.
    const request = navigator.locks
      ? navigator.locks.request('pastexam-refresh', () => requestRefresh())
      : requestRefresh()
    refreshing = request.finally(() => {
      refreshing = null
    })
  }
  return refreshing
}

// For a page that opens without a usable access token: a new tab, or one that slept
export async function restoreSession() {
  if (!getSessionUser()) return
  try {
    await refreshSession()
  } catch {
    // Treated as logged out; the next navigation tries again
  }
}

// Renews the access token shortly before it expires while the page is visible
export function keepSessionAlive() {
  const check = () => {
    if (document.visibilityState !== 'visible') return
    const expiry = decodeToken(getToken())?.exp
    if (!expiry || expiry - Date.now() / 1000 > RENEW_BEFORE_EXPIRY_SECONDS) return
    // On failure the next check, or the next request's 401, tries again
    refreshSession().catch(() => {})
  }
  setInterval(check, CHECK_INTERVAL_MS)
  document.addEventListener('visibilitychange', check)
}
