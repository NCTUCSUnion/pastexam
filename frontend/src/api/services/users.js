import { api } from './client'
import { getCurrentUser } from '../../utils/auth'

// Kept per user, not per token: a refreshed token still belongs to the same user
const getCurrentUserId = () => getCurrentUser()?.id ?? null

// The discussion panel asks for the profile every time it opens. It only changes through
// updateMyNickname, so keep one answer per user.
let cachedMe = null

export const userService = {
  getMe() {
    const userId = getCurrentUserId()
    if (!cachedMe || cachedMe.userId !== userId) {
      const request = api.get('/users/me')
      cachedMe = { userId, request }
      request.catch(() => {
        if (cachedMe?.request === request) cachedMe = null
      })
    }
    return cachedMe.request
  },

  async updateMyNickname(nickname) {
    const response = await api.patch('/users/me/nickname', { nickname })
    cachedMe = null
    return response
  },

  // On login and logout
  forgetMe() {
    cachedMe = null
  },
}
