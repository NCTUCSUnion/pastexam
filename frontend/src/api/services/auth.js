import { api } from './client'

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL
const LOGOUT_TIMEOUT_MS = 5_000

export const authService = {
  login() {
    window.location.href = `${apiBaseUrl}/auth/oauth/login`
  },

  loginWithGoogle() {
    window.location.href = `${apiBaseUrl}/auth/google/login`
  },

  async getLoginProviders() {
    const response = await api.get('/auth/providers')
    return response.data
  },

  async localLogin(username, password) {
    const formData = new FormData()
    formData.append('username', username)
    formData.append('password', password)

    const response = await api.post('/auth/login', formData)
    return response.data
  },

  async exchangeOAuthCode(code) {
    // The session cookie set during the OAuth login proves this browser started it
    const response = await api.post('/auth/oauth/exchange', { code }, { withCredentials: true })
    return response.data
  },

  // Rejects when the server could not be told after two attempts: the login session,
  // and the cookie that scripts cannot remove, then go on.
  // `pushEndpoint`: of this browser, which then gets no more notifications for the user
  async logout(pushEndpoint) {
    const body = pushEndpoint ? { push_endpoint: pushEndpoint } : null
    const attempt = async () => {
      try {
        await api.post('/auth/logout', body, { timeout: LOGOUT_TIMEOUT_MS })
      } catch (error) {
        // Refused: the session was already over
        if (!(error.response?.status < 500)) throw error
      }
    }
    try {
      await attempt()
    } catch {
      await attempt()
    }
  },
}
