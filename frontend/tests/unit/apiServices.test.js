import { describe, it, expect, vi, beforeEach } from 'vitest'
import { courseService } from '@/api/services/courses.js'
import { archiveService } from '@/api/services/archives.js'
import { notificationService } from '@/api/services/notifications.js'
import { authService } from '@/api/services/auth.js'
import { memeService } from '@/api/services/meme.js'
import { statisticsService } from '@/api/services/statistics.js'
import { discussionService } from '@/api/services/discussion.js'
import { userService } from '@/api/services/users.js'
import { pushService } from '@/api/services/push.js'
import { myArchiveService } from '@/api/services/myArchives.js'
import * as adminService from '@/api/services/admin.js'

const getMock = vi.hoisted(() => vi.fn())
const postMock = vi.hoisted(() => vi.fn())
const deleteMock = vi.hoisted(() => vi.fn())
const patchMock = vi.hoisted(() => vi.fn())
const putMock = vi.hoisted(() => vi.fn())
const interceptors = vi.hoisted(() => ({
  request: { use: vi.fn() },
  response: { use: vi.fn() },
}))

vi.mock('@/api/services/client', () => ({
  api: {
    get: getMock,
    post: postMock,
    delete: deleteMock,
    patch: patchMock,
    put: putMock,
    interceptors,
  },
  buildWebSocketUrl: (path, { queryParams } = {}) =>
    `ws://localhost${path}${queryParams?.ticket ? `?ticket=${queryParams.ticket}` : ''}`,
}))

