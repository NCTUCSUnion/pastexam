import axios from 'axios'
import router from '../../router'
import { getGlobalToast } from '../../utils/toast'
import { getToken, removeToken } from '../../utils/auth'
import { refreshSession } from '../../utils/session'

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL
let unauthorizedToastActive = false
let unauthorizedToastTimer = null

export const handleUnauthorized = () => {
  try {
    removeToken()
  } catch {
    // ignore
  }

  const toast = getGlobalToast()
  if (toast) {
    if (!unauthorizedToastActive) {
      unauthorizedToastActive = true
      toast.add({
        severity: 'warn',
        summary: '登入階段已過期',
        detail: '請重新登入。',
        life: 3000,
      })
    }

    clearTimeout(unauthorizedToastTimer)
    unauthorizedToastTimer = setTimeout(() => {
      unauthorizedToastActive = false
    }, 1000)
  }

  try {
    window.dispatchEvent(new CustomEvent('app:unauthorized'))
  } catch {
    // ignore
  }

  try {
    if (router.currentRoute.value.path !== '/') {
      router.replace('/').catch(() => {
        window.location.href = '/'
      })
    }
  } catch {
    // ignore
  }
}

export const api = axios.create({
  baseURL: apiBaseUrl,
  withCredentials: true,
})

export const buildWebSocketUrl = (path, { queryParams = {} } = {}) => {
  const resolvedBase = new URL(apiBaseUrl || '/api', window.location.origin)

  if (resolvedBase.pathname === '/') {
    resolvedBase.pathname = '/api/'
  }

  if (!resolvedBase.pathname.endsWith('/')) {
    resolvedBase.pathname = `${resolvedBase.pathname}/`
  }

  resolvedBase.protocol = resolvedBase.protocol === 'https:' ? 'wss:' : 'ws:'

  const normalizedPath = String(path || '').replace(/^\//, '')
  const wsUrl = new URL(normalizedPath, resolvedBase)

  Object.entries(queryParams).forEach(([key, value]) => {
    if (value === undefined || value === null) return
    const str = String(value)
    if (!str) return
    wsUrl.searchParams.set(key, str)
  })

  return wsUrl.toString()
}

api.interceptors.request.use(
  (config) => {
    const token = getToken()
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const status = error.response?.status
    const requestUrl = error.config?.url || ''
    const method = (error.config?.method || '').toLowerCase()
    const isLoginRequest = status === 401 && method === 'post' && requestUrl.includes('/auth/login')

    if (isLoginRequest) {
      error.isInvalidCredentials = true
      return Promise.reject(error)
    }

    if (status === 401) {
      // The access token ran out: get a new one and send the request again, once
      if (!error.config?.retriedAfterRefresh) {
        const token = getToken()
        const sent = error.config?.headers?.Authorization
        const renewedMeanwhile = token && sent && sent !== `Bearer ${token}`
        // Rejects with its own error if the server could not be asked; the user
        // stays logged in then
        if (renewedMeanwhile || (await refreshSession())) {
          return api({ ...error.config, retriedAfterRefresh: true })
        }
      }
      error.isUnauthorized = true
      handleUnauthorized()
    }
    return Promise.reject(error)
  }
)
