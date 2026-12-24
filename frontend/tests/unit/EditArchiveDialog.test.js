import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'
import EditArchiveDialog from '@/components/EditArchiveDialog.vue'

const trackEventMock = vi.hoisted(() => vi.fn())
const isUnauthorizedErrorMock = vi.hoisted(() => vi.fn(() => false))
const updateArchiveMock = vi.hoisted(() => vi.fn())
const uploadAttachmentMock = vi.hoisted(() => vi.fn())
const toastAddMock = vi.hoisted(() => vi.fn())

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({ add: toastAddMock }),
}))

vi.mock('@/api', () => ({
  archiveService: {
    updateArchive: updateArchiveMock,
    uploadAttachment: uploadAttachmentMock,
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

const savedArchive = {
  id: 'a1',
  name: 'Midterm',
  course: { id: 'c2', name: 'Linear Algebra', category: 'freshman' },
  course_created: false,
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
    updateArchiveMock.mockResolvedValue({ data: savedArchive })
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

  it('saves the attachments with the details, or nothing when one is refused', async () => {
    const attachments = [
      { id: 1, name: 'q1.c', size: 5 },
      { id: 2, name: 'q2.c', size: 5 },
    ]
    const wrapper = mountDialog({ archive: { ...archive, attachments } })
    const { editForm } = wrapper.vm
    editForm.attachments = [attachments[1], { name: 'v.c', size: 5 }, { name: 'n.c', size: 5 }]
    uploadAttachmentMock
      .mockRejectedValueOnce({ response: { data: { detail: 'File contains malware' } } })
      .mockResolvedValueOnce({ data: { id: 3, name: 'n.c', size: 5 } })
    await wrapper.vm.handleEdit()
    expect(updateArchiveMock).not.toHaveBeenCalled()
    expect(editForm.attachments[0]).toMatchObject({ name: 'v.c', problem: '未通過安全性掃描' })

    editForm.attachments = editForm.attachments.slice(1)
    updateArchiveMock.mockResolvedValueOnce({ data: savedArchive })
    await wrapper.vm.handleEdit()
    expect(uploadAttachmentMock).toHaveBeenCalledTimes(2)
    expect(uploadAttachmentMock.mock.lastCall[3]).toMatchObject({ archive_id: 'a1' })
    expect(updateArchiveMock.mock.calls[0][2]).toMatchObject({
      attachment_ids: '[2,3]',
      known_attachment_ids: '[1,2]',
    })
  })

  it('leaves attachments alone that were not changed here', async () => {
    const wrapper = mountDialog({
      archive: { ...archive, attachments: [{ id: 1, name: 'q1.c', size: 5 }] },
    })
    wrapper.vm.editForm.name = 'Midterm 2'
    updateArchiveMock.mockResolvedValueOnce({ data: savedArchive })
    await wrapper.vm.handleEdit()
    const changes = updateArchiveMock.mock.calls[0][2]
    expect(changes.name).toBe('Midterm 2')
    expect(changes).not.toHaveProperty('attachment_ids')
    expect(changes).not.toHaveProperty('known_attachment_ids')
  })

  it('says so when another admin changed the attachments meanwhile', async () => {
    const wrapper = mountDialog()
    updateArchiveMock.mockRejectedValueOnce({ response: { status: 409 } })
    await wrapper.vm.handleEdit()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: '這份考古題的附件已被更改，請重新整理後再編輯' })
    )
  })

  it('saves the exam it was asked to, whatever the dialog shows by then', async () => {
    const wrapper = mountDialog()
    wrapper.vm.editForm.attachments = [{ name: 'n.c', size: 5 }]
    let finishUpload
    uploadAttachmentMock.mockReturnValueOnce(
      new Promise((resolve) => {
        finishUpload = resolve
      })
    )
    updateArchiveMock.mockResolvedValueOnce({ data: savedArchive })
    const saving = wrapper.vm.handleEdit()
    await nextTick()
    wrapper.vm.fillForm({ ...archive, id: 'a2', name: 'Final' })
    finishUpload({ data: { id: 3, name: 'n.c', size: 5 } })
    await saving
    expect(updateArchiveMock).toHaveBeenCalledWith(
      'c1',
      'a1',
      expect.objectContaining({ name: 'Midterm', attachment_ids: '[3]' })
    )
  })

  it('saves details and the transfer in one request', async () => {
    const refresh = vi.fn()
    const wrapper = mountDialog({ refresh })
    const vm = wrapper.vm

    // Picking a category clears the chosen course, so pick the course afterwards
    vm.editForm.shouldTransfer = true
    vm.editForm.targetCategory = 'freshman'
    await flushPromises()
    vm.editForm.targetCourseId = 'c2'
    await vm.handleEdit()
    expect(updateArchiveMock).toHaveBeenCalledTimes(1)
    expect(updateArchiveMock).toHaveBeenCalledWith(
      'c1',
      'a1',
      expect.objectContaining({ name: archive.name, target_course_id: 'c2' })
    )
    // The page updates its list from the saved archive instead of reloading it
    expect(refresh).toHaveBeenCalledWith(savedArchive)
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
    const changes = updateArchiveMock.mock.calls.at(-1)[2]
    expect(changes).toEqual(
      expect.objectContaining({
        target_course_name: 'New Course',
        target_course_category: 'freshman',
      })
    )
    expect(changes).not.toHaveProperty('target_course_id')
  })

  it('needs a name, a professor and a year', async () => {
    const { vm } = mountDialog()
    expect(vm.isComplete).toBe(true)
    for (const [field, empty] of [
      ['name', ' '],
      ['professor', ''],
      ['academicYear', null],
    ]) {
      const before = vm.editForm[field]
      vm.editForm[field] = empty
      expect(vm.isComplete).toBe(false)
      vm.editForm[field] = before
    }
  })

  it('does not claim a transfer without a target', async () => {
    const refresh = vi.fn()
    const wrapper = mountDialog({ refresh })
    const vm = wrapper.vm

    vm.editForm.shouldTransfer = true
    await flushPromises()
    expect(vm.hasTransferTarget).toBe(false)
    await vm.handleEdit()
    const changes = updateArchiveMock.mock.calls.at(-1)[2]
    expect(changes).not.toHaveProperty('target_course_id')
    expect(changes).not.toHaveProperty('target_course_name')
    expect(refresh).toHaveBeenCalledWith(savedArchive)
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

  it('saves to the course it was opened in, also after the page went to another one', async () => {
    const wrapper = mountDialog()
    await flushPromises()
    await wrapper.setProps({ courseId: 'c2' })
    await wrapper.vm.handleEdit()
    expect(updateArchiveMock.mock.calls.at(-1)[0]).toBe('c1')
    wrapper.unmount()
  })
})
