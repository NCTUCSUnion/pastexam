import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { getIssueContext } from '@/utils/issueContext.js'
import { mount, flushPromises } from '@vue/test-utils'
import { ref, nextTick } from 'vue'
import ArchiveView from '@/views/Archive.vue'
import { keepSharedArchive } from '@/utils/sharedArchive'
import { usePush } from '@/utils/usePush'
import { useMyArchives } from '@/utils/useMyArchives'

const trackEventMock = vi.hoisted(() => vi.fn())
const isUnauthorizedErrorMock = vi.hoisted(() => vi.fn())
const getCurrentUserMock = vi.hoisted(() =>
  vi.fn(() => ({
    id: 10,
    is_admin: true,
  }))
)
const isAuthenticatedMock = vi.hoisted(() => vi.fn(() => true))

// Nothing cached unless a test says otherwise
const peekCourseArchivesMock = vi.hoisted(() => vi.fn(() => null))
const listCoursesMock = vi.hoisted(() => vi.fn())
const getCourseArchivesMock = vi.hoisted(() => vi.fn())
const searchArchivesMock = vi.hoisted(() => vi.fn(async () => ({ data: { items: [] } })))
const getArchiveDownloadUrlMock = vi.hoisted(() => vi.fn())
const getArchivePreviewUrlMock = vi.hoisted(() => vi.fn())
const getArchiveDownloadLinksMock = vi.hoisted(() => vi.fn())
const deleteArchiveMock = vi.hoisted(() => vi.fn())
const updateArchiveMock = vi.hoisted(() => vi.fn())

const getMyArchivesMock = vi.hoisted(() => vi.fn())
const getFavoritesMock = vi.hoisted(() => vi.fn())
const addFavoriteMock = vi.hoisted(() => vi.fn())
const recordViewMock = vi.hoisted(() => vi.fn())

const toastAddMock = vi.hoisted(() => vi.fn())
const confirmRequireMock = vi.hoisted(() => vi.fn())

let originalCreateObjectURL
let originalRevokeObjectURL
let clickedLinks
let consoleErrorSpy

const sampleCourses = {
  freshman: [
    { id: 'c1', name: 'Calculus I' },
    { id: 'c2', name: 'Linear Algebra' },
  ],
  sophomore: [{ id: 'c3', name: 'Data Structures' }],
  junior: [],
  senior: [],
  graduate: [],
  interdisciplinary: [],
  general: [],
}

const baseArchives = [
  {
    id: 'a1',
    academic_year: '2023',
    name: 'Midterm',
    archive_type: 'midterm',
    professor: 'Prof. Chen',
    has_answers: true,
    is_mine: true,
    download_count: 3,
  },
  {
    id: 'a2',
    academic_year: '2022',
    name: 'Final',
    archive_type: 'final',
    professor: 'Prof. Wang',
    has_answers: false,
    is_mine: false,
    download_count: 1,
  },
]

const updatedArchives = baseArchives.map((archive, index) => ({
  ...archive,
  download_count: archive.download_count + index + 1,
}))

const pushServiceMock = vi.hoisted(() => ({
  getState: vi.fn(),
  saveDevice: vi.fn(),
  subscribeCourse: vi.fn(),
  unsubscribeCourse: vi.fn(),
}))
const requestPushPermissionMock = vi.hoisted(() => vi.fn())
const pushSubscriptionMock = vi.hoisted(() => ({
  endpoint: 'https://fcm.googleapis.com/abc',
  toJSON: () => ({ endpoint: 'https://fcm.googleapis.com/abc', keys: {} }),
  unsubscribe: async () => true,
}))
vi.mock('@/utils/webPush', () => ({
  getPushSubscription: async () => pushSubscriptionMock,
  isSubscribedWith: () => true,
  requestPushPermission: requestPushPermissionMock,
  subscribeBrowser: async () => pushSubscriptionMock,
}))

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({ add: toastAddMock }),
}))

vi.mock('@/api', () => ({
  courseService: {
    listCourses: listCoursesMock,
    getCourseArchives: getCourseArchivesMock,
    peekCourseArchives: peekCourseArchivesMock,
    searchArchives: searchArchivesMock,
    forgetCourses: vi.fn(),
  },
  archiveService: {
    getArchiveDownloadUrl: getArchiveDownloadUrlMock,
    getArchivePreviewUrl: getArchivePreviewUrlMock,
    getArchiveDownloadLinks: getArchiveDownloadLinksMock,
    deleteArchive: deleteArchiveMock,
    updateArchive: updateArchiveMock,
  },
  pushService: pushServiceMock,
  myArchiveService: {
    getMyArchives: getMyArchivesMock,
    getFavorites: getFavoritesMock,
    addFavorite: addFavoriteMock,
    recordView: recordViewMock,
  },
}))

const downloadAsZipMock = vi.hoisted(() => vi.fn())
vi.mock('@/utils/zipDownload', () => ({ downloadAsZip: downloadAsZipMock }))

vi.mock('@/components/PdfPreviewModal.vue', () => ({
  __esModule: true,
  default: {
    template: '<div><slot /></div>',
    props: ['visible', 'previewUrl', 'courseId', 'archiveId', 'loading', 'error'],
    emits: ['update:visible', 'download', 'hide', 'error'],
  },
}))

vi.mock('@/components/UploadArchiveDialog.vue', () => ({
  __esModule: true,
  default: {
    template: '<div></div>',
    props: ['visible'],
    emits: ['update:visible', 'success'],
  },
}))

vi.mock('@/components/EditArchiveDialog.vue', () => ({
  __esModule: true,
  default: {
    template: '<div></div>',
    props: ['visible', 'archive', 'courseId', 'coursesList', 'professors', 'refresh'],
    emits: ['update:visible'],
  },
}))

vi.mock('@/utils/auth', () => ({
  getCurrentUser: getCurrentUserMock,
  isAuthenticated: isAuthenticatedMock,
}))

vi.mock('@/utils/analytics', () => ({
  trackEvent: trackEventMock,
  EVENTS: {
    SEARCH_COURSE: 'search-course',
    SELECT_COURSE: 'select-course',
    DOWNLOAD_ARCHIVE: 'download-archive',
    PREVIEW_ARCHIVE: 'preview-archive',
    EDIT_ARCHIVE: 'edit-archive',
    DELETE_ARCHIVE: 'delete-archive',
    UPLOAD_ARCHIVE: 'upload-archive',
  },
}))

vi.mock('@/utils/http', () => ({
  isUnauthorizedError: isUnauthorizedErrorMock,
}))

const slotDivTemplate = '<div><slot /></div>'
const componentStubs = {
  InputText: { template: slotDivTemplate },
  Button: { template: slotDivTemplate },
  PanelMenu: { template: slotDivTemplate },
  Drawer: { template: slotDivTemplate },
  Tag: { template: slotDivTemplate },
  Toolbar: { template: slotDivTemplate },
  Select: { template: slotDivTemplate },
  Checkbox: { template: slotDivTemplate },
  ProgressSpinner: { template: '<div class="spinner"><slot /></div>' },
  Accordion: { template: slotDivTemplate },
  AccordionPanel: { template: slotDivTemplate },
  AccordionHeader: { template: slotDivTemplate },
  AccordionContent: { template: slotDivTemplate },
  Tabs: { template: slotDivTemplate },
  TabList: { template: slotDivTemplate },
  TabPanels: { template: slotDivTemplate },
  TabPanel: { template: slotDivTemplate },
  Dialog: { template: slotDivTemplate },
  AutoComplete: { template: slotDivTemplate },
  DatePicker: { template: slotDivTemplate },
  Divider: { template: '<div></div>' },
}

