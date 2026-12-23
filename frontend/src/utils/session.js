import axios from 'axios'
import { decodeToken, getCurrentUser, getSessionUser, getToken, setToken } from './auth'
import { STORAGE_KEYS, removeLocalItem } from './storage'

// The access token in sessionStorage is short-lived. A refresh token in an HttpOnly
// cookie, which scripts cannot see, renews it for as long as the login session lasts.
// All tabs share that cookie but each keeps its own access token.

// The first attempt gives up early enough for the second to reach the server within
// REFRESH_TOKEN_GRACE_SECONDS (5 s) of it; a slow connection then gets more time
const FIRST_TIMEOUT_MS = 3_000
const SECOND_TIMEOUT_MS = 10_000
const RETRY_DELAY_MS = 300
const CHECK_INTERVAL_MS = 30_000
// Longer than one refresh with its retry can take
const LOCK_TIMEOUT_MS = 15_000
// Longer than the buffer of isAuthenticated(), so the page never sees it run out
const RENEW_BEFORE_EXPIRY_SECONDS = 120

let refreshing = null

function postRefresh(timeout) {
  return axios.post(`${import.meta.env.VITE_API_BASE_URL}/auth/refresh`, null, {
    withCredentials: true,
    timeout,
    // Lets the browser store the new cookie even if the page is closed meanwhile
    adapter: 'fetch',
    fetchOptions: { keepalive: true },
  })
}

async function postRefreshWithRetry() {
  try {
    return await postRefresh(FIRST_TIMEOUT_MS)
  } catch (error) {
    const status = error.response?.status
    // Without an answer the server may still have replaced the cookie, and repeating
    // the request right away gets the same new one. 409: another tab was faster and
    // the browser has a newer cookie by now.
    if (status && status < 500 && status !== 409) throw error
    await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY_MS))
    return postRefresh(SECOND_TIMEOUT_MS)
  }
}

async function requestRefresh() {
  const user = getSessionUser()
  const current = getCurrentUser()
  // No session to renew, or another tab logged in as someone else and the cookie is theirs
  if (!user || (current && String(current.id) !== user)) return false

  try {
    const { data } = await postRefreshWithRetry()
    // Logged out, here or in another tab, while waiting for the answer
    if (getSessionUser() !== user) return false
    if (String(decodeToken(data.access_token)?.uid) !== user) return false
    setToken(data.access_token)
    return true
  } catch (error) {
    const status = error.response?.status
    if (status === 401 || status === 403) {
      removeLocalItem(STORAGE_KEYS.local.SESSION_USER)
      return false
    }
    throw error
  }
}

// Tabs take turns, so each sends the cookie the previous one received. Without Web Locks
// the server's grace period covers two tabs refreshing at once. The same goes for a tab
// the phone suspended while it held the lock: it is not waited for any longer.
async function takeTurn(callback) {
  if (!navigator.locks) return callback()
  const waiting = new AbortController()
  const timer = setTimeout(() => waiting.abort(), LOCK_TIMEOUT_MS)
  let started = false
  try {
    return await navigator.locks.request('pastexam-refresh', { signal: waiting.signal }, () => {
      started = true
      clearTimeout(timer)
      return callback()
    })
  } catch (error) {
    if (started) throw error
    return callback()
  } finally {
    clearTimeout(timer)
  }
}

// Gets a new access token. Resolves to false when the user has to log in again and
// rejects when the server could not be asked, which says nothing about the session.
export function refreshSession() {
  if (!refreshing) {
    refreshing = takeTurn(requestRefresh).finally(() => {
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
  check()
  setInterval(check, CHECK_INTERVAL_MS)
  document.addEventListener('visibilitychange', check)
}
