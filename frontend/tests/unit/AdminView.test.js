import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { shallowMount, flushPromises } from '@vue/test-utils'
import AdminView from '@/views/Admin.vue'

const sampleCourses = [
  { id: 1, name: 'Algorithms', category: 'junior' },
  { id: 2, name: 'Calculus', category: 'freshman' },
]

const sampleUsers = [
  { id: 1, name: 'Alice', email: 'alice@example.com', is_admin: true, is_local: true },
  { id: 2, name: 'Bob', email: 'bob@example.com', is_admin: false, is_local: false },
]

const now = new Date()
const sampleNotifications = [
  {
    id: 1,
    title: '維護通知',
    body: '系統維護中',
    severity: 'info',
    is_active: true,
    starts_at: new Date(now.getTime() - 3600_000).toISOString(),
    ends_at: new Date(now.getTime() + 3600_000).toISOString(),
    created_at: now.toISOString(),
  },
  {
    id: 2,
    title: '過期公告',
    body: '過期',
    severity: 'danger',
    is_active: true,
    starts_at: new Date(now.getTime() - 7200_000).toISOString(),
    ends_at: new Date(now.getTime() - 3600_000).toISOString(),
    created_at: new Date(now.getTime() - 86400_000).toISOString(),
  },
]

const getCoursesMock = vi.hoisted(() => vi.fn())
const createCourseMock = vi.hoisted(() => vi.fn())
const updateCourseMock = vi.hoisted(() => vi.fn())
const deleteCourseMock = vi.hoisted(() => vi.fn())

const getUsersMock = vi.hoisted(() => vi.fn())
const createUserMock = vi.hoisted(() => vi.fn())
const updateUserMock = vi.hoisted(() => vi.fn())
const deleteUserMock = vi.hoisted(() => vi.fn())
const restoreUserMock = vi.hoisted(() => vi.fn())

const notificationGetAllMock = vi.hoisted(() => vi.fn())
const notificationCreateMock = vi.hoisted(() => vi.fn())
const notificationUpdateMock = vi.hoisted(() => vi.fn())
const notificationRemoveMock = vi.hoisted(() => vi.fn())

const trackEventMock = vi.hoisted(() => vi.fn())
const isUnauthorizedErrorMock = vi.hoisted(() => vi.fn(() => false))

const confirmRequireMock = vi.hoisted(() => vi.fn((options) => options.accept && options.accept()))
const toastAddMock = vi.hoisted(() => vi.fn())

vi.mock('primevue/useconfirm', () => ({
  useConfirm: () => ({
    require: confirmRequireMock,
  }),
}))

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({
    add: toastAddMock,
  }),
}))

vi.mock('@/utils/auth', () => ({
  getCurrentUser: () => ({ id: 99 }),
}))

vi.mock('@/utils/http', () => ({
  isUnauthorizedError: isUnauthorizedErrorMock,
}))

vi.mock('@/utils/analytics', () => ({
  trackEvent: trackEventMock,
  EVENTS: {
    CREATE_COURSE: 'create-course',
    UPDATE_COURSE: 'update-course',
    DELETE_COURSE: 'delete-course',
    CREATE_USER: 'create-user',
    UPDATE_USER: 'update-user',
    DELETE_USER: 'delete-user',
    CREATE_NOTIFICATION: 'create-notification',
    UPDATE_NOTIFICATION: 'update-notification',
    DELETE_NOTIFICATION: 'delete-notification',
    SWITCH_TAB: 'switch-tab',
  },
}))

const getPendingCountMock = vi.hoisted(() => vi.fn(async () => ({ data: { count: 0 } })))

vi.mock('@/api', () => ({
  reportService: { getPendingCount: getPendingCountMock },
  getCourses: getCoursesMock,
  createCourse: createCourseMock,
  updateCourse: updateCourseMock,
  deleteCourse: deleteCourseMock,
  getUsers: getUsersMock,
  createUser: createUserMock,
  updateUser: updateUserMock,
  deleteUser: deleteUserMock,
  restoreUser: restoreUserMock,
  notificationService: {
    getAllAdmin: notificationGetAllMock,
    create: notificationCreateMock,
    update: notificationUpdateMock,
    remove: notificationRemoveMock,
  },
}))

