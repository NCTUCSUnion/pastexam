import { api } from './client'
import { getCurrentUser } from '../../utils/auth'
import { professorsOf } from '../../utils/professors'

// Kept per user, not per token: a refreshed token still belongs to the same user
const getCurrentUserId = () => getCurrentUser()?.id ?? null

// Answers are kept per user and never shown to another user.
// clearCache() also drops them on login and logout.

// The course menu changes rarely. It is shown from memory at once, and asked for again
// in the background once the copy is older than this.
export const COURSES_MAX_AGE_MS = 5 * 60 * 1000
// { userId, request, receivedAt, refresh }: receivedAt is set once the answer arrived,
// refresh is the background request in flight, shared by everyone who asks meanwhile
let cachedCourses = null
// Bumped when the menu is dropped, so an answer to an older request is not kept
let coursesGeneration = 0

// Archive lists of the courses opened most recently, oldest first. Each keeps the time
// the server answered, since links signed in the list expire counting from then.
const ARCHIVE_CACHE_SIZE = 10
// Dialogs that only need a course's professors or archive names reuse a list this recent
export const RECENT_ARCHIVES_MS = 5 * 60 * 1000
const cachedArchives = new Map()
// Bumped whenever cached lists are dropped, so an answer to a request sent before then
// (which may predate an upload, edit or delete) is not stored
let archivesGeneration = 0

function rememberArchives(courseId, entry) {
  cachedArchives.delete(courseId)
  cachedArchives.set(courseId, entry)
  if (cachedArchives.size > ARCHIVE_CACHE_SIZE) {
    cachedArchives.delete(cachedArchives.keys().next().value)
  }
}

function requestCourses(userId) {
  const request = api.get('/courses')
  const entry = { userId, request, receivedAt: null, refresh: null }
  request.then(
    () => {
      if (cachedCourses === entry) entry.receivedAt = Date.now()
    },
    () => {
      if (cachedCourses === entry) cachedCourses = null
    }
  )
  cachedCourses = entry
  return entry
}

function refreshCourses(entry) {
  if (!entry.refresh) {
    const generation = coursesGeneration
    entry.refresh = api
      .get('/courses')
      .then((response) => {
        // Dropped or replaced meanwhile (a change, another user): the answer may be stale
        if (cachedCourses !== entry || generation !== coursesGeneration) return null
        cachedCourses = {
          userId: entry.userId,
          request: Promise.resolve(response),
          receivedAt: Date.now(),
          refresh: null,
        }
        return response
      })
      .catch(() => {
        entry.refresh = null
        return null
      })
  }
  return entry.refresh
}

export const courseService = {
  // Resolves with the menu at once when it is in memory. If that copy is old, a newer
  // one is asked for in the background and passed to `onRefresh` when it arrives.
  listCourses({ onRefresh } = {}) {
    const userId = getCurrentUserId()
    if (!cachedCourses || cachedCourses.userId !== userId) {
      return requestCourses(userId).request
    }
    const entry = cachedCourses
    if (entry.receivedAt !== null && Date.now() - entry.receivedAt > COURSES_MAX_AGE_MS) {
      refreshCourses(entry).then((response) => {
        if (response) onRefresh?.(response)
      })
    }
    return entry.request
  },

  // After a course was added, renamed or removed
  forgetCourses() {
    coursesGeneration += 1
    cachedCourses = null
  },

  // Always asks the server, and keeps the answer for peekCourseArchives. The response's
  // `receivedAt` is when it arrived, which is when its signed links start to age.
  async getCourseArchives(courseId) {
    const userId = getCurrentUserId()
    const generation = archivesGeneration
    const response = await api.get(`/courses/${courseId}/archives`)
    const receivedAt = Date.now()
    if (generation === archivesGeneration && userId === getCurrentUserId()) {
      rememberArchives(courseId, { userId, data: response.data, receivedAt })
    }
    return { ...response, receivedAt }
  },

  // The last list received for this course by this user: { data, receivedAt } or null
  peekCourseArchives(courseId) {
    const entry = cachedArchives.get(courseId)
    if (!entry || entry.userId !== getCurrentUserId()) return null
    return { data: entry.data, receivedAt: entry.receivedAt }
  },

  // Archives of any course matching every word: { items, has_more }
  searchArchives(query, { signal } = {}) {
    return api.get('/courses/archives/search', { params: { q: query }, signal })
  },

  // After an upload, edit or delete in these courses
  forgetCourseArchives(...courseIds) {
    archivesGeneration += 1
    courseIds.forEach((courseId) => cachedArchives.delete(courseId))
  },

  // The course's archives, from memory when received in the last five minutes
  async getRecentCourseArchives(courseId) {
    const cached = this.peekCourseArchives(courseId)
    if (cached && Date.now() - cached.receivedAt <= RECENT_ARCHIVES_MS) return cached.data
    return (await this.getCourseArchives(courseId)).data
  },

  // Professors who have archives in the course
  async getCourseProfessors(courseId) {
    return professorsOf(await this.getRecentCourseArchives(courseId))
  },

  // On login and logout
  clearCache() {
    this.forgetCourses()
    archivesGeneration += 1
    cachedArchives.clear()
  },
}
