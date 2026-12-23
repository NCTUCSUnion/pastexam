import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const getMock = vi.hoisted(() => vi.fn())
const postMock = vi.hoisted(() => vi.fn())
const putMock = vi.hoisted(() => vi.fn())
const patchMock = vi.hoisted(() => vi.fn())
const deleteMock = vi.hoisted(() => vi.fn())
// The signed-in user; the token changes when it is refreshed, the user id does not
const userRef = vi.hoisted(() => ({ value: { id: 1 } }))

vi.mock('@/api/services/client', () => ({
  api: { get: getMock, post: postMock, put: putMock, patch: patchMock, delete: deleteMock },
}))

vi.mock('@/utils/auth', () => ({
  getCurrentUserId: () => userRef.value?.id ?? null,
}))

import { courseService, COURSES_MAX_AGE_MS, RECENT_ARCHIVES_MS } from '@/api/services/courses.js'
import { professorsOf } from '@/utils/professors'
import { archiveService } from '@/api/services/archives.js'
import * as adminService from '@/api/services/admin.js'

const archivesOf = (courseId) => [
  { id: courseId * 10 + 1, professor: 'Prof. Lin' },
  { id: courseId * 10 + 2, professor: 'Prof. Chen' },
  { id: courseId * 10 + 3, professor: 'Prof. Lin' },
]

