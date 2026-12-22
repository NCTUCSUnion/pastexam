import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'
import EditArchiveDialog from '@/components/EditArchiveDialog.vue'

const trackEventMock = vi.hoisted(() => vi.fn())
const isUnauthorizedErrorMock = vi.hoisted(() => vi.fn(() => false))
const updateArchiveMock = vi.hoisted(() => vi.fn())
const updateArchiveCourseMock = vi.hoisted(() => vi.fn())
const updateArchiveCourseByCategoryAndNameMock = vi.hoisted(() => vi.fn())
const toastAddMock = vi.hoisted(() => vi.fn())

vi.mock('@/api', () => ({
  archiveService: {
    updateArchive: updateArchiveMock,
    updateArchiveCourse: updateArchiveCourseMock,
    updateArchiveCourseByCategoryAndName: updateArchiveCourseByCategoryAndNameMock,
  },
}))

vi.mock('@/utils/analytics', () => ({
  trackEvent: trackEventMock,
  EVENTS: { EDIT_ARCHIVE: 'edit-archive' },
}))

vi.mock('@/utils/http', () => ({
  isUnauthorizedError: isUnauthorizedErrorMock,
}))

const coursesList = {
  freshman: [
    { id: 'c1', name: 'Calculus I' },
    { id: 'c2', name: 'Linear Algebra' },
  ],
  sophomore: [{ id: 'c3', name: 'Data Structures' }],
}

const archive = {
  id: 'a1',
  year: '2023',
  name: 'Midterm',
  type: 'midterm',
  professor: 'Prof. Chen',
  hasAnswers: true,
}

const slotDiv = { template: '<div><slot /></div>' }

const mountDialog = (props = {}) =>
  mount(EditArchiveDialog, {
    props: {
      visible: true,
      archive,
      courseId: 'c1',
      coursesList,
      categoryOptions: [{ name: '大一課程', value: 'freshman' }],
      professors: [
        { name: 'Prof. Chen', code: 'Prof. Chen' },
        { name: 'Prof. Wang', code: 'Prof. Wang' },
      ],
      ...props,
    },
    global: {
      provide: { toast: { add: toastAddMock } },
      stubs: {
        Dialog: slotDiv,
        InputText: slotDiv,
        AutoComplete: slotDiv,
        DatePicker: slotDiv,
        Select: slotDiv,
        Checkbox: slotDiv,
        Divider: slotDiv,
        Button: slotDiv,
      },
    },
  })

