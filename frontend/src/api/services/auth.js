import { api } from './client'

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL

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

  logout() {
    return api.post('/auth/logout')
  },
}
