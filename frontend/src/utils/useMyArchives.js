import { computed, reactive } from 'vue'
import { myArchiveService } from '../api'
import { getCurrentUser } from './auth'
import { isUnauthorizedError } from './http'

// How many the course menu shows of each list
export const MENU_SIZE = 5

const emptyLists = () => ({ favorites: { items: [], ids: [] }, recent: [] })

// Kept while the site is open, so returning to the archive page shows them at once.
// Never shown to another user: the navbar drops them on logout, and loading checks whose
// they are.
const state = reactive(emptyLists())
let ownerId = null

// Per list: `version` counts the changes made here, `pending` those not answered yet, and
// `queue` sends them one after another so the server ends up with the last one.
const newSync = () => ({ version: 0, pending: 0, queue: Promise.resolve() })
let syncs
let loads = 0

function resetMyArchives() {
  Object.assign(state, emptyLists())
  ownerId = null
  // Answers that are still on their way belong to the old ones and are ignored
  syncs = { favorites: newSync(), recent: newSync() }
}
resetMyArchives()

async function loadMyArchives() {
  const userId = getCurrentUser()?.id ?? null
  if (ownerId !== userId) {
    resetMyArchives()
    ownerId = userId
  }
  const current = syncs
  const load = ++loads
  const versions = Object.entries(current)
    .filter(([, sync]) => !sync.pending)
    .map(([name, { version }]) => [name, version])
  try {
    const { data } = await myArchiveService.getMyArchives()
    if (current !== syncs || load !== loads) return
    // A list changed meanwhile gets the answer to that change instead
    versions.forEach(([name, version]) => {
      if (current[name].version === version) state[name] = data[name]
    })
  } catch (error) {
    if (!isUnauthorizedError(error)) console.error('Error loading favorites:', error)
  }
}

// Shows `next` at once and goes back when the request fails. The answer holds the list as
// the server has it, e.g. with the favorite that moves up into the menu.
async function changeList(name, next, send) {
  const sync = syncs[name]
  const version = ++sync.version
  const isNewest = () => sync === syncs[name] && version === sync.version
  const previous = state[name]
  state[name] = next
  sync.pending += 1
  const request = sync.queue.then(send)
  sync.queue = request.catch(() => {})
  try {
    const { data } = await request
    sync.pending -= 1
    if (isNewest()) state[name] = data
  } catch (error) {
    sync.pending -= 1
    if (isNewest()) {
      state[name] = previous
      if (!isUnauthorizedError(error)) loadMyArchives()
    }
    throw error
  }
}

const favoriteIds = computed(() => new Set(state.favorites.ids))
const isFavorite = (archiveId) => favoriteIds.value.has(archiveId)

const without = (archives, id) => archives.filter((archive) => archive.id !== id)

// `archive` as the archive search returns it. Rejects when it could not be saved.
function setFavorite(archive, favorite) {
  const items = without(state.favorites.items, archive.id)
  const ids = state.favorites.ids.filter((id) => id !== archive.id)
  return favorite
    ? changeList(
        'favorites',
        { items: [archive, ...items].slice(0, MENU_SIZE), ids: [archive.id, ...ids] },
        () => myArchiveService.addFavorite(archive.id)
      )
    : changeList('favorites', { items, ids }, () => myArchiveService.removeFavorite(archive.id))
}

// Nothing waits for this, and a preview works just as well when it fails
function recordView(archive) {
  const recent = [archive, ...without(state.recent, archive.id)].slice(0, MENU_SIZE)
  changeList('recent', recent, () => myArchiveService.recordView(archive.id)).catch((error) =>
    console.error('Failed to record the preview:', error)
  )
}

export function useMyArchives() {
  return { state, isFavorite, loadMyArchives, resetMyArchives, setFavorite, recordView }
}
