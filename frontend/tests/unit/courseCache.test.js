import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const getMock = vi.hoisted(() => vi.fn())
const postMock = vi.hoisted(() => vi.fn())
const putMock = vi.hoisted(() => vi.fn())
const patchMock = vi.hoisted(() => vi.fn())
const deleteMock = vi.hoisted(() => vi.fn())
const tokenRef = vi.hoisted(() => ({ value: 'token-a' }))

vi.mock('@/api/services/client', () => ({
  api: { get: getMock, post: postMock, put: putMock, patch: patchMock, delete: deleteMock },
}))

vi.mock('@/utils/auth', () => ({
  getToken: () => tokenRef.value,
}))

import { courseService, professorsOf } from '@/api/services/courses.js'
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
    tokenRef.value = 'token-a'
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

  it('loads the course menu once per login', async () => {
    const first = await courseService.listCourses()
    const second = await courseService.listCourses()
    expect(second).toBe(first)
    expect(getMock).toHaveBeenCalledTimes(1)

    tokenRef.value = 'token-b'
    await courseService.listCourses()
    expect(getMock).toHaveBeenCalledTimes(2)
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
    await request

    const answeredAt = Date.now()
    vi.advanceTimersByTime(60_000)
    expect(courseService.peekCourseArchives(1)).toEqual({
      data: archivesOf(1),
      receivedAt: answeredAt,
    })
  })

  it('never shows a list kept for another login', async () => {
    await courseService.getCourseArchives(1)
    tokenRef.value = 'token-b'
    expect(courseService.peekCourseArchives(1)).toBeNull()

    tokenRef.value = 'token-a'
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

  it('derives professors from the last list received', async () => {
    expect(await courseService.getCourseProfessors(1)).toEqual(['Prof. Chen', 'Prof. Lin'])
    expect(await courseService.getCourseProfessors(1)).toEqual(['Prof. Chen', 'Prof. Lin'])
    expect(getMock).toHaveBeenCalledTimes(1)
    expect(professorsOf([{ professor: '' }, { professor: 'B' }, { professor: 'A' }])).toEqual([
      'A',
      'B',
    ])
  })
})
