import { api } from './client'

// The signed-in user's favorites and the archives they previewed last. Changes answer with
// the same as getMyArchives has in `favorites` or `recent`.
export const myArchiveService = {
  // { favorites: { items (the newest few), ids (all) }, recent }
  getMyArchives() {
    return api.get('/users/me/archives')
  },

  // All of them, newest first
  getFavorites() {
    return api.get('/users/me/favorites')
  },

  addFavorite(archiveId) {
    return api.put(`/users/me/favorites/${archiveId}`)
  },

  removeFavorite(archiveId) {
    return api.delete(`/users/me/favorites/${archiveId}`)
  },

  recordView(archiveId) {
    return api.put(`/users/me/recent/${archiveId}`)
  },
}