describe('API service wrappers', () => {
  beforeEach(() => {
    getMock.mockReset()
    postMock.mockReset()
    deleteMock.mockReset()
    patchMock.mockReset()
    putMock.mockReset()
  })

  it('courseService proxies to API client', () => {
    courseService.clearCache()
    getMock.mockResolvedValue({ data: {} })
    courseService.listCourses()
    expect(getMock).toHaveBeenCalledWith('/courses')

    courseService.getCourseArchives('course-1')
    expect(getMock).toHaveBeenCalledWith('/courses/course-1/archives')
  })

  it('archiveService proxies to API client', () => {
    const formData = new FormData()
    archiveService.uploadArchive(formData)
    expect(postMock).toHaveBeenCalledWith(
      '/archives/upload',
      formData,
      expect.objectContaining({
        headers: { 'Content-Type': 'multipart/form-data' },
      })
    )

    getMock.mockResolvedValueOnce({ data: { url: 'https://files/a.pdf' } })
    archiveService.getArchivePreviewUrl('course-1', 'arch-1')
    expect(getMock).toHaveBeenCalledWith('/courses/course-1/archives/arch-1/preview')

    archiveService.getArchiveDownloadUrl('course-1', 'arch-1')
    expect(getMock).toHaveBeenCalledWith('/courses/course-1/archives/arch-1/download')

    archiveService.deleteArchive('course-1', 'arch-1')
    expect(deleteMock).toHaveBeenCalledWith('/courses/course-1/archives/arch-1')

    archiveService.updateArchive('course-1', 'arch-1', {
      name: 'Exam',
      academic_year: null,
      target_course_id: 'course-2',
    })
    const [url, body] = patchMock.mock.calls.at(-1)
    expect(url).toBe('/courses/course-1/archives/arch-1')
    // Details and the move go together; missing values are left out, not sent as "null"
    expect(Object.fromEntries(body.entries())).toEqual({
      name: 'Exam',
      target_course_id: 'course-2',
    })
  })

  it('notification service proxies', () => {
    notificationService.getActive()
    expect(getMock).toHaveBeenCalledWith('/notifications/active')

    notificationService.getAllAdmin()
    expect(getMock).toHaveBeenCalledWith('/notifications/admin/notifications')

    notificationService.create({ title: 'New' })
    expect(postMock).toHaveBeenCalledWith('/notifications/admin/notifications', { title: 'New' })

    notificationService.update(1, { title: 'Updated' })
    expect(putMock).toHaveBeenCalledWith('/notifications/admin/notifications/1', {
      title: 'Updated',
    })

    notificationService.remove(1)
    expect(deleteMock).toHaveBeenCalledWith('/notifications/admin/notifications/1')
  })

  it('push service keeps the endpoint out of URLs', () => {
    const endpoint = 'https://fcm.googleapis.com/abc'
    pushService.getState(endpoint)
    expect(postMock).toHaveBeenCalledWith('/push/state', { endpoint })

    pushService.saveDevice({ endpoint, keys: { auth: 'a' }, expirationTime: null }, { x: true })
    expect(putMock).toHaveBeenCalledWith('/push/device', {
      endpoint,
      keys: { auth: 'a' },
      preferences: { x: true },
    })

    pushService.removeDevice(endpoint)
    expect(postMock).toHaveBeenCalledWith('/push/device/remove', { endpoint })

    pushService.subscribeCourse(3)
    expect(putMock).toHaveBeenCalledWith('/push/courses/3')
    pushService.unsubscribeCourse(3)
    expect(deleteMock).toHaveBeenCalledWith('/push/courses/3')
  })

  it('auth service proxies', async () => {
    postMock.mockResolvedValueOnce({ data: { token: 'abc' } })
    const data = await authService.localLogin('user', 'pass')
    expect(postMock).toHaveBeenCalledWith('/auth/login', expect.any(FormData))
    expect(data).toEqual({ token: 'abc' })

    postMock.mockClear()
    postMock.mockResolvedValueOnce({})
    await authService.logout()
    expect(postMock).toHaveBeenCalledTimes(1)
    expect(postMock.mock.calls[0].slice(0, 2)).toEqual(['/auth/logout', null])

    postMock.mockResolvedValueOnce({})
    await authService.logout('https://fcm.googleapis.com/abc')
    expect(postMock.mock.calls[1].slice(0, 2)).toEqual([
      '/auth/logout',
      { push_endpoint: 'https://fcm.googleapis.com/abc' },
    ])
  })

  it('tries to log out twice before giving up', async () => {
    const offline = new Error('Network Error')
    const down = Object.assign(new Error('Bad Gateway'), { response: { status: 502 } })
    postMock.mockRejectedValueOnce(offline).mockResolvedValueOnce({})
    await authService.logout()
    expect(postMock).toHaveBeenCalledTimes(2)

    postMock.mockReset()
    postMock.mockRejectedValueOnce(offline).mockRejectedValueOnce(down)
    await expect(authService.logout()).rejects.toBe(down)
    expect(postMock).toHaveBeenCalledTimes(2)
  })

  it('counts a session that is already over as logged out', async () => {
    postMock.mockRejectedValueOnce(
      Object.assign(new Error('Unauthorized'), { response: { status: 401 } })
    )
    await expect(authService.logout()).resolves.toBeUndefined()
    expect(postMock).toHaveBeenCalledTimes(1)
  })

  it('meme service proxies', () => {
    memeService.getRandomMeme()
    expect(getMock).toHaveBeenCalledWith('/meme')
  })

  it('statistics service handles success and error', async () => {
    const response = { data: { count: 1 } }
    getMock.mockResolvedValueOnce(response)
    await expect(statisticsService.getSystemStatistics()).resolves.toBe(response)

    const error = new Error('fail')
    getMock.mockRejectedValueOnce(error)
    await expect(statisticsService.getSystemStatistics()).rejects.toThrow('fail')
  })

  it('discussion service proxies', async () => {
    discussionService.listArchiveMessages('course-1', 'arch-1')
    expect(getMock).toHaveBeenCalledWith('/courses/course-1/archives/arch-1/discussion/messages', {
      params: { limit: 50, before_id: undefined },
    })

    discussionService.deleteArchiveMessage('course-1', 'arch-1', 123)
    expect(deleteMock).toHaveBeenCalledWith('/courses/course-1/archives/arch-1/discussion/123')

    const originalWebSocket = globalThis.WebSocket
    const webSocketMock = vi.fn(function WebSocket(url) {
      return { url }
    })
    globalThis.WebSocket = webSocketMock
    getMock.mockResolvedValue({ data: { url: 'https://files/a.pdf', ws_ticket: 'preview-ticket' } })
    postMock.mockResolvedValue({ data: { ticket: 'fresh-ticket' } })
    const path = 'ws://localhost/courses/course-1/archives/arch-1/discussion/ws'

    // The preview link brings the ticket for its discussion
    await archiveService.getArchivePreviewUrl('course-1', 'arch-1')
    const ws = await discussionService.openArchiveDiscussionWebSocket('course-1', 'arch-1')
    expect(ws.url).toBe(`${path}?ticket=preview-ticket`)
    expect(postMock).not.toHaveBeenCalled()

    // Used once; a reconnect asks for a new one
    await discussionService.openArchiveDiscussionWebSocket('course-1', 'arch-1')
    expect(postMock).toHaveBeenLastCalledWith('/auth/ws-ticket', { purpose: 'discussion:arch-1' })
    expect(webSocketMock).toHaveBeenLastCalledWith(`${path}?ticket=fresh-ticket`)

    // A kept ticket only opens its own archive's discussion
    await archiveService.getArchivePreviewUrl('course-1', 'arch-1')
    await discussionService.openArchiveDiscussionWebSocket('course-1', 'arch-2')
    expect(postMock).toHaveBeenLastCalledWith('/auth/ws-ticket', { purpose: 'discussion:arch-2' })

    // A ticket older than its lifetime is not tried
    const now = Date.now()
    const clock = vi.spyOn(Date, 'now').mockReturnValue(now)
    await archiveService.getArchivePreviewUrl('course-1', 'arch-3')
    clock.mockReturnValue(now + 61 * 1000)
    postMock.mockClear()
    await discussionService.openArchiveDiscussionWebSocket('course-1', 'arch-3')
    expect(postMock).toHaveBeenCalledWith('/auth/ws-ticket', { purpose: 'discussion:arch-3' })
    clock.mockRestore()

    globalThis.WebSocket = originalWebSocket
  })

  it('user service proxies and keeps the profile per user', async () => {
    const tokenFor = (uid, iat) => `h.${btoa(JSON.stringify({ uid, iat })).replace(/=+$/, '')}.s`
    sessionStorage.setItem('auth-token', tokenFor(1, 1))
    getMock.mockResolvedValue({ data: { name: 'me' } })
    patchMock.mockResolvedValue({ data: { nickname: 'Nick' } })

    await userService.getMe()
    expect(getMock).toHaveBeenCalledWith('/users/me')
    await userService.getMe()
    expect(getMock).toHaveBeenCalledTimes(1)

    // A refreshed token for the same user keeps it
    sessionStorage.setItem('auth-token', tokenFor(1, 2))
    await userService.getMe()
    expect(getMock).toHaveBeenCalledTimes(1)

    // Another user asks again
    sessionStorage.setItem('auth-token', tokenFor(2, 1))
    await userService.getMe()
    expect(getMock).toHaveBeenCalledTimes(2)

    // A nickname change makes the stored profile stale
    await userService.updateMyNickname('Nick')
    expect(patchMock).toHaveBeenCalledWith('/users/me/nickname', { nickname: 'Nick' })
    await userService.getMe()
    expect(getMock).toHaveBeenCalledTimes(3)

    // A failed request is not kept
    sessionStorage.setItem('auth-token', tokenFor(3, 1))
    getMock.mockRejectedValueOnce(new Error('offline'))
    await expect(userService.getMe()).rejects.toThrow('offline')
    await userService.getMe()
    expect(getMock).toHaveBeenCalledTimes(5)

    // Login and logout drop it
    userService.forgetMe()
    await userService.getMe()
    expect(getMock).toHaveBeenCalledTimes(6)
    sessionStorage.clear()
  })

  it('myArchiveService proxies to API client', () => {
    myArchiveService.getMyArchives()
    expect(getMock).toHaveBeenLastCalledWith('/users/me/archives')
    myArchiveService.getFavorites()
    expect(getMock).toHaveBeenLastCalledWith('/users/me/favorites')
    myArchiveService.addFavorite(7)
    expect(putMock).toHaveBeenLastCalledWith('/users/me/favorites/7')
    myArchiveService.removeFavorite(7)
    expect(deleteMock).toHaveBeenLastCalledWith('/users/me/favorites/7')
    myArchiveService.recordView(7)
    expect(putMock).toHaveBeenLastCalledWith('/users/me/recent/7')
  })

  it('admin service exports call API client', () => {
    adminService.getCourses()
    expect(getMock).toHaveBeenCalledWith('/courses/admin/courses')

    adminService.createCourse({ name: 'New' })
    expect(postMock).toHaveBeenCalledWith('/courses/admin/courses', { name: 'New' })

    adminService.updateCourse(1, { name: 'Updated' })
    expect(putMock).toHaveBeenCalledWith('/courses/admin/courses/1', { name: 'Updated' })

    adminService.deleteCourse(1)
    expect(deleteMock).toHaveBeenCalledWith('/courses/admin/courses/1')

    adminService.getUsers({ page: 2, page_size: 10 })
    expect(getMock).toHaveBeenCalledWith('/users/admin/users', {
      params: { page: 2, page_size: 10 },
    })

    adminService.createUser({ name: 'Alice' })
    expect(postMock).toHaveBeenCalledWith('/users/admin/users', { name: 'Alice' })

    adminService.updateUser(2, { name: 'Bob' })
    expect(putMock).toHaveBeenCalledWith('/users/admin/users/2', { name: 'Bob' })

    adminService.deleteUser(2)
    expect(deleteMock).toHaveBeenCalledWith('/users/admin/users/2')
  })
})