describe('course and archive cache', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
    userRef.value = { id: 1 }
    courseService.clearCache()
    for (const mock of [getMock, postMock, putMock, patchMock, deleteMock]) mock.mockReset()
    getMock.mockImplementation(async (url) => {
      const match = url.match(/^\/courses\/(\d+)\/archives$/)
      if (match) return { data: archivesOf(Number(match[1])) }
      return { data: { freshman: [{ id: 1, name: 'Calculus' }] } }
    })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('keeps the course menu for the same user and never shows it to another', async () => {
    const first = await courseService.listCourses()
    // Same user after a token refresh
    userRef.value = { id: 1, name: 'refreshed token' }
    const second = await courseService.listCourses()
    expect(second).toBe(first)
    expect(getMock).toHaveBeenCalledTimes(1)

    userRef.value = { id: 2 }
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(2)

    userRef.value = null
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(3)
  })

  it('shows an old menu at once and refreshes it in the background', async () => {
    const first = await courseService.listCourses()

    vi.advanceTimersByTime(COURSES_MAX_AGE_MS)
    const onRefresh = vi.fn()
    expect(await courseService.listCourses({ onRefresh })).toBe(first)
    expect(getMock).toHaveBeenCalledTimes(1)

    vi.advanceTimersByTime(1)
    let resolve
    getMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const otherOnRefresh = vi.fn()
    // The old copy is shown while the newer one is on its way, for everyone who asks
    expect(await courseService.listCourses({ onRefresh })).toBe(first)
    expect(await courseService.listCourses({ onRefresh: otherOnRefresh })).toBe(first)
    expect(getMock).toHaveBeenCalledTimes(2)

    const newer = { data: { freshman: [{ id: 2, name: 'Linear Algebra' }] } }
    resolve(newer)
    await vi.waitFor(() => expect(onRefresh).toHaveBeenCalledWith(newer))
    expect(otherOnRefresh).toHaveBeenCalledWith(newer)
    expect(await courseService.listCourses()).toBe(newer)
    expect(getMock).toHaveBeenCalledTimes(2)
  })

  it('drops a background refresh that was sent before the menu changed', async () => {
    await courseService.listCourses()
    vi.advanceTimersByTime(COURSES_MAX_AGE_MS + 1)

    let resolve
    getMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const onRefresh = vi.fn()
    courseService.listCourses({ onRefresh })
    courseService.forgetCourses()
    resolve({ data: { stale: [] } })
    await Promise.resolve()
    await Promise.resolve()

    expect(onRefresh).not.toHaveBeenCalled()
    const fresh = await courseService.listCourses()
    expect(fresh.data).toEqual({ freshman: [{ id: 1, name: 'Calculus' }] })
  })

  it('asks again after a failed load and after the menu was forgotten', async () => {
    getMock.mockRejectedValueOnce(new Error('offline'))
    await expect(courseService.listCourses()).rejects.toThrow('offline')
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(2)

    courseService.forgetCourses()
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(3)
  })

  it('keeps the last archive list with the time the server answered', async () => {
    expect(courseService.peekCourseArchives(1)).toBeNull()

    let resolve
    getMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const request = courseService.getCourseArchives(1)
    vi.advanceTimersByTime(5000)
    resolve({ data: archivesOf(1) })
    const response = await request

    const answeredAt = Date.now()
    expect(response.receivedAt).toBe(answeredAt)
    vi.advanceTimersByTime(60_000)
    expect(courseService.peekCourseArchives(1)).toEqual({
      data: archivesOf(1),
      receivedAt: answeredAt,
    })
  })

  it('keeps archive lists for the same user only', async () => {
    await courseService.getCourseArchives(1)
    userRef.value = { id: 1, name: 'refreshed token' }
    expect(courseService.peekCourseArchives(1)).not.toBeNull()

    userRef.value = { id: 2 }
    expect(courseService.peekCourseArchives(1)).toBeNull()

    userRef.value = { id: 1 }
    courseService.clearCache()
    expect(courseService.peekCourseArchives(1)).toBeNull()
  })

  it('keeps the ten courses opened last', async () => {
    for (let courseId = 1; courseId <= 11; courseId += 1) {
      await courseService.getCourseArchives(courseId)
    }
    expect(courseService.peekCourseArchives(1)).toBeNull()
    expect(courseService.peekCourseArchives(2)).not.toBeNull()

    // Opening course 2 again makes it the newest
    await courseService.getCourseArchives(2)
    await courseService.getCourseArchives(12)
    expect(courseService.peekCourseArchives(2)).not.toBeNull()
    expect(courseService.peekCourseArchives(3)).toBeNull()
  })

  it('does not keep an answer to a request sent before a change', async () => {
    let resolve
    getMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const request = courseService.getCourseArchives(1)

    deleteMock.mockResolvedValueOnce({ data: {} })
    await archiveService.deleteArchive(1, 11)
    resolve({ data: archivesOf(1) })
    await request

    expect(courseService.peekCourseArchives(1)).toBeNull()
  })

  it('forgets the courses an upload, edit or delete changed', async () => {
    await courseService.getCourseArchives(1)
    await courseService.getCourseArchives(2)
    await courseService.getCourseArchives(3)
    await courseService.listCourses()

    postMock.mockResolvedValueOnce({ data: { course: { id: 1 }, course_created: false } })
    await archiveService.uploadArchive(new FormData())
    expect(courseService.peekCourseArchives(1)).toBeNull()
    expect(courseService.peekCourseArchives(2)).not.toBeNull()

    // Moved from course 2 into a new course
    patchMock.mockResolvedValueOnce({ data: { id: 21, course: { id: 9 }, course_created: true } })
    await archiveService.updateArchive(2, 21, { target_course_name: 'New' })
    expect(courseService.peekCourseArchives(2)).toBeNull()
    expect(getMock).toHaveBeenCalledTimes(4)
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(5)

    deleteMock.mockResolvedValueOnce({ data: {} })
    await archiveService.deleteArchive(3, 31)
    expect(courseService.peekCourseArchives(3)).toBeNull()
  })

  it('forgets the course menu after admin course changes', async () => {
    await courseService.listCourses()
    await courseService.getCourseArchives(4)

    postMock.mockResolvedValueOnce({ data: { id: 5 } })
    await adminService.createCourse({ name: 'New', category: 'freshman' })
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(3)

    putMock.mockResolvedValueOnce({ data: { id: 5 } })
    await adminService.updateCourse(5, { name: 'Renamed', category: 'freshman' })
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(4)

    deleteMock.mockResolvedValueOnce({ data: { deleted_archives: 3 } })
    await adminService.deleteCourse(4)
    expect(courseService.peekCourseArchives(4)).toBeNull()
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(5)
  })

  it('derives professors from a list received in the last five minutes', async () => {
    expect(await courseService.getCourseProfessors(1)).toEqual(['Prof. Chen', 'Prof. Lin'])
    vi.advanceTimersByTime(RECENT_ARCHIVES_MS)
    expect(await courseService.getCourseProfessors(1)).toEqual(['Prof. Chen', 'Prof. Lin'])
    expect(getMock).toHaveBeenCalledTimes(1)

    vi.advanceTimersByTime(1)
    expect(await courseService.getRecentCourseArchives(1)).toEqual(archivesOf(1))
    expect(getMock).toHaveBeenCalledTimes(2)
    expect(professorsOf([{ professor: '' }, { professor: 'B' }, { professor: 'A' }])).toEqual([
      'A',
      'B',
    ])
  })
})