describe('EditArchiveDialog', () => {
  let consoleErrorSpy

  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    updateArchiveMock.mockResolvedValue()
    updateArchiveCourseMock.mockResolvedValue()
    updateArchiveCourseByCategoryAndNameMock.mockResolvedValue()
    isUnauthorizedErrorMock.mockReturnValue(false)
  })

  afterEach(() => {
    consoleErrorSpy.mockRestore()
    vi.clearAllMocks()
  })

  it('fills the form from the archive when opened', () => {
    const wrapper = mountDialog()
    expect(wrapper.vm.editForm).toEqual(
      expect.objectContaining({
        id: 'a1',
        name: 'Midterm',
        professor: 'Prof. Chen',
        type: 'midterm',
        hasAnswers: true,
        shouldTransfer: false,
      })
    )
    expect(wrapper.vm.editForm.academicYear.getFullYear()).toBe(2023)
    expect(wrapper.vm.availableEditProfessors).toHaveLength(2)
  })

  it('saves, transfers and refreshes before closing', async () => {
    const refresh = vi.fn(() => Promise.resolve())
    const wrapper = mountDialog({ refresh })
    const vm = wrapper.vm

    // Picking a category clears the chosen course, so pick the course afterwards
    vm.editForm.shouldTransfer = true
    vm.editForm.targetCategory = 'freshman'
    await flushPromises()
    vm.editForm.targetCourseId = 'c2'
    await vm.handleEdit()
    expect(updateArchiveMock).toHaveBeenCalledWith('c1', 'a1', expect.any(Object))
    expect(updateArchiveCourseMock).toHaveBeenCalledWith('c1', 'a1', 'c2')
    expect(refresh).toHaveBeenCalledWith({ transferred: true })
    expect(wrapper.emitted('update:visible')?.at(-1)).toEqual([false])
    expect(toastAddMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ detail: '考古題已更新並轉移到新課程' })
    )

    await wrapper.setProps({ visible: false })
    await wrapper.setProps({ visible: true })
    vm.editForm.shouldTransfer = true
    vm.editForm.targetCategory = 'freshman'
    await flushPromises()
    vm.editForm.targetCourse = 'New Course'
    vm.editForm.targetCourseId = null
    await vm.handleEdit()
    expect(updateArchiveCourseByCategoryAndNameMock).toHaveBeenCalledWith(
      'c1',
      'a1',
      'New Course',
      'freshman'
    )
  })

  it('does not claim a transfer without a target', async () => {
    const refresh = vi.fn()
    const wrapper = mountDialog({ refresh })
    const vm = wrapper.vm

    vm.editForm.shouldTransfer = true
    await flushPromises()
    expect(vm.hasTransferTarget).toBe(false)
    await vm.handleEdit()
    expect(updateArchiveCourseMock).not.toHaveBeenCalled()
    expect(refresh).toHaveBeenCalledWith({ transferred: false })
    expect(toastAddMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ detail: '考古題資訊已更新' })
    )
  })

  it('reports failed saves unless the session expired', async () => {
    const wrapper = mountDialog()
    updateArchiveMock.mockRejectedValueOnce(new Error('fail'))
    await wrapper.vm.handleEdit()
    expect(toastAddMock).toHaveBeenLastCalledWith(expect.objectContaining({ summary: '更新失敗' }))
    expect(wrapper.vm.editLoading).toBe(false)

    toastAddMock.mockClear()
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    updateArchiveMock.mockRejectedValueOnce(new Error('unauthorized'))
    await wrapper.vm.handleEdit()
    expect(toastAddMock).not.toHaveBeenCalled()
  })

  it('searches professors and target courses', async () => {
    const wrapper = mountDialog()
    const vm = wrapper.vm

    vm.searchEditProfessor({ query: 'chen' })
    expect(vm.availableEditProfessors).toEqual([expect.objectContaining({ name: 'Prof. Chen' })])

    vm.onEditProfessorSelect({ value: { name: 'Prof. Hsu' } })
    expect(vm.editForm.professor).toBe('Prof. Hsu')

    vm.editForm.targetCategory = 'freshman'
    await nextTick()

    // The current course is not a transfer target
    vm.searchTargetCourse({ query: '' })
    expect(vm.availableCoursesForTransfer.map((c) => c.id)).toEqual(['c2'])

    vm.searchTargetCourse({ query: 'linear' })
    expect(vm.availableCoursesForTransfer[0].label.toLowerCase()).toContain('linear')

    vm.onTargetCourseSelect({ value: { label: 'Linear Algebra', id: 'c2' } })
    expect(vm.editForm.targetCourseId).toBe('c2')

    vm.onTargetCourseSelect({ value: 'New Course' })
    expect(vm.editForm.targetCourse).toBe('New Course')
    expect(vm.editForm.targetCourseId).toBeNull()

    vm.editForm.targetCourse = 'Linear Algebra'
    await nextTick()
    expect(vm.editForm.targetCourseId).toBe('c2')

    vm.editForm.targetCourse = 'Brand New'
    await nextTick()
    expect(vm.editForm.targetCourseId).toBeNull()

    vm.closeDialog()
    expect(wrapper.emitted('update:visible')?.at(-1)).toEqual([false])
    expect(vm.editForm.id).toBeNull()
  })
})
