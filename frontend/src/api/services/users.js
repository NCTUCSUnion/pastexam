import { api } from './client'

export const userService = {
  updateMyNickname(nickname) {
    return api.patch('/users/me/nickname', { nickname })
  },
}
