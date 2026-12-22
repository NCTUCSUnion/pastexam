import { api } from './client'
import { getToken } from '../../utils/auth'

// Answers are kept per login: an entry made with another token (another login, or after
// logout) is never used.

// The course menu changes rarely; one answer per login serves the archive page, the
// upload dialog and the AI exam dialog
let cachedCourses = null

// Archive lists of the courses opened most recently, oldest first. Each keeps the time
// the server answered, since links signed in the list expire counting from then.
const ARCHIVE_CACHE_SIZE = 10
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

// Unique professor names in a course's archives, sorted
export function professorsOf(archives) {
  return Array.from(new Set(archives.map((archive) => archive.professor).filter(Boolean))).sort()
}

export const courseService = {
  listCourses() {
    const token = getToken()
    if (!cachedCourses || cachedCourses.token !== token) {
      const request = api.get('/courses')
      cachedCourses = { token, request }
      request.catch(() => {
        if (cachedCourses?.request === request) cachedCourses = null
      })
    }
    return cachedCourses.request
  },

  // After a course was added, renamed or removed
  forgetCourses() {
    cachedCourses = null
  },

  // Always asks the server, and keeps the answer for peekCourseArchives
  async getCourseArchives(courseId) {
    const token = getToken()
    const generation = archivesGeneration
    const response = await api.get(`/courses/${courseId}/archives`)
    if (generation === archivesGeneration && token === getToken()) {
      rememberArchives(courseId, { token, data: response.data, receivedAt: Date.now() })
    }
    return response
  },

  // The last list received for this course in this login: { data, receivedAt } or null
  peekCourseArchives(courseId) {
    const entry = cachedArchives.get(courseId)
    if (!entry || entry.token !== getToken()) return null
    return { data: entry.data, receivedAt: entry.receivedAt }
  },

  // After an upload, edit or delete in these courses
  forgetCourseArchives(...courseIds) {
    archivesGeneration += 1
    courseIds.forEach((courseId) => cachedArchives.delete(courseId))
  },

  // Professors who have archives in the course; the last list received is good enough
  // for suggestions
  async getCourseProfessors(courseId) {
    const cached = this.peekCourseArchives(courseId)
    const archives = cached ? cached.data : (await this.getCourseArchives(courseId)).data
    return professorsOf(archives)
  },

  clearCache() {
    cachedCourses = null
    archivesGeneration += 1
    cachedArchives.clear()
  },
}
