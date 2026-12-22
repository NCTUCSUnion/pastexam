import { api } from './client'
import { STORAGE_KEYS, getSessionItem } from '../../utils/storage'

// The discussion panel asks for the profile every time it opens. It only changes through
// updateMyNickname, so keep one answer per login (a new token means another login).
let cachedMe = null

export const userService = {
  getMe() {
    const token = getSessionItem(STORAGE_KEYS.session.AUTH_TOKEN)
    if (!cachedMe || cachedMe.token !== token) {
      const request = api.get('/users/me')
      cachedMe = { token, request }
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
}