describe('ArchiveView', () => {
  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.useFakeTimers()
    localStorage.clear()
    sessionStorage.clear()
    trackEventMock.mockReset()
    isUnauthorizedErrorMock.mockReturnValue(false)
    listCoursesMock.mockResolvedValue({ data: sampleCourses })
    usePush().reset()
    pushServiceMock.getState.mockResolvedValue({
      data: { public_key: null, preferences: null, courses: [] },
    })
    useMyArchives().resetMyArchives()
    getMyArchivesMock.mockResolvedValue({
      data: { favorites: { items: [], ids: [] }, recent: [] },
    })
    getFavoritesMock.mockResolvedValue({ data: [] })
    recordViewMock.mockResolvedValue({ data: [] })
    getCourseArchivesMock.mockReset()
    peekCourseArchivesMock.mockReset()
    peekCourseArchivesMock.mockReturnValue(null)
    getCourseArchivesMock
      .mockResolvedValueOnce({ data: baseArchives })
      .mockResolvedValueOnce({ data: updatedArchives })
      .mockResolvedValue({ data: baseArchives })

    getArchiveDownloadUrlMock.mockResolvedValue({
      data: { url: 'https://example.com/archive.pdf' },
    })
    getArchivePreviewUrlMock.mockResolvedValue({
      data: { url: 'https://example.com/preview.pdf' },
    })
    deleteArchiveMock.mockResolvedValue()
    updateArchiveMock.mockResolvedValue()
    toastAddMock.mockReset()
    confirmRequireMock.mockReset()
    confirmRequireMock.mockImplementation(({ accept }) => accept && accept())

    originalCreateObjectURL = window.URL.createObjectURL
    originalRevokeObjectURL = window.URL.revokeObjectURL
    // Links the page clicks to start downloads, instead of jsdom navigating
    clickedLinks = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
      clickedLinks.push({ href: this.href, download: this.download })
    })
    window.URL.createObjectURL = vi.fn(() => 'blob:url')
    window.URL.revokeObjectURL = vi.fn()
    window.innerWidth = 1024
  })

  afterEach(() => {
    consoleErrorSpy?.mockRestore()
    vi.useRealTimers()
    vi.clearAllMocks()
    vi.restoreAllMocks()
    window.URL.createObjectURL = originalCreateObjectURL
    window.URL.revokeObjectURL = originalRevokeObjectURL
  })

  it('handles core archive interactions', async () => {
    const sidebarInjected = ref(true)

    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: sidebarInjected,
        },
        stubs: componentStubs,
      },
    })

    await flushPromises()
    vi.runAllTimers()
    await flushPromises()

    // The issue context is built on request, not written to storage on every change
    expect(sessionStorage.getItem('pastexam-issue-context')).toBeNull()
    const initialIssueContext = getIssueContext()
    expect(initialIssueContext.page).toBe('archive')

    const vm = wrapper.vm

    vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
    await flushPromises()
    vi.runAllTimers()
    await flushPromises()

    expect(getCourseArchivesMock).toHaveBeenCalled()
    expect(vm.selectedSubject).toBe('Calculus I')
    expect(vm.groupedArchives.length).toBeGreaterThan(0)

    const issueContextAfterSelect = getIssueContext()
    expect(issueContextAfterSelect.course).toEqual({ id: 'c1', name: 'Calculus I' })

    vm.filters.year = '2023'
    vm.filters.professor = 'Prof. Chen'
    vm.filters.type = 'midterm'
    vm.filters.hasAnswers = true
    await nextTick()

    vm.searchQuery = 'calc'
    vi.runAllTimers()
    await flushPromises()

    const issueContextAfterFilters = getIssueContext()
    expect(issueContextAfterFilters.filters).toEqual(
      expect.objectContaining({
        year: '2023',
        professor: 'Prof. Chen',
        type: 'midterm',
        hasAnswers: true,
        searchQuery: 'calc',
      })
    )

    const archiveItem = vm.groupedArchives[0].list[0]
    const downloadsBefore = archiveItem.downloadCount
    const archiveRequestsBefore = getCourseArchivesMock.mock.calls.length
    await vm.downloadArchive(archiveItem)
    await flushPromises()

    expect(getArchiveDownloadUrlMock).toHaveBeenCalled()
    // The browser downloads the signed link itself; the page never holds the PDF
    expect(clickedLinks).toEqual([{ href: 'https://example.com/archive.pdf', download: '' }])
    expect(window.URL.createObjectURL).not.toHaveBeenCalled()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ summary: '開始下載' }))
    // The download is counted locally instead of reloading the list
    expect(vm.archives.find((a) => a.id === archiveItem.id).downloadCount).toBe(downloadsBefore + 1)
    expect(getCourseArchivesMock.mock.calls.length).toBe(archiveRequestsBefore)

    await vm.previewArchive(archiveItem)
    await flushPromises()
    expect(vm.showPreview).toBe(true)
    expect(vm.selectedArchive.previewUrl).toContain('preview')

    const issueContextAfterPreview = getIssueContext()
    expect(issueContextAfterPreview.preview).toEqual(
      expect.objectContaining({
        open: true,
        archiveId: archiveItem.id,
      })
    )

    vm.handlePreviewError()
    expect(vm.previewError).toBe(true)

    // The preview saves the PDF it already loaded and only asks the API to count it
    clickedLinks = []
    getArchiveDownloadUrlMock.mockClear()
    const countBefore = vm.archives.find((a) => a.id === archiveItem.id).downloadCount
    const onDownloadComplete = vi.fn()
    await vm.handlePreviewDownload(onDownloadComplete, () =>
      Promise.resolve(new Uint8Array([37, 80, 68, 70]))
    )
    await flushPromises()
    expect(onDownloadComplete).toHaveBeenCalled()
    expect(clickedLinks).toEqual([
      { href: expect.stringContaining('blob:'), download: expect.stringMatching(/\.pdf$/) },
    ])
    expect(getArchiveDownloadUrlMock).toHaveBeenCalledTimes(1)
    expect(vm.archives.find((a) => a.id === archiveItem.id).downloadCount).toBe(countBefore + 1)

    // Without loaded bytes it falls back to the browser download
    clickedLinks = []
    const fallbackDone = vi.fn()
    await vm.handlePreviewDownload(fallbackDone, () => Promise.resolve(null))
    expect(fallbackDone).toHaveBeenCalled()
    expect(clickedLinks.map((link) => link.href)).toEqual(['https://example.com/archive.pdf'])

    vm.closePreview()
    expect(vm.showPreview).toBe(false)
    await nextTick()
    const issueContextAfterClosePreview = getIssueContext()
    expect(issueContextAfterClosePreview.preview?.open).toBe(false)

    const requestsBeforeDelete = getCourseArchivesMock.mock.calls.length
    vm.confirmDelete(archiveItem)
    await flushPromises()
    expect(deleteArchiveMock).toHaveBeenCalled()
    // Removed locally instead of reloading the list
    expect(vm.archives.some((a) => a.id === archiveItem.id)).toBe(false)
    expect(getCourseArchivesMock.mock.calls.length).toBe(requestsBeforeDelete)

    // Editing opens the lazily loaded dialog and reloads the page data after saving
    vm.openEditDialog(archiveItem)
    expect(vm.showEditDialog).toBe(true)
    expect(vm.editingArchive).toEqual(archiveItem)
    expect(trackEventMock).toHaveBeenCalledWith(
      'edit-archive',
      expect.objectContaining({ action: 'open-dialog' })
    )
    const coursesRequestsBefore = listCoursesMock.mock.calls.length
    const archiveRequestsBeforeEdits = getCourseArchivesMock.mock.calls.length
    const remaining = baseArchives.find((a) => vm.archives.some((item) => item.id === a.id))
    vm.refreshAfterEdit({
      ...remaining,
      name: 'Renamed',
      course: { id: 'c1', name: 'Calculus I', category: 'freshman' },
      course_created: false,
    })
    expect(vm.archives.find((a) => a.id === remaining.id).name).toBe('Renamed')

    // Moved into the course that is shown by now
    vm.refreshAfterEdit({
      ...remaining,
      id: 'a6',
      course: { id: 'c1', name: 'Calculus I', category: 'freshman' },
      course_created: false,
    })
    expect(vm.archives[0].id).toBe('a6')

    // Moved to a new course: gone from this list, the course joins the menu
    vm.refreshAfterEdit({
      ...remaining,
      course: { id: 'c9', name: 'Brand New', category: 'junior' },
      course_created: true,
    })
    expect(vm.archives.some((a) => a.id === remaining.id)).toBe(false)
    expect(vm.coursesList.junior).toEqual([{ id: 'c9', name: 'Brand New' }])

    // An upload to the course shown appears at once
    vm.handleUploadSuccess({
      archive: { ...baseArchives[0], id: 'a7', name: 'Quiz 1', professor: 'Prof. New' },
      course: { id: 'c1', name: 'Calculus I', category: 'freshman' },
      course_created: false,
    })
    expect(vm.archives[0]).toEqual(expect.objectContaining({ id: 'a7', name: 'Quiz 1' }))
    expect(vm.professors.map((p) => p.code)).toContain('Prof. New')
    // An upload to another, new course only adds that course
    vm.handleUploadSuccess({
      archive: { ...baseArchives[0], id: 'a8' },
      course: { id: 'c10', name: 'Other New', category: 'junior' },
      course_created: true,
    })
    expect(vm.archives.some((a) => a.id === 'a8')).toBe(false)
    expect(vm.coursesList.junior.map((c) => c.id)).toEqual(['c9', 'c10'])
    expect(listCoursesMock.mock.calls.length).toBe(coursesRequestsBefore)
    expect(getCourseArchivesMock.mock.calls.length).toBe(archiveRequestsBeforeEdits)

    wrapper.unmount()
  })

  it('does not let a list answer from before an upload hide the upload', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    const vm = wrapper.vm

    // The list request is still out when the upload finishes
    let answerOldList
    getCourseArchivesMock.mockReset()
    getCourseArchivesMock
      .mockImplementationOnce(() => new Promise((resolve) => (answerOldList = resolve)))
      .mockResolvedValueOnce({ data: [{ ...baseArchives[0], id: 'a7', name: 'Quiz 1' }] })
    vm.filterBySubject({ id: 'c1', label: 'Calculus I' })
    await flushPromises()

    vm.handleUploadSuccess({
      archive: { ...baseArchives[0], id: 'a7', name: 'Quiz 1' },
      // Created by someone else after the menu loaded
      course: { id: 'c1', name: 'Calculus I', category: 'freshman' },
      course_created: false,
    })
    answerOldList({ data: baseArchives })
    await flushPromises()

    // The list is asked for again and the older answer is ignored
    expect(getCourseArchivesMock).toHaveBeenCalledTimes(2)
    expect(vm.archives.map((a) => a.id)).toEqual(['a7'])
    expect(vm.loading).toBe(false)

    // After a failed load the upload is not shown as the course's only exam
    getCourseArchivesMock
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({ data: [...baseArchives, { ...baseArchives[0], id: 'a9' }] })
    vm.filterBySubject({ id: 'c2', label: 'Physics' })
    await flushPromises()
    vm.handleUploadSuccess({
      archive: { ...baseArchives[0], id: 'a9' },
      course: { id: 'c2', name: 'Physics', category: 'freshman' },
      course_created: false,
    })
    await flushPromises()
    expect(vm.archives.length).toBe(baseArchives.length + 1)

    // A course missing from the menu is added even when this upload did not create it
    vm.handleUploadSuccess({
      archive: { ...baseArchives[0], id: 'a8' },
      course: { id: 'c11', name: 'Made Elsewhere', category: 'senior' },
      course_created: false,
    })
    expect(vm.coursesList.senior).toEqual([{ id: 'c11', name: 'Made Elsewhere' }])
    wrapper.unmount()
  })

  it('opens the preview with the link from the list while it is fresh', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    const vm = wrapper.vm
    const now = Date.now()
    const clock = vi.spyOn(Date, 'now').mockReturnValue(now)

    getCourseArchivesMock.mockReset()
    getCourseArchivesMock.mockResolvedValue({
      data: [{ ...baseArchives[0], preview_url: 'https://files/list-a1.pdf' }],
    })
    vm.filterBySubject({ id: 'c1', label: 'Calculus I' })
    await flushPromises()
    const item = vm.archives[0]

    // No request for a link
    getArchivePreviewUrlMock.mockClear()
    await vm.previewArchive(item)
    expect(getArchivePreviewUrlMock).not.toHaveBeenCalled()
    expect(vm.selectedArchive.previewUrl).toBe('https://files/list-a1.pdf')
    expect(vm.previewLoading).toBe(false)

    // If it fails to load (e.g. expired while the computer slept), a new link is fetched once
    vm.handlePreviewError()
    // The same failure reported again while the new link is on its way
    vm.handlePreviewError()
    await flushPromises()
    expect(getArchivePreviewUrlMock).toHaveBeenCalledTimes(1)
    expect(vm.selectedArchive.previewUrl).toBe('https://example.com/preview.pdf')
    expect(vm.previewError).toBe(false)
    vm.handlePreviewError()
    expect(vm.previewError).toBe(true)
    expect(getArchivePreviewUrlMock).toHaveBeenCalledTimes(1)
    vm.closePreview()

    // Once the list is 50 minutes old its links are not used any more
    clock.mockReturnValue(now + 50 * 60 * 1000)
    await vm.previewArchive(item)
    await flushPromises()
    expect(getArchivePreviewUrlMock).toHaveBeenCalledTimes(2)
    expect(vm.selectedArchive.previewUrl).toBe('https://example.com/preview.pdf')
    clock.mockRestore()
    wrapper.unmount()
  })

  it('shows the last list received for a course at once and replaces it when the new one arrives', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    const vm = wrapper.vm
    const now = Date.now()
    const clock = vi.spyOn(Date, 'now').mockReturnValue(now)

    // Received 40 minutes ago
    const receivedAt = now - 40 * 60 * 1000
    peekCourseArchivesMock.mockReturnValue({
      data: [{ ...baseArchives[0], preview_url: 'https://files/cached-a1.pdf' }],
      receivedAt,
    })
    let resolveList
    getCourseArchivesMock.mockReset()
    getCourseArchivesMock.mockImplementationOnce(
      () => new Promise((resolve) => (resolveList = resolve))
    )
    vm.filterBySubject({ id: 'c1', label: 'Calculus I' })
    await flushPromises()

    expect(peekCourseArchivesMock).toHaveBeenCalledWith('c1')
    expect(vm.loading).toBe(false)
    expect(vm.archives.map((item) => item.id)).toEqual([baseArchives[0].id])
    // Its links age from when the server sent them, not from now
    expect(vm.archives[0].listPreviewAt).toBe(receivedAt)
    clock.mockReturnValue(now + 10 * 60 * 1000 + 1)
    expect(vm.freshListPreviewUrl(vm.archives[0])).toBe('')
    clock.mockReturnValue(now)

    const answeredAt = now - 1000
    resolveList({
      data: baseArchives.map((archive) => ({ ...archive, preview_url: 'https://files/new.pdf' })),
      receivedAt: answeredAt,
    })
    await flushPromises()
    expect(vm.archives.length).toBe(baseArchives.length)
    expect(vm.archives[0].listPreviewAt).toBe(answeredAt)
    clock.mockRestore()
    wrapper.unmount()
  })

  it('loads a saved course together with the course list', async () => {
    localStorage.setItem('selected-subject', JSON.stringify({ label: 'Calculus I', id: 'c1' }))
    let resolveCourses
    listCoursesMock.mockImplementationOnce(
      () => new Promise((resolve) => (resolveCourses = resolve))
    )
    getCourseArchivesMock.mockReset()
    getCourseArchivesMock.mockResolvedValue({ data: baseArchives })

    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()

    // Both requests are out before the course list answers
    expect(getCourseArchivesMock).toHaveBeenCalledWith('c1')
    expect(wrapper.vm.selectedSubject).toBeNull()

    resolveCourses({ data: sampleCourses })
    await flushPromises()

    expect(getCourseArchivesMock).toHaveBeenCalledTimes(1)
    expect(wrapper.vm.selectedSubject).toBe('Calculus I')
    expect(wrapper.vm.archives.map((a) => a.id)).toEqual(['a1', 'a2'])
    expect(wrapper.vm.loading).toBe(false)
    wrapper.unmount()
  })

  describe('mobile course drawer', () => {
    const drawerStates = []
    const DrawerStub = {
      props: ['visible'],
      created() {
        drawerStates.push(this.visible)
      },
      template: slotDivTemplate,
    }
    // The layout follows the desktop media query; answer it from the test's window width
    const originalMatchMedia = window.matchMedia
    beforeEach(() => {
      window.matchMedia = vi.fn((query) => ({
        matches: query === '(min-width: 768px)' && window.innerWidth >= 768,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }))
    })
    afterEach(() => {
      window.matchMedia = originalMatchMedia
    })

    const mountWithSidebar = (sidebarVisible, stubs = {}) =>
      mount(ArchiveView, {
        global: {
          provide: {
            toast: { add: toastAddMock },
            confirm: { require: confirmRequireMock },
            sidebarVisible,
          },
          stubs: { ...componentStubs, ...stubs },
        },
      })

    it('is added closed, with the group of the saved course open', async () => {
      window.innerWidth = 390
      drawerStates.length = 0
      localStorage.setItem('selected-subject', JSON.stringify({ label: 'Calculus I', id: 'c1' }))
      const PanelMenu = { props: ['model', 'expandedKeys'], template: '<div />' }
      const wrapper = mountWithSidebar(ref(true), { Drawer: DrawerStub, PanelMenu })
      await flushPromises()

      // Added open and closed right away, it would leave its dim layer on the page
      expect(drawerStates).toEqual([false])
      const menu = wrapper.findComponent(DrawerStub).findComponent(PanelMenu)
      const group = menu.props('model').find((item) => menu.props('expandedKeys')[item.key])
      expect(group.items.map((item) => item.label)).toContain('Calculus I')
      wrapper.unmount()
    })

    it('offers editing and deleting in the menu of a card, by what the user may do', async () => {
      window.innerWidth = 390
      localStorage.setItem('selected-subject', JSON.stringify({ label: 'Calculus I', id: 'c1' }))
      const toggle = vi.fn()
      const Menu = { props: ['model'], methods: { toggle }, template: '<div />' }
      const wrapper = mountWithSidebar(ref(true), { Menu })
      await flushPromises()

      const offered = async (isAdmin, archive) => {
        wrapper.vm.isAdmin = isAdmin
        wrapper.vm.openCardMenu({}, archive)
        await wrapper.vm.$nextTick()
        const { model } = wrapper.findComponent(Menu).props()
        return model.filter((item) => item.visible)
      }
      const own = { id: 'a1', name: 'Final', isMine: true }
      expect((await offered(true, own)).map((item) => item.label)).toEqual(['編輯', '刪除'])
      const items = await offered(false, own)
      expect(items.map((item) => item.label)).toEqual(['刪除'])
      expect(toggle).toHaveBeenCalledTimes(2)

      items[0].command()
      expect(confirmRequireMock).toHaveBeenCalled()
      wrapper.unmount()
    })

    it('stays closed on a phone when a saved course is shown', async () => {
      window.innerWidth = 390
      localStorage.setItem('selected-subject', JSON.stringify({ label: 'Calculus I', id: 'c1' }))
      const sidebarVisible = ref(true)
      const wrapper = mountWithSidebar(sidebarVisible)
      await flushPromises()

      expect(wrapper.vm.selectedSubject).toBe('Calculus I')
      expect(sidebarVisible.value).toBe(false)
      wrapper.unmount()
    })

    it('opens on a phone when there is no saved course or it is gone', async () => {
      window.innerWidth = 390
      const sidebarVisible = ref(true)
      let wrapper = mountWithSidebar(sidebarVisible)
      await flushPromises()
      expect(sidebarVisible.value).toBe(true)
      wrapper.unmount()

      localStorage.setItem('selected-subject', JSON.stringify({ label: 'Removed', id: 'gone' }))
      wrapper = mountWithSidebar(sidebarVisible)
      await flushPromises()
      expect(wrapper.vm.selectedSubject).toBeNull()
      expect(sidebarVisible.value).toBe(true)
      wrapper.unmount()
    })

    it('leaves the desktop sidebar open with a saved course', async () => {
      localStorage.setItem('selected-subject', JSON.stringify({ label: 'Calculus I', id: 'c1' }))
      const sidebarVisible = ref(true)
      const wrapper = mountWithSidebar(sidebarVisible)
      await flushPromises()
      expect(sidebarVisible.value).toBe(true)
      wrapper.unmount()
    })

    it('closes when the screen becomes narrow and is back when it is wide again', async () => {
      const updates = []
      const query = '(min-width: 768px)'
      const { matchMedia } = window
      window.matchMedia = vi.fn((asked) => ({
        ...matchMedia(asked),
        addEventListener: (_type, update) => asked === query && updates.push(update),
      }))
      const resize = async (width) => {
        window.innerWidth = width
        updates.forEach((update) => update())
        await nextTick()
      }
      const sidebarVisible = ref(true)
      const wrapper = mountWithSidebar(sidebarVisible)
      await flushPromises()
      await resize(744)
      expect(sidebarVisible.value).toBe(false)
      await resize(1133)
      expect(sidebarVisible.value).toBe(true)

      // Closed by the user, it stays closed
      sidebarVisible.value = false
      await resize(744)
      await resize(1133)
      expect(sidebarVisible.value).toBe(false)

      // The next visit starts as if nothing had been closed
      sidebarVisible.value = true
      await resize(744)
      wrapper.unmount()
      expect(sidebarVisible.value).toBe(true)
    })
  })

  describe('batch download and shared links', () => {
    const mountView = (sidebarVisible = ref(true)) =>
      mount(ArchiveView, {
        global: {
          provide: { confirm: { require: confirmRequireMock }, sidebarVisible },
          stubs: componentStubs,
        },
      })

    beforeEach(() => {
      downloadAsZipMock.mockReset().mockResolvedValue([])
      getArchiveDownloadLinksMock.mockReset().mockImplementation(async (_course, ids) => ({
        data: ids.map((id) => ({ id, url: `https://files/${id}` })),
      }))
    })

    it('packs the ticked archives and counts them', async () => {
      const wrapper = mountView()
      await flushPromises()
      wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()

      wrapper.vm.startPicking()
      // 全選 follows the filters and keeps what was ticked before
      wrapper.vm.filters.year = '2022'
      await nextTick()
      wrapper.vm.toggleAllPicked()
      expect([...wrapper.vm.pickedIds]).toEqual(['a2'])
      wrapper.vm.filters.year = null
      await nextTick()
      expect(wrapper.vm.allPicked).toBe(false)
      wrapper.vm.toggleAllPicked()
      expect(wrapper.vm.pickedIds.size).toBe(2)
      expect(wrapper.vm.allPicked).toBe(true)

      await wrapper.vm.downloadPicked()
      expect(getArchiveDownloadLinksMock).toHaveBeenCalledWith('c1', ['a1', 'a2'])
      expect(downloadAsZipMock).toHaveBeenCalledWith(
        [
          {
            archiveId: 'a1',
            url: 'https://files/a1',
            name: '2023_Calculus I_Prof. Chen_Midterm.pdf',
          },
          {
            archiveId: 'a2',
            url: 'https://files/a2',
            name: '2022_Calculus I_Prof. Wang_Final.pdf',
          },
        ],
        'Calculus I_考古題.zip',
        expect.anything()
      )
      expect(wrapper.vm.archives.map((archive) => archive.downloadCount)).toEqual([4, 2])
      expect(wrapper.vm.picking).toBe(false)
      expect(wrapper.vm.zipping).toBe(false)
      wrapper.unmount()
    })

    it('ticks only the exams of the open years with 全選', async () => {
      const exams = [2023, 2022, 2021, 2020].map((year) => ({
        ...baseArchives[0],
        id: `a${year}`,
        academic_year: year,
      }))
      getCourseArchivesMock.mockReset()
      getCourseArchivesMock.mockResolvedValue({ data: exams })
      const wrapper = mountView()
      await flushPromises()
      const { vm } = wrapper
      vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()

      vm.startPicking()
      vm.toggleAllPicked()
      expect([...vm.pickedIds]).toEqual(['a2023', 'a2022', 'a2021'])
      expect(vm.allPicked).toBe(true)

      // Another year is opened: 全選 adds it
      vm.expandedPanels = ['2023', '2022', '2021', '2020']
      expect(vm.allPicked).toBe(false)
      vm.toggleAllPicked()
      expect(vm.pickedIds.size).toBe(4)

      // What is ticked stays ticked when its year is closed
      vm.expandedPanels = ['2023']
      vm.toggleAllPicked()
      expect([...vm.pickedIds]).toEqual(['a2022', 'a2021', 'a2020'])
      wrapper.unmount()
    })

    it('says so when some or all archives cannot be downloaded', async () => {
      const wrapper = mountView()
      await flushPromises()
      wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()

      wrapper.vm.startPicking()
      wrapper.vm.toggleAllPicked()
      downloadAsZipMock.mockImplementationOnce(async (files) => files)
      await wrapper.vm.downloadPicked()
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ severity: 'error', summary: '下載失敗' })
      )
      // Still ticked, to try again
      expect(wrapper.vm.pickedIds.size).toBe(2)

      downloadAsZipMock.mockImplementationOnce(async (files) => files.slice(1))
      await wrapper.vm.downloadPicked()
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({
          severity: 'warn',
          detail: '已下載 1 份考古題，另外 1 份無法下載',
        })
      )
      wrapper.unmount()
    })

    it('adds the attachments in a folder of their own', async () => {
      getArchiveDownloadLinksMock.mockImplementation(async (_course, ids) => ({
        data: ids.map((id) => ({
          id,
          url: `https://files/${id}`,
          attachments: id === 'a1' ? [{ name: 'q1.c', url: 'https://files/q1' }] : [],
        })),
      }))
      const wrapper = mountView()
      await flushPromises()
      wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()

      wrapper.vm.startPicking()
      wrapper.vm.toggleAllPicked()
      // The PDF of one exam and the attachment of the other
      downloadAsZipMock.mockImplementationOnce(async (files) => files.slice(1))
      await wrapper.vm.downloadPicked()
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({
          detail: '已下載 1 份考古題，其中 1 份的附件不完整，另外 1 份無法下載',
        })
      )

      wrapper.vm.startPicking()
      wrapper.vm.toggleAllPicked()
      downloadAsZipMock.mockImplementationOnce(async (files) => [files[1]])
      await wrapper.vm.downloadPicked()
      const [files] = downloadAsZipMock.mock.calls.at(-1)
      expect(files).toHaveLength(3)
      expect(files[1]).toEqual({
        archiveId: 'a1',
        url: 'https://files/q1',
        name: 'q1.c',
        folder: '2023_Calculus I_Prof. Chen_Midterm_附件',
      })
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ detail: '已下載 2 份考古題，其中 1 份的附件不完整' })
      )
      wrapper.unmount()
    })

    it('packs an exam together with its attachments', async () => {
      const links = async (_course, ids) => ({
        data: ids.map((id) => ({
          id,
          url: `https://files/${id}`,
          attachments: [{ name: 'q1.c', url: 'https://files/q1' }],
        })),
      })
      getArchiveDownloadLinksMock.mockImplementation(links)
      getArchiveDownloadUrlMock.mockClear()
      const wrapper = mountView()
      await flushPromises()
      wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()
      const archive = wrapper.vm.archives.find((item) => item.id === 'a1')
      archive.attachments = [{ id: 1, name: 'q1.c', size: 10 }]
      const count = archive.downloadCount

      await wrapper.vm.downloadArchive(archive)
      const name = '2023_Calculus I_Prof. Chen_Midterm'
      expect(getArchiveDownloadLinksMock).toHaveBeenCalledWith('c1', ['a1'])
      expect(downloadAsZipMock).toHaveBeenLastCalledWith(
        [
          { archiveId: 'a1', url: 'https://files/a1', name: `${name}.pdf` },
          { archiveId: 'a1', url: 'https://files/q1', name: 'q1.c', folder: `${name}_附件` },
        ],
        `${name}.zip`
      )
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ severity: 'success', detail: `已下載 ${name}.zip` })
      )
      const downloadCount = () => wrapper.vm.archives.find((item) => item.id === 'a1').downloadCount
      expect(downloadCount()).toBe(count + 1)

      // The preview holds only the PDF, so it packs them too
      wrapper.vm.selectedArchive = { ...archive }
      const getPdfBytes = vi.fn()
      const onComplete = vi.fn()
      downloadAsZipMock.mockImplementationOnce(async (files) => files.slice(1))
      await wrapper.vm.handlePreviewDownload(onComplete, getPdfBytes)
      expect(getPdfBytes).not.toHaveBeenCalled()
      expect(onComplete).toHaveBeenCalled()
      expect(downloadCount()).toBe(count + 2)
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ severity: 'warn', detail: '有 1 個檔案無法下載' })
      )

      downloadAsZipMock.mockImplementationOnce(async (files) => files)
      await wrapper.vm.downloadArchive(archive)
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ severity: 'error', summary: '下載失敗' })
      )
      expect(getArchiveDownloadUrlMock).not.toHaveBeenCalled()
      wrapper.unmount()
    })

    it('cancels a running download when another course is opened', async () => {
      const wrapper = mountView()
      await flushPromises()
      wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()

      wrapper.vm.startPicking()
      wrapper.vm.togglePicked('a1')
      downloadAsZipMock.mockImplementationOnce(
        (_files, _name, { signal }) =>
          new Promise((_resolve, reject) => {
            signal.addEventListener('abort', () => reject(signal.reason))
          })
      )
      const download = wrapper.vm.downloadPicked()
      await flushPromises()
      expect(wrapper.vm.zipping).toBe(true)
      toastAddMock.mockClear()
      wrapper.vm.filterBySubject({ label: 'Linear Algebra', id: 'c2' })
      await download
      expect(wrapper.vm.zipping).toBe(false)
      expect(wrapper.vm.picking).toBe(false)
      expect(toastAddMock).not.toHaveBeenCalled()
      wrapper.unmount()
    })

    it('opens the exam of a shared link once', async () => {
      const shared = JSON.stringify({ courseId: 'c2', archiveId: 'a2' })
      sessionStorage.setItem('shared-archive', shared)
      const wrapper = mountView()
      await flushPromises()
      expect(wrapper.vm.selectedSubject).toBe('Linear Algebra')
      expect(wrapper.vm.showPreview).toBe(true)
      expect(wrapper.vm.selectedArchive.id).toBe('a2')
      expect(sessionStorage.getItem('shared-archive')).toBeNull()
      wrapper.unmount()
    })

    it('opens the latest three years of each course', async () => {
      const inYears = (...years) =>
        years.map((year) => ({ ...baseArchives[0], id: `a${year}`, academic_year: year }))
      const wrapper = mountView()
      await flushPromises()
      const { vm } = wrapper
      getCourseArchivesMock.mockReset()
      const open = async (id, ...years) => {
        getCourseArchivesMock.mockResolvedValueOnce({ data: inYears(...years) })
        vm.filterBySubject({ label: id, id })
        await flushPromises()
        return vm.expandedPanels
      }
      expect(await open('c1', 2023, 2021, 2020, 2019)).toEqual(['2023', '2021', '2020'])
      expect(await open('c2', 2025, 2024, 2023, 2022)).toEqual(['2025', '2024', '2023'])
      expect(await open('c3', 2018, 2017)).toEqual(['2018', '2017'])
      wrapper.unmount()
    })

    it('keeps the years open that were open when an exam is edited or deleted', async () => {
      const exams = [2023, 2022, 2021, 2020, 2019].map((year) => ({
        ...baseArchives[0],
        id: `a${year}`,
        academic_year: year,
      }))
      getCourseArchivesMock.mockReset()
      getCourseArchivesMock.mockResolvedValue({ data: exams })
      const wrapper = mountView()
      await flushPromises()
      const { vm } = wrapper
      vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()
      vm.expandedPanels = ['2019', '2020']

      vm.refreshAfterEdit({
        ...exams[4],
        name: 'Renamed',
        course: { id: 'c1', name: 'Calculus I', category: 'freshman' },
        course_created: false,
      })
      await flushPromises()
      expect(vm.archives.at(-1).name).toBe('Renamed')
      expect(vm.expandedPanels).toEqual(['2019', '2020'])

      await vm.deleteArchive(vm.archives.at(-1), 'c1')
      await flushPromises()
      expect(vm.expandedPanels).toEqual(['2020'])
      wrapper.unmount()
    })

    it('closes the open exam when the notification of another one is clicked', async () => {
      listCoursesMock.mockResolvedValue({
        data: { ...sampleCourses, junior: [{ id: 7, name: 'Physics' }] },
      })
      const wrapper = mountView()
      await flushPromises()
      const { vm } = wrapper
      vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      await flushPromises()
      await vm.previewArchive(vm.archives[0])
      vm.confirmDelete(vm.archives[0])
      let answer
      getCourseArchivesMock.mockReset()
      getCourseArchivesMock.mockReturnValue(new Promise((resolve) => (answer = resolve)))

      keepSharedArchive({ course: '7', archive: '70' })
      await flushPromises()
      // The course is open already, and the exam of the previous one must not be in it
      expect(vm.selectedCourse).toBe(7)
      expect(vm.selectedArchive).toBeNull()
      expect(vm.showPreview).toBe(false)

      // A question that was still open is about the exam it was asked for
      await confirmRequireMock.mock.calls.at(-1)[0].accept()
      expect(deleteArchiveMock).toHaveBeenLastCalledWith('c1', baseArchives[0].id)

      answer({ data: [{ ...baseArchives[0], id: 70 }] })
      await flushPromises()
      expect(vm.selectedArchive.id).toBe(70)
      expect(vm.showPreview).toBe(true)
      wrapper.unmount()
    })

    it('opens an exam whose notification is clicked while the page is open', async () => {
      listCoursesMock.mockResolvedValue({
        data: { ...sampleCourses, junior: [{ id: 7, name: 'Physics' }] },
      })
      const wrapper = mountView()
      await flushPromises()
      const { vm } = wrapper
      vm.filters.year = '1999'
      vm.showFavorites()
      getCourseArchivesMock.mockReset()
      getCourseArchivesMock.mockResolvedValue({ data: [{ ...baseArchives[0], id: 70 }] })

      keepSharedArchive({ course: '7', archive: '70' })
      await flushPromises()

      expect(vm.selectedSubject).toBe('Physics')
      expect(vm.showingFavorites).toBe(false)
      expect(vm.filters.year).toBeNull()
      expect(vm.showPreview).toBe(true)
      expect(vm.selectedArchive.id).toBe(70)
      expect(sessionStorage.getItem('shared-archive')).toBeNull()
      wrapper.unmount()
    })

    describe('course subscription', () => {
      const button = (wrapper) => wrapper.find('[aria-pressed]')

      async function openCourse(pushState) {
        pushServiceMock.getState.mockResolvedValue({
          data: { public_key: 'key', preferences: null, courses: [], ...pushState },
        })
        const wrapper = mountView()
        await flushPromises()
        wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
        await flushPromises()
        return wrapper
      }

      it('subscribes, turns notifications on, and unsubscribes', async () => {
        requestPushPermissionMock.mockResolvedValue('granted')
        const wrapper = await openCourse()
        expect(button(wrapper).attributes('label')).toBe('訂閱')

        await button(wrapper).trigger('click')
        await flushPromises()
        expect(pushServiceMock.subscribeCourse).toHaveBeenCalledWith('c1')
        expect(pushServiceMock.saveDevice).toHaveBeenCalledWith(pushSubscriptionMock.toJSON(), {
          announcement: true,
          course_exam: true,
          report_result: true,
        })
        expect(button(wrapper).attributes('label')).toBe('已訂閱')
        expect(toastAddMock).not.toHaveBeenCalled()

        await button(wrapper).trigger('click')
        await flushPromises()
        expect(pushServiceMock.unsubscribeCourse).toHaveBeenCalledWith('c1')
        expect(button(wrapper).attributes('label')).toBe('訂閱')
        // Only asked for by the first click
        expect(requestPushPermissionMock).toHaveBeenCalledTimes(1)
        wrapper.unmount()
      })

      it('does not ask on a device that has notifications', async () => {
        const wrapper = await openCourse({ preferences: { announcement: true } })
        await button(wrapper).trigger('click')
        await flushPromises()
        expect(pushServiceMock.subscribeCourse).toHaveBeenCalledWith('c1')
        expect(requestPushPermissionMock).not.toHaveBeenCalled()
        wrapper.unmount()
      })

      it.each(['denied', 'default', 'unsupported'])(
        'stays subscribed and says so when the permission is %s',
        async (permission) => {
          requestPushPermissionMock.mockResolvedValue(permission)
          const wrapper = await openCourse()
          await button(wrapper).trigger('click')
          await flushPromises()
          expect(button(wrapper).attributes('label')).toBe('已訂閱')
          expect(pushServiceMock.saveDevice).not.toHaveBeenCalled()
          expect(toastAddMock).toHaveBeenCalledWith(
            expect.objectContaining({ detail: expect.stringContaining('通知設定') })
          )
          wrapper.unmount()
        }
      )

      it('stays as it was when the server cannot be reached', async () => {
        requestPushPermissionMock.mockResolvedValue('granted')
        pushServiceMock.subscribeCourse.mockRejectedValueOnce(new Error('offline'))
        const wrapper = await openCourse()
        await button(wrapper).trigger('click')
        await flushPromises()
        expect(button(wrapper).attributes('label')).toBe('訂閱')
        expect(pushServiceMock.saveDevice).not.toHaveBeenCalled()
        expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ summary: '訂閱失敗' }))
        wrapper.unmount()
      })

      it('is not offered while push notifications are disabled', async () => {
        const wrapper = await openCourse({ public_key: null })
        expect(button(wrapper).exists()).toBe(false)
        wrapper.unmount()
      })
    })

    it('says so when the shared exam is gone', async () => {
      for (const shared of [
        { courseId: 'c2', archiveId: 'gone' },
        { courseId: 'gone', archiveId: 'a2' },
      ]) {
        sessionStorage.setItem('shared-archive', JSON.stringify(shared))
        toastAddMock.mockClear()
        const wrapper = mountView()
        await flushPromises()
        expect(wrapper.vm.showPreview).toBe(false)
        expect(toastAddMock).toHaveBeenCalledWith(
          expect.objectContaining({ summary: '找不到考古題' })
        )
        wrapper.unmount()
      }
    })
  })

  it('keeps the saved course when the courses cannot be loaded', async () => {
    const saved = JSON.stringify({ label: 'Calculus I', id: 'c1' })
    localStorage.setItem('selected-subject', saved)
    sessionStorage.setItem('shared-archive', JSON.stringify({ courseId: 'c2', archiveId: 'a2' }))
    listCoursesMock.mockReset()
    listCoursesMock.mockRejectedValue(new Error('offline'))
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})

    const wrapper = mount(ArchiveView, {
      global: {
        provide: { confirm: { require: confirmRequireMock }, sidebarVisible: ref(true) },
        stubs: componentStubs,
      },
    })
    await flushPromises()

    expect(localStorage.getItem('selected-subject')).toBe(saved)
    // Not that the exam is gone as well, which nobody knows
    expect(toastAddMock.mock.calls.map(([toast]) => toast.summary)).toEqual(['載入失敗'])
    consoleErrorSpy.mockRestore()
    wrapper.unmount()
  })

  it('drops a saved course that no longer exists', async () => {
    localStorage.setItem('selected-subject', JSON.stringify({ label: 'Removed', id: 'gone' }))
    getCourseArchivesMock.mockReset()
    getCourseArchivesMock.mockRejectedValue(new Error('not found'))

    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()

    expect(wrapper.vm.selectedSubject).toBeNull()
    expect(wrapper.vm.archives).toEqual([])
    expect(localStorage.getItem('selected-subject')).toBeNull()
    expect(toastAddMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('ignores stale course responses and keeps download details fixed', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    const vm = wrapper.vm

    // Course A answers after course B was already picked
    let resolveSlowA
    getCourseArchivesMock.mockReset()
    getCourseArchivesMock
      .mockImplementationOnce(() => new Promise((resolve) => (resolveSlowA = resolve)))
      .mockResolvedValueOnce({ data: [baseArchives[1]] })
    vm.filterBySubject({ id: 'cA', label: 'Course A' })
    vm.filterBySubject({ id: 'cB', label: 'Course B' })
    await flushPromises()
    resolveSlowA({ data: [baseArchives[0]] })
    await flushPromises()
    expect(vm.archives.map((a) => a.id)).toEqual(['a2'])
    expect(vm.loading).toBe(false)

    // Closing the preview while its download is in flight still saves the right file
    let resolveUrl
    getArchiveDownloadUrlMock.mockImplementationOnce(
      () => new Promise((resolve) => (resolveUrl = resolve))
    )
    vm.selectedArchive = { id: 'a2', year: '2022', professor: 'Prof. Wang', name: 'Final' }
    const done = vi.fn()
    const pending = vm.handlePreviewDownload(done)
    vm.closePreview()
    resolveUrl({ data: { url: 'https://example.com/a2.pdf' } })
    await pending
    await flushPromises()

    expect(done).toHaveBeenCalled()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({
        summary: '開始下載',
        detail: '正在下載 2022_Course B_Prof. Wang_Final.pdf',
      })
    )

    // Saving the loaded preview keeps the name of the course it was opened in
    toastAddMock.mockClear()
    let resolveBytes
    vm.selectedArchive = { id: 'a2', year: '2022', professor: 'Prof. Wang', name: 'Final' }
    const pendingSave = vm.handlePreviewDownload(
      vi.fn(),
      () => new Promise((resolve) => (resolveBytes = resolve))
    )
    vm.closePreview()
    vm.selectedSubject = 'Another Course'
    resolveBytes(new Uint8Array([1]))
    await pendingSave
    expect(clickedLinks.at(-1).download).toBe('2022_Course B_Prof. Wang_Final.pdf')
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ summary: '下載成功' }))
    vm.selectedSubject = 'Course B'

    // A failed preview link still leaves a working 下載 button
    toastAddMock.mockClear()
    getArchivePreviewUrlMock.mockRejectedValueOnce(new Error('preview down'))
    await vm.previewArchive({ id: 'a2', year: '2022', professor: 'Prof. Wang', name: 'Final' })
    expect(vm.previewError).toBe(true)
    const afterFailure = vi.fn()
    await vm.handlePreviewDownload(afterFailure)
    expect(afterFailure).toHaveBeenCalled()
    expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ summary: '開始下載' }))

    // Without an archive the button still stops spinning
    vm.closePreview()
    const noArchive = vi.fn()
    await vm.handlePreviewDownload(noArchive)
    expect(noArchive).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('stops describing itself for issue reports once it is left', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    expect(getIssueContext()?.page).toBe('archive')

    wrapper.unmount()
    expect(getIssueContext()).toBeNull()
  })

  it('shows renamed courses even when the number of courses stays the same', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    expect(wrapper.vm.coursesList.freshman.map((c) => c.name)).toEqual([
      'Calculus I',
      'Linear Algebra',
    ])

    listCoursesMock.mockResolvedValueOnce({
      data: {
        ...sampleCourses,
        freshman: [
          { id: 'c1', name: 'Calculus (I)' },
          { id: 'c2', name: 'Linear Algebra' },
        ],
      },
    })
    await wrapper.vm.fetchCourses()

    expect(wrapper.vm.coursesList.freshman.map((c) => c.name)).toEqual([
      'Calculus (I)',
      'Linear Algebra',
    ])
    wrapper.unmount()
  })

  it('handles error and unauthorized branches gracefully', async () => {
    const sidebarInjected = ref(true)

    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: sidebarInjected,
        },
        stubs: componentStubs,
      },
    })

    await flushPromises()

    toastAddMock.mockClear()
    listCoursesMock.mockReset()
    listCoursesMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await wrapper.vm.fetchCourses()
    expect(toastAddMock).not.toHaveBeenCalled()

    toastAddMock.mockClear()
    listCoursesMock.mockRejectedValueOnce(new Error('fail'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.fetchCourses()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '無法載入課程資料' })
    )

    listCoursesMock.mockReset()
    listCoursesMock.mockResolvedValue({ data: sampleCourses })

    wrapper.vm.selectedCourse = 'c1'
    wrapper.vm.selectedSubject = 'Calculus I'

    toastAddMock.mockClear()
    getCourseArchivesMock.mockReset()
    getCourseArchivesMock.mockRejectedValueOnce(new Error('archives'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.fetchArchives()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '無法載入考古題資料' })
    )

    toastAddMock.mockClear()
    getArchiveDownloadUrlMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await wrapper.vm.downloadArchive(baseArchives[0])
    expect(toastAddMock).not.toHaveBeenCalled()
    expect(wrapper.vm.downloadingId).toBeNull()

    toastAddMock.mockClear()
    getArchiveDownloadUrlMock.mockRejectedValueOnce(new Error('download'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.downloadArchive(baseArchives[0])
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '無法取得下載連結' })
    )

    toastAddMock.mockClear()
    getArchivePreviewUrlMock.mockRejectedValueOnce(new Error('preview'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.previewArchive(baseArchives[0])
    expect(wrapper.vm.previewError).toBe(true)
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '無法取得預覽連結' })
    )

    toastAddMock.mockClear()
    deleteArchiveMock.mockRejectedValueOnce(new Error('delete'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    await wrapper.vm.deleteArchive({ ...baseArchives[0], year: '2023' })
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '發生錯誤，請稍後再試' })
    )

    toastAddMock.mockClear()
    getArchiveDownloadUrlMock.mockRejectedValueOnce(new Error('preview-download'))
    isUnauthorizedErrorMock.mockReturnValueOnce(false)
    wrapper.vm.selectedArchive = { ...baseArchives[0] }
    wrapper.vm.selectedCourse = 'c1'
    wrapper.vm.selectedSubject = 'Calculus I'
    await wrapper.vm.handlePreviewDownload(() => {})
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '無法取得下載連結' })
    )

    wrapper.unmount()
  })

  it('says so when the open exam was moved or deleted before it is downloaded', async () => {
    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: ref(true),
        },
        stubs: componentStubs,
      },
    })
    await flushPromises()
    const { vm } = wrapper
    vm.selectedCourse = 'c1'
    vm.selectedSubject = 'Calculus I'
    const failed = { summary: '下載失敗', detail: '這份考古題可能已被移動或刪除' }

    const attachments = [{ id: 1, name: 'data.zip', size: 1 }]
    getArchiveDownloadLinksMock.mockResolvedValueOnce({ data: [] })
    vm.selectedArchive = { ...baseArchives[0], attachments }
    await vm.handlePreviewDownload(() => {}, vi.fn())
    expect(toastAddMock).toHaveBeenLastCalledWith(expect.objectContaining(failed))

    toastAddMock.mockClear()
    getArchiveDownloadUrlMock.mockRejectedValueOnce({
      response: { status: 404, data: { detail: 'Archive not found' } },
    })
    vm.selectedArchive = { ...baseArchives[0] }
    await vm.handlePreviewDownload(() => {})
    expect(toastAddMock).toHaveBeenLastCalledWith(expect.objectContaining(failed))
    wrapper.unmount()
  })

  it('builds the menu of the phone drawer', async () => {
    const sidebarInjected = ref(true)

    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: sidebarInjected,
        },
        stubs: componentStubs,
      },
    })

    await flushPromises()

    const vm = wrapper.vm

    const mobileMenu = vm.mobileMenuItems
    expect(Array.isArray(mobileMenu)).toBe(true)

    wrapper.unmount()
  })

  it('covers remaining utility branches', async () => {
    const sidebarInjected = ref(true)

    const wrapper = mount(ArchiveView, {
      global: {
        provide: {
          toast: { add: toastAddMock },
          confirm: { require: confirmRequireMock },
          sidebarVisible: sidebarInjected,
        },
        stubs: componentStubs,
      },
    })

    await flushPromises()

    // Unauthorized preview download branch
    wrapper.vm.selectedCourse = 'c1'
    wrapper.vm.selectedSubject = 'Calculus I'
    wrapper.vm.selectedArchive = { id: 'a1', year: '2023', professor: 'Prof', name: 'Midterm' }
    getArchiveDownloadUrlMock.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    const onComplete = vi.fn()
    await wrapper.vm.handlePreviewDownload(onComplete)
    expect(onComplete).toHaveBeenCalled()
    expect(toastAddMock).not.toHaveBeenCalled()

    // Only admins or the uploader (told by the API, never by uploader id) can delete
    wrapper.vm.isAdmin = false
    expect(wrapper.vm.canDeleteArchive({ isMine: true })).toBe(true)
    expect(wrapper.vm.canDeleteArchive({ isMine: false })).toBe(false)
    wrapper.vm.isAdmin = true
    expect(wrapper.vm.canDeleteArchive({ isMine: false })).toBe(true)

    // Mobile menu command toggles sidebar
    const menu = wrapper.vm.mobileMenuItems
    expect(menu.length).toBeGreaterThan(0)
    const firstCourse = menu[0].items?.[0]
    if (firstCourse?.command) {
      sidebarInjected.value = true
      firstCourse.command()
      expect(sidebarInjected.value).toBe(false)
    }

    wrapper.unmount()
  })

  describe('search', () => {
    const found = {
      id: 'a2',
      name: 'Final',
      academic_year: 2022,
      archive_type: 'final',
      professor: 'Prof. Wang',
      course_id: 'c1',
      course_name: 'Calculus I',
    }

    const mountView = async () => {
      const wrapper = mount(ArchiveView, {
        global: {
          provide: {
            toast: { add: toastAddMock },
            confirm: { require: confirmRequireMock },
            sidebarVisible: ref(true),
          },
          stubs: componentStubs,
        },
      })
      await flushPromises()
      return wrapper
    }

    const search = async (wrapper, query) => {
      wrapper.vm.searchQuery = query
      await nextTick()
      vi.advanceTimersByTime(300)
      await flushPromises()
    }

    it('lists matching courses and exams, and the courses of those exams', async () => {
      const wrapper = await mountView()
      searchArchivesMock.mockResolvedValueOnce({ data: { items: [found], has_more: false } })
      await search(wrapper, ' wang 2022 ')

      expect(searchArchivesMock).toHaveBeenLastCalledWith('wang 2022', expect.anything())
      expect(wrapper.vm.foundArchives).toEqual([found])
      expect(wrapper.vm.foundCourses).toEqual([{ id: 'c1', label: 'Calculus I' }])

      // Words of a course name may be in any order, and full-width letters are the same
      await search(wrapper, 'ａlgebra linear')
      expect(wrapper.vm.foundCourses).toEqual([{ id: 'c2', label: 'Linear Algebra' }])

      await search(wrapper, '  ')
      expect(wrapper.vm.foundArchives).toEqual([])
      expect(wrapper.vm.searchingArchives).toBe(false)
      wrapper.unmount()
    })

    it('ignores the answer to an older search', async () => {
      const wrapper = await mountView()
      let answerFirst
      searchArchivesMock.mockReturnValueOnce(new Promise((resolve) => (answerFirst = resolve)))
      await search(wrapper, 'wang')
      searchArchivesMock.mockResolvedValueOnce({ data: { items: [], has_more: false } })
      await search(wrapper, 'wang 2030')
      answerFirst({ data: { items: [found], has_more: false } })
      await flushPromises()

      expect(wrapper.vm.foundArchives).toEqual([])
      wrapper.unmount()
    })

    it('says so when the search fails', async () => {
      const wrapper = await mountView()
      searchArchivesMock.mockRejectedValueOnce(new Error('offline'))
      await search(wrapper, 'wang')
      expect(toastAddMock).toHaveBeenCalledWith(expect.objectContaining({ summary: '搜尋失敗' }))
      expect(wrapper.vm.searchingArchives).toBe(false)
      wrapper.unmount()
    })

    it('opens the course and the preview of an exam', async () => {
      const wrapper = await mountView()
      wrapper.vm.filters.year = '2023'
      await wrapper.vm.openFoundArchive(found)
      await flushPromises()

      expect(wrapper.vm.selectedSubject).toBe('Calculus I')
      expect(wrapper.vm.filters.year).toBeNull()
      expect(wrapper.vm.showPreview).toBe(true)
      expect(wrapper.vm.selectedArchive.id).toBe('a2')

      wrapper.vm.showPreview = false
      await wrapper.vm.openFoundArchive({ ...found, id: 'gone' })
      expect(wrapper.vm.showPreview).toBe(false)
      expect(toastAddMock).toHaveBeenCalledWith(
        expect.objectContaining({ summary: '找不到考古題' })
      )
      wrapper.unmount()
    })
  })

  describe('favorites and recently viewed', () => {
    const exam = {
      id: 'a2',
      name: 'Final',
      academic_year: '2022',
      archive_type: 'final',
      professor: 'Prof. Wang',
      course_id: 'c1',
      course_name: 'Calculus I',
    }

    const mountView = () =>
      mount(ArchiveView, {
        global: {
          provide: {
            toast: { add: toastAddMock },
            confirm: { require: confirmRequireMock },
            sidebarVisible: ref(true),
          },
          stubs: componentStubs,
        },
      })

    it('does not wait for the lists to show the courses', async () => {
      getMyArchivesMock.mockReturnValue(new Promise(() => {}))
      const wrapper = mountView()
      await flushPromises()
      expect(getMyArchivesMock).toHaveBeenCalledTimes(1)
      expect(wrapper.vm.coursesList).toEqual(sampleCourses)
      expect(wrapper.vm.loading).toBe(false)
      wrapper.unmount()
    })

    it('records a preview that opens with the link of the list', async () => {
      getCourseArchivesMock.mockReset()
      getCourseArchivesMock.mockResolvedValue({
        data: baseArchives.map((item) => ({ ...item, preview_url: 'https://files/a.pdf' })),
      })
      recordViewMock.mockReturnValue(new Promise(() => {}))
      const wrapper = mountView()
      await flushPromises()
      await wrapper.vm.openFoundArchive(exam)
      await flushPromises()

      expect(wrapper.vm.showPreview).toBe(true)
      expect(wrapper.vm.selectedArchive.previewUrl).toBe('https://files/a.pdf')
      expect(getArchivePreviewUrlMock).not.toHaveBeenCalled()
      expect(recordViewMock.mock.calls).toEqual([['a2']])
      expect(useMyArchives().state.recent).toEqual([exam])

      // A new link for the same preview is not another preview
      wrapper.vm.handlePreviewError()
      await flushPromises()
      expect(getArchivePreviewUrlMock).toHaveBeenCalledTimes(1)
      expect(recordViewMock).toHaveBeenCalledTimes(1)
      wrapper.unmount()
    })

    it('changes the star at once and reports when that fails', async () => {
      const wrapper = mountView()
      await flushPromises()
      await wrapper.vm.openFoundArchive(exam)
      await flushPromises()

      const limit = '最多只能收藏 500 份考古題'
      addFavoriteMock.mockRejectedValueOnce({ response: { status: 409, data: { detail: limit } } })
      wrapper.vm.togglePreviewFavorite()
      expect(wrapper.vm.isFavorite('a2')).toBe(true)
      await flushPromises()
      expect(wrapper.vm.isFavorite('a2')).toBe(false)
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ severity: 'error', summary: '收藏失敗', detail: limit })
      )

      addFavoriteMock.mockResolvedValueOnce({ data: { items: [exam], ids: ['a2'] } })
      wrapper.vm.togglePreviewFavorite()
      await flushPromises()
      expect(addFavoriteMock).toHaveBeenLastCalledWith('a2')
      expect(useMyArchives().state.favorites).toEqual({ items: [exam], ids: ['a2'] })
      wrapper.unmount()
    })

    it('says so when a course has no exams, but not when its list failed to load', async () => {
      const wrapper = mountView()
      await flushPromises()
      getCourseArchivesMock.mockReset().mockRejectedValue(new Error('offline'))
      await wrapper.vm.filterBySubject({ label: 'Empty', id: 'c9' })
      expect(wrapper.get('.archive-list').text()).not.toContain('考古題')

      getCourseArchivesMock.mockResolvedValue({ data: [], receivedAt: Date.now() })
      await wrapper.vm.filterBySubject({ label: 'Empty', id: 'c8' })
      expect(wrapper.get('.archive-list').text()).toContain('這門課還沒有考古題')
    })

    it('shows all favorites in place of the course until one is opened', async () => {
      const wrapper = mountView()
      await flushPromises()
      await wrapper.vm.filterBySubject({ label: 'Calculus I', id: 'c1' })
      expect(wrapper.find('.subject-header').exists()).toBe(true)

      wrapper.vm.filters.professor = 'Nobody'
      await nextTick()
      expect(wrapper.get('.archive-list').text()).toContain('沒有符合條件的考古題')

      wrapper.vm.showFavorites()
      await nextTick()
      expect(wrapper.find('.subject-header').exists()).toBe(false)
      expect(wrapper.find('.archive-list').exists()).toBe(false)

      // Downloads from the exam's own course
      wrapper.vm.downloadFavorite(exam)
      await flushPromises()
      expect(getArchiveDownloadUrlMock).toHaveBeenLastCalledWith('c1', 'a2')
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ detail: '正在下載 2022_Calculus I_Prof. Wang_Final.pdf' })
      )

      await wrapper.vm.openFoundArchive(exam)
      await flushPromises()
      expect(wrapper.find('.subject-header').exists()).toBe(true)
      expect(wrapper.vm.showPreview).toBe(true)
      wrapper.unmount()
    })

    it('keeps what was opened while the courses were still loading', async () => {
      localStorage.setItem('selected-subject', JSON.stringify({ label: 'Calculus I', id: 'c1' }))
      let answerCourses
      listCoursesMock.mockReturnValueOnce(new Promise((resolve) => (answerCourses = resolve)))
      const wrapper = mountView()
      await flushPromises()
      wrapper.vm.showFavorites()
      answerCourses({ data: sampleCourses })
      await flushPromises()
      expect(wrapper.vm.showingFavorites).toBe(true)
      expect(wrapper.vm.selectedSubject).toBeNull()
      wrapper.unmount()
    })
  })
})