function createWrapper(options) {
  return shallowMount(AdminView, options)
}

let consoleErrorSpy

describe('AdminView', () => {
  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.useFakeTimers()
    vi.setSystemTime(now)
    getCoursesMock.mockResolvedValue({ data: sampleCourses })
    // The server answers with the saved course
    createCourseMock.mockImplementation(async (payload) => ({ data: { id: 100, ...payload } }))
    updateCourseMock.mockImplementation(async (id, payload) => ({ data: { id, ...payload } }))
    deleteCourseMock.mockResolvedValue()

    getUsersMock.mockResolvedValue({
      data: { items: sampleUsers, total: sampleUsers.length, page: 1, page_size: 10 },
    })
    createUserMock.mockResolvedValue()
    updateUserMock.mockResolvedValue()
    deleteUserMock.mockResolvedValue()
    restoreUserMock.mockResolvedValue()

    notificationGetAllMock.mockResolvedValue({ data: sampleNotifications })
    notificationCreateMock.mockImplementation(async (payload) => ({
      data: { id: 500, ...payload },
    }))
    notificationUpdateMock.mockImplementation(async (id, payload) => ({ data: { id, ...payload } }))
    notificationRemoveMock.mockResolvedValue()

    trackEventMock.mockReset()
    toastAddMock.mockReset()
    confirmRequireMock.mockClear()
    isUnauthorizedErrorMock.mockReturnValue(false)

    localStorage.clear()
  })

  afterEach(() => {
    consoleErrorSpy?.mockRestore()
    vi.useRealTimers()
    vi.resetModules()
  })

  it('pages, sorts and ignores stale user responses', async () => {
    const wrapper = createWrapper()
    await flushPromises()
    await wrapper.vm.handleTabChange('1')
    await flushPromises()

    wrapper.vm.onUserPage({ first: 20, rows: 10 })
    await flushPromises()
    expect(getUsersMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 3, page_size: 10 })
    )

    wrapper.vm.onUserSort({ multiSortMeta: [{ field: 'email', order: -1 }] })
    await flushPromises()
    expect(getUsersMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 1, sort: '-email' })
    )

    // A slow earlier response must not replace a newer one
    let resolveSlow
    getUsersMock.mockImplementationOnce(() => new Promise((resolve) => (resolveSlow = resolve)))
    getUsersMock.mockResolvedValueOnce({
      data: { items: [sampleUsers[1]], total: 1, page: 1, page_size: 10 },
    })
    wrapper.vm.onUserPage({ first: 0, rows: 10 })
    wrapper.vm.onUserPage({ first: 0, rows: 10 })
    await flushPromises()
    resolveSlow({ data: { items: sampleUsers, total: 2, page: 1, page_size: 10 } })
    await flushPromises()
    expect(wrapper.vm.users).toEqual([sampleUsers[1]])
    expect(wrapper.vm.usersLoading).toBe(false)
  })

  it('filters users by account type', async () => {
    const wrapper = createWrapper()
    await flushPromises()
    await wrapper.vm.handleTabChange('1')
    await flushPromises()

    wrapper.vm.onUserPage({ first: 20, rows: 10 })
    await flushPromises()
    wrapper.vm.filterAccountType = 'google'
    await flushPromises()
    expect(getUsersMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 1, account_type: 'google' })
    )

    wrapper.vm.filterAccountType = null
    await flushPromises()
    expect(getUsersMock.mock.lastCall[0]).not.toHaveProperty('account_type')
  })

  it('loads data and handles admin actions', async () => {
    const wrapper = createWrapper()

    await flushPromises()

    expect(getCoursesMock).toHaveBeenCalled()
    expect(getUsersMock).not.toHaveBeenCalled()
    expect(wrapper.vm.filteredCourses.length).toBe(2)

    await wrapper.vm.handleTabChange('1')
    await flushPromises()

    expect(getUsersMock).toHaveBeenCalledWith({
      page: 1,
      page_size: 10,
      sort: '-is_admin,name',
      status: 'active',
    })
    expect(wrapper.vm.users.length).toBe(2)
    expect(wrapper.vm.usersTotal).toBe(2)

    wrapper.vm.openCreateDialog()
    wrapper.vm.courseForm.name = 'Discrete Math'
    wrapper.vm.courseForm.category = 'freshman'
    await wrapper.vm.saveCourse()

    expect(createCourseMock).toHaveBeenCalledWith({
      name: 'Discrete Math',
      category: 'freshman',
    })
    expect(trackEventMock).toHaveBeenCalledWith('create-course', expect.any(Object))
    expect(wrapper.vm.courses.map((course) => course.name)).toEqual([
      'Algorithms',
      'Calculus',
      'Discrete Math',
    ])

    wrapper.vm.openEditDialog(sampleCourses[0])
    wrapper.vm.courseForm.name = 'Algorithms Advanced'
    await wrapper.vm.saveCourse()
    expect(updateCourseMock).toHaveBeenCalled()
    expect(wrapper.vm.courses[0]).toEqual({
      id: 1,
      name: 'Algorithms Advanced',
      category: 'junior',
    })

    deleteCourseMock.mockResolvedValueOnce({ data: { deleted_archives: 12 } })
    wrapper.vm.confirmDeleteCourse(sampleCourses[0])
    expect(confirmRequireMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ message: expect.stringContaining('所有考古題也會一併刪除') })
    )
    expect(deleteCourseMock).toHaveBeenCalledWith(sampleCourses[0].id)
    await flushPromises()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '課程已刪除，連同 12 份考古題' })
    )
    expect(wrapper.vm.courses.map((course) => course.id)).toEqual([2, 100])
    // The list was updated from the answers, not loaded again
    expect(getCoursesMock).toHaveBeenCalledTimes(1)

    wrapper.vm.openCreateUserDialog()
    wrapper.vm.userForm.name = 'Charlie'
    wrapper.vm.userForm.email = 'charlie@example.com'
    wrapper.vm.userForm.password = 'secret'
    wrapper.vm.userForm.is_admin = true
    await wrapper.vm.saveUser()
    expect(createUserMock).toHaveBeenCalledWith({
      name: 'Charlie',
      email: 'charlie@example.com',
      password: 'secret',
      is_admin: true,
    })

    wrapper.vm.openEditUserDialog(sampleUsers[1])
    wrapper.vm.userForm.name = 'Bob Updated'
    wrapper.vm.userForm.password = ''
    await wrapper.vm.saveUser()
    expect(updateUserMock).toHaveBeenCalledWith(sampleUsers[1].id, {
      name: 'Bob Updated',
      email: sampleUsers[1].email,
      is_admin: sampleUsers[1].is_admin,
    })

    wrapper.vm.confirmDeleteUser(sampleUsers[1])
    expect(deleteUserMock).toHaveBeenCalledWith(sampleUsers[1].id)
    // Student ids must not be sent to analytics
    for (const [, data] of trackEventMock.mock.calls) {
      expect(data).not.toHaveProperty('userName')
    }

    wrapper.vm.confirmRestoreUser(sampleUsers[1])
    expect(restoreUserMock).toHaveBeenCalledWith(sampleUsers[1].id)

    await wrapper.vm.handleTabChange('2')
    await flushPromises()
    expect(wrapper.vm.notifications.length).toBe(2)

    wrapper.vm.openNotificationCreateDialog()
    wrapper.vm.notificationForm.title = '新公告'
    wrapper.vm.notificationForm.body = '內容'
    wrapper.vm.notificationForm.starts_at = new Date(now.getTime() - 1000)
    wrapper.vm.notificationForm.ends_at = new Date(now.getTime() + 1000)
    await wrapper.vm.saveNotification()
    expect(notificationCreateMock).toHaveBeenCalled()
    expect(wrapper.vm.notifications.map((item) => item.id)).toEqual([
      500,
      ...sampleNotifications.map((item) => item.id),
    ])
    expect(wrapper.vm.filteredNotifications.length).toBe(3)

    wrapper.vm.openNotificationEditDialog(sampleNotifications[0])
    wrapper.vm.notificationForm.body = '更新內容'
    await wrapper.vm.saveNotification()
    expect(notificationUpdateMock).toHaveBeenCalledWith(
      sampleNotifications[0].id,
      expect.objectContaining({ body: '更新內容' })
    )
    // The edited notice moves to the top, as the server orders by last change
    expect(wrapper.vm.notifications[0]).toEqual(
      expect.objectContaining({ id: sampleNotifications[0].id, body: '更新內容' })
    )
    expect(wrapper.vm.notifications.length).toBe(3)

    wrapper.vm.confirmDeleteNotification(sampleNotifications[0])
    expect(notificationRemoveMock).toHaveBeenCalledWith(sampleNotifications[0].id)
    await flushPromises()
    expect(wrapper.vm.notifications.map((item) => item.id)).not.toContain(sampleNotifications[0].id)
    expect(notificationGetAllMock).toHaveBeenCalledTimes(1)

    // Tabs keep their data while the page is open
    await wrapper.vm.handleTabChange('0')
    await wrapper.vm.handleTabChange('2')
    await flushPromises()
    expect(getCoursesMock).toHaveBeenCalledTimes(1)
    expect(notificationGetAllMock).toHaveBeenCalledTimes(1)

    expect(wrapper.vm.getCategoryName('freshman')).toBe('大一課程')
    expect(wrapper.vm.getCategorySeverity('graduate')).toBe('contrast')
    expect(wrapper.vm.getCategorySeverity('junior')).toBe('warn')
    expect(wrapper.vm.isNotificationEffective(sampleNotifications[0])).toBe(true)
    expect(wrapper.vm.isNotificationEffective(sampleNotifications[1])).toBe(false)

    wrapper.unmount()
  })

  it('refreshes a tab quietly once its rows are a minute old', async () => {
    const wrapper = createWrapper()
    await flushPromises()
    await wrapper.vm.handleTabChange('2')
    await flushPromises()
    expect(getCoursesMock).toHaveBeenCalledTimes(1)

    // Within a minute the kept rows are shown without asking again
    vi.advanceTimersByTime(60 * 1000)
    await wrapper.vm.handleTabChange('0')
    await flushPromises()
    expect(getCoursesMock).toHaveBeenCalledTimes(1)

    await wrapper.vm.handleTabChange('2')
    vi.advanceTimersByTime(1)
    let resolve
    getCoursesMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    await wrapper.vm.handleTabChange('0')
    await flushPromises()
    expect(getCoursesMock).toHaveBeenCalledTimes(2)
    // The kept rows stay on screen, without the loading state
    expect(wrapper.vm.coursesLoading).toBe(false)
    expect(wrapper.vm.courses.length).toBe(2)

    resolve({ data: [...sampleCourses, { id: 3, name: 'Physics', category: 'freshman' }] })
    await flushPromises()
    expect(wrapper.vm.courses.map((course) => course.id)).toEqual([1, 2, 3])

    // A failed quiet refresh keeps the rows and shows no error toast
    vi.advanceTimersByTime(60 * 1000 + 1)
    await wrapper.vm.handleTabChange('2')
    getCoursesMock.mockRejectedValueOnce(new Error('offline'))
    toastAddMock.mockClear()
    await wrapper.vm.handleTabChange('0')
    await flushPromises()
    expect(wrapper.vm.courses.length).toBe(3)
    expect(toastAddMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('does not let a refresh sent before a change undo it', async () => {
    const wrapper = createWrapper()
    await flushPromises()
    await wrapper.vm.handleTabChange('2')
    await flushPromises()
    await wrapper.vm.handleTabChange('0')
    vi.advanceTimersByTime(60 * 1000 + 1)

    let resolve
    notificationGetAllMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    await wrapper.vm.handleTabChange('2')
    await flushPromises()

    notificationRemoveMock.mockResolvedValueOnce()
    await wrapper.vm.deleteNotificationAction(sampleNotifications[0])
    resolve({ data: sampleNotifications })
    await flushPromises()

    expect(wrapper.vm.notifications.map((item) => item.id)).not.toContain(sampleNotifications[0].id)
    wrapper.unmount()
  })

  it('shows the whole list after an item was added before it first arrived', async () => {
    let answerFirst
    getCoursesMock.mockImplementationOnce(() => new Promise((r) => (answerFirst = r)))
    const wrapper = createWrapper()
    await flushPromises()
    const created = { id: 100, name: 'New', category: 'freshman' }
    getCoursesMock.mockResolvedValueOnce({ data: [...sampleCourses, created] })
    wrapper.vm.openCreateDialog()
    wrapper.vm.courseForm = { name: 'New', category: 'freshman' }
    await wrapper.vm.saveCourse()
    answerFirst({ data: sampleCourses })
    await flushPromises()
    expect(getCoursesMock).toHaveBeenCalledTimes(2)
    expect(wrapper.vm.courses.map((course) => course.id)).toEqual([1, 2, 100])
    wrapper.unmount()
  })

  it('loads a tab again when its first load failed', async () => {
    getCoursesMock.mockRejectedValueOnce(new Error('offline'))
    const wrapper = createWrapper()
    await flushPromises()
    expect(wrapper.vm.courses).toEqual([])

    await wrapper.vm.handleTabChange('2')
    await wrapper.vm.handleTabChange('0')
    await flushPromises()

    expect(getCoursesMock).toHaveBeenCalledTimes(2)
    expect(wrapper.vm.courses.length).toBe(2)
    wrapper.unmount()
  })

  it('validates forms and handles failure branches', async () => {
    const wrapper = createWrapper()

    await flushPromises()

    createCourseMock.mockClear()
    createUserMock.mockClear()
    notificationCreateMock.mockClear()
    toastAddMock.mockClear()

    wrapper.vm.openCreateDialog()
    wrapper.vm.courseForm.name = '   '
    wrapper.vm.courseForm.category = ''
    await wrapper.vm.saveCourse()
    expect(createCourseMock).not.toHaveBeenCalled()
    expect(wrapper.vm.courseFormErrors).toMatchObject({
      name: '課程名稱是必填欄位',
      category: '分類是必填欄位',
    })

    wrapper.vm.openCreateUserDialog()
    wrapper.vm.userForm.name = ' '
    wrapper.vm.userForm.email = 'invalid-email'
    wrapper.vm.userForm.password = ''
    await wrapper.vm.saveUser()
    expect(createUserMock).not.toHaveBeenCalled()
    expect(wrapper.vm.userFormErrors).toMatchObject({
      name: '使用者名稱是必填欄位',
      email: '電子郵件格式不正確',
      password: '密碼是必填欄位',
    })

    wrapper.vm.openNotificationCreateDialog()
    wrapper.vm.notificationForm.title = ' '
    wrapper.vm.notificationForm.body = ''
    wrapper.vm.notificationForm.starts_at = new Date(now.getTime() + 10_000)
    wrapper.vm.notificationForm.ends_at = new Date(now.getTime() - 10_000)
    await wrapper.vm.saveNotification()
    expect(notificationCreateMock).not.toHaveBeenCalled()
    expect(wrapper.vm.notificationFormErrors).toMatchObject({
      title: '公告標題是必填欄位',
      body: '公告內容是必填欄位',
      ends_at: '結束時間需晚於生效時間',
    })

    toastAddMock.mockClear()
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    getCoursesMock.mockRejectedValueOnce(new Error('unauthorized'))
    await wrapper.vm.loadCourses()
    expect(toastAddMock).not.toHaveBeenCalled()

    toastAddMock.mockClear()
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    getUsersMock.mockRejectedValueOnce(new Error('boom'))
    await wrapper.vm.loadUsers()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ detail: '載入使用者失敗' }))

    toastAddMock.mockClear()
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    notificationGetAllMock.mockRejectedValueOnce(new Error('fail'))
    await wrapper.vm.loadNotifications()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ detail: '載入公告失敗' }))

    notificationGetAllMock.mockReset()
    notificationGetAllMock.mockResolvedValue({ data: sampleNotifications })
    trackEventMock.mockClear()

    wrapper.vm.notifications = []
    await wrapper.vm.handleTabChange('2')

    expect(localStorage.getItem('admin-current-tab')).toBe('2')
    expect(trackEventMock).toHaveBeenCalledWith(
      'switch-tab',
      expect.objectContaining({ tab: 'notifications' })
    )

    await flushPromises()
    expect(notificationGetAllMock).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })

  it('handles create and delete error branches with unauthorized checks', async () => {
    const wrapper = createWrapper()

    await flushPromises()

    toastAddMock.mockClear()

    wrapper.vm.openCreateDialog()
    wrapper.vm.courseForm.name = 'Linear Algebra'
    wrapper.vm.courseForm.category = 'freshman'
    createCourseMock.mockRejectedValueOnce(new Error('create-fail'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.saveCourse()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ detail: '課程新增失敗' }))

    toastAddMock.mockClear()
    createCourseMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await wrapper.vm.saveCourse()
    expect(toastAddMock).not.toHaveBeenCalled()

    wrapper.vm.openCreateUserDialog()
    wrapper.vm.userForm.name = 'Dave'
    wrapper.vm.userForm.email = 'dave@example.com'
    wrapper.vm.userForm.password = 'secret'
    createUserMock.mockRejectedValueOnce(new Error('user-fail'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.saveUser()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ detail: '使用者新增失敗' }))

    toastAddMock.mockClear()
    createUserMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await wrapper.vm.saveUser()
    expect(toastAddMock).not.toHaveBeenCalled()

    wrapper.vm.openNotificationCreateDialog()
    wrapper.vm.notificationForm.title = 'System Notice'
    wrapper.vm.notificationForm.body = 'Content'
    notificationCreateMock.mockRejectedValueOnce(new Error('notify-fail'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.saveNotification()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ detail: '公告新增失敗' }))

    toastAddMock.mockClear()
    notificationCreateMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    wrapper.vm.notificationForm.title = 'System Notice'
    wrapper.vm.notificationForm.body = 'Content'
    await wrapper.vm.saveNotification()
    expect(toastAddMock).not.toHaveBeenCalled()

    toastAddMock.mockClear()
    deleteCourseMock.mockRejectedValueOnce(new Error('delete-fail'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.deleteCourseAction({ id: 3, name: 'Course', category: 'junior' })
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ detail: '課程刪除失敗' }))

    trackEventMock.mockClear()
    localStorage.clear()
    await wrapper.vm.handleTabChange('1')
    expect(localStorage.getItem('admin-current-tab')).toBe('1')
    expect(trackEventMock).toHaveBeenCalledWith('switch-tab', { tab: 'users' })

    wrapper.unmount()
  })

  it('says why saving failed when a name or email is taken', async () => {
    const wrapper = createWrapper()
    const { vm } = wrapper
    await flushPromises()
    const refuse = (detail) => ({ response: { status: 400, data: { detail } } })
    const lastToast = () => toastAddMock.mock.lastCall[0]

    vm.openCreateDialog()
    vm.courseForm = { name: 'Calculus', category: 'freshman' }
    createCourseMock.mockRejectedValueOnce(
      refuse('Course with this name and category already exists')
    )
    await vm.saveCourse()
    expect(lastToast()).toMatchObject({ severity: 'error', detail: '這個分類已有同名課程' })
    // The form stays open, to change the name
    expect(vm.showCourseDialog).toBe(true)

    vm.openCreateUserDialog()
    vm.userForm = { name: 'Bob', email: 'bob@example.com', password: 'secret', is_admin: false }
    createUserMock.mockRejectedValueOnce(refuse('User with this name already exists'))
    await vm.saveUser()
    expect(lastToast()).toMatchObject({ severity: 'error', detail: '這個名稱已被使用' })
    expect(vm.showUserDialog).toBe(true)

    vm.openEditUserDialog(sampleUsers[0])
    updateUserMock.mockRejectedValueOnce(refuse('User with this email already exists'))
    await vm.saveUser()
    expect(lastToast()).toMatchObject({ severity: 'error', detail: '這個電子郵件已被使用' })

    updateUserMock.mockRejectedValueOnce(refuse('Something else'))
    await vm.saveUser()
    expect(lastToast()).toMatchObject({ detail: '使用者更新失敗' })
    wrapper.unmount()
  })

  it('covers filtering utilities and helper branches', async () => {
    const wrapper = createWrapper()

    await flushPromises()

    await wrapper.vm.loadNotifications()
    await flushPromises()

    await wrapper.vm.handleTabChange('1')
    await flushPromises()

    wrapper.vm.searchQuery = 'alg'
    await wrapper.vm.$nextTick()
    expect(wrapper.vm.filteredCourses).toEqual([sampleCourses[0]])

    // Typed with a Chinese input method, whose brackets, digits and letters are full-width
    const calculus = { id: 3, name: '微積分(一)A2', category: 'freshman' }
    wrapper.vm.courses = [...sampleCourses, calculus]
    wrapper.vm.searchQuery = '微積分（一）ａ２'
    await wrapper.vm.$nextTick()
    expect(wrapper.vm.filteredCourses).toEqual([calculus])
    wrapper.vm.courses = sampleCourses

    wrapper.vm.searchQuery = ''
    await wrapper.vm.$nextTick()
    wrapper.vm.filterCategory = 'freshman'
    await wrapper.vm.$nextTick()
    expect(wrapper.vm.filteredCourses).toEqual([sampleCourses[1]])

    // Search is sent to the API after the user stops typing
    getUsersMock.mockClear()
    wrapper.vm.userSearchQuery = 'bob'
    await wrapper.vm.$nextTick()
    expect(getUsersMock).not.toHaveBeenCalled()
    vi.advanceTimersByTime(300)
    await flushPromises()
    expect(getUsersMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ search: 'bob', page: 1 })
    )

    wrapper.vm.userSearchQuery = ''
    await wrapper.vm.$nextTick()
    vi.advanceTimersByTime(300)
    await flushPromises()
    wrapper.vm.filterUserType = true
    await flushPromises()
    expect(getUsersMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ is_admin: true, page: 1 })
    )
    expect(getUsersMock.mock.lastCall[0]).not.toHaveProperty('search')

    wrapper.vm.filterUserStatus = 'suspended'
    await flushPromises()
    expect(getUsersMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: 'suspended', page: 1 })
    )

    wrapper.vm.notificationSearchQuery = '維護'
    wrapper.vm.notificationSeverityFilter = 'info'
    await wrapper.vm.$nextTick()
    expect(wrapper.vm.filteredNotifications).toHaveLength(1)

    wrapper.vm.notificationSearchQuery = ''
    wrapper.vm.notificationSeverityFilter = 'danger'
    await wrapper.vm.$nextTick()
    expect(wrapper.vm.filteredNotifications).toHaveLength(1)

    const originalSetItem = localStorage.setItem
    localStorage.setItem = vi.fn(() => {
      throw new Error('storage disabled')
    })
    expect(() => wrapper.vm.saveTabToStorage('0')).not.toThrow()
    localStorage.setItem = originalSetItem

    expect(wrapper.vm.toDate('invalid')).toBeNull()
    expect(wrapper.vm.toDate(now.toISOString())).toBeInstanceOf(Date)

    toastAddMock.mockClear()
    deleteUserMock.mockRejectedValueOnce(new Error('forbidden'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await wrapper.vm.deleteUserAction(sampleUsers[0])
    expect(toastAddMock).not.toHaveBeenCalled()

    toastAddMock.mockClear()
    notificationRemoveMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await wrapper.vm.deleteNotificationAction(sampleNotifications[0])
    expect(toastAddMock).not.toHaveBeenCalled()

    toastAddMock.mockClear()
    wrapper.vm.closeCourseDialog()
    wrapper.vm.closeUserDialog()
    wrapper.vm.closeNotificationDialog()
    expect(wrapper.vm.showCourseDialog).toBe(false)
    expect(wrapper.vm.showUserDialog).toBe(false)
    expect(wrapper.vm.showNotificationDialog).toBe(false)

    wrapper.unmount()
  })

  it('does not offer admins to change their own admin rights', async () => {
    const wrapper = createWrapper({
      global: { stubs: { Dialog: { template: '<div><slot /></div>' } } },
    })
    const { vm } = wrapper
    await flushPromises()
    const isDisabled = () =>
      wrapper.findComponent('[inputid="user-form-is-admin"]').attributes('disabled') === 'true'

    // 99 is who is logged in
    vm.openEditUserDialog({ ...sampleUsers[0], id: 99 })
    await flushPromises()
    expect(isDisabled()).toBe(true)
    // The other fields can still be saved
    vm.userForm.name = 'Alice Updated'
    await vm.saveUser()
    expect(updateUserMock).toHaveBeenLastCalledWith(
      99,
      expect.objectContaining({ name: 'Alice Updated', is_admin: true })
    )

    vm.openEditUserDialog(sampleUsers[0])
    await flushPromises()
    expect(isDisabled()).toBe(false)
    vm.openCreateUserDialog()
    await flushPromises()
    expect(isDisabled()).toBe(false)
    wrapper.unmount()
  })

  it('shows what the operation log links to in its own tab', async () => {
    const wrapper = createWrapper()
    const { vm } = wrapper
    vm.filterCategory = 'junior'
    vm.filterUserType = true
    vm.notificationSeverityFilter = 'info'
    vm.handleTabChange('4')
    await flushPromises()

    vm.showDownloads({ title: 'Bob', details: { user_id: 2, day: '2026-12-21', count: 132 } })
    expect(vm.logRequest).toEqual({
      user: { id: 2, name: 'Bob' },
      action: 'download',
      day: '2026-12-21',
    })
    expect(vm.currentTab).toBe('4')

    vm.showInItsTab('course', 'Calculus')
    await flushPromises()
    expect(vm.currentTab).toBe('0')
    expect(vm.filteredCourses.map(({ id }) => id)).toEqual([2])

    vm.showInItsTab('user', 'Bob')
    await flushPromises()
    vi.advanceTimersByTime(300)
    await flushPromises()
    expect(vm.currentTab).toBe('1')
    // Also when the user is suspended
    const params = getUsersMock.mock.lastCall[0]
    expect(params).toMatchObject({ search: 'Bob', status: 'all', page: 1 })
    expect(params).not.toHaveProperty('is_admin')

    vm.showInItsTab('notification', '過期公告')
    await flushPromises()
    expect(vm.currentTab).toBe('2')
    expect(vm.filteredNotifications.map(({ id }) => id)).toEqual([2])
    wrapper.unmount()
  })

  it('scrolls to the open tab, which a phone may not show', async () => {
    const scrollIntoView = vi.fn()
    Element.prototype.scrollIntoView = scrollIntoView
    const wrapper = createWrapper({
      global: { stubs: { Tabs: { template: '<div><i class="p-tab-active" /></div>' } } },
    })
    await flushPromises()
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
    wrapper.vm.handleTabChange('5')
    await flushPromises()
    expect(scrollIntoView).toHaveBeenCalledTimes(2)
    delete Element.prototype.scrollIntoView
    wrapper.unmount()
  })
})
