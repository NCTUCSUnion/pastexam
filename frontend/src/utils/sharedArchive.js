import { ref } from 'vue'
import { STORAGE_KEYS, getSessionJson, removeSessionItem, setSessionJson } from './storage'

// Counts the links kept, so an archive page that is already open notices a new one
export const keptSharedArchives = ref(0)

export function sharedArchiveLink(courseId, archiveId) {
  const query = new URLSearchParams({ course: courseId, archive: archiveId })
  return `${window.location.origin}/archive?${query}`
}

const toId = (value) => (/^\d+$/.test(value ?? '') ? Number(value) : null)

// Keeps the exam a shared link points to for this tab, also while the user logs in.
// Returns whether the query was such a link.
export function keepSharedArchive(query) {
  const courseId = toId(query.course)
  const archiveId = toId(query.archive)
  if (!courseId || !archiveId) return false
  setSessionJson(STORAGE_KEYS.session.SHARED_ARCHIVE, { courseId, archiveId })
  keptSharedArchives.value += 1
  return true
}

// The exam to open now, once: { courseId, archiveId } or null
export function takeSharedArchive() {
  const shared = getSessionJson(STORAGE_KEYS.session.SHARED_ARCHIVE)
  removeSessionItem(STORAGE_KEYS.session.SHARED_ARCHIVE)
  return shared
}
