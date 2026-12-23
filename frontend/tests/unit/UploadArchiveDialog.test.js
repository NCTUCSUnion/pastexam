import { describe, it, expect, vi, beforeEach, afterEach, beforeAll } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const courseServiceMock = vi.hoisted(() => ({
  getCourseArchives: vi.fn(),
  // Like the real service when nothing is cached: ask for the course's archives
  getCourseProfessors: vi.fn(async (courseId) => {
    const { data } = await courseServiceMock.getCourseArchives(courseId)
    return [...new Set(data.map((archive) => archive.professor).filter(Boolean))].sort()
  }),
}))

const archiveServiceMock = vi.hoisted(() => ({
  uploadArchive: vi.fn(),
  getProcessingStatus: vi.fn(),
  uploadAttachment: vi.fn(),
  findSameFile: vi.fn(async () => ({ data: null })),
  getArchivePreviewUrl: vi.fn(),
}))

const trackEventMock = vi.hoisted(() => vi.fn())
const toastAddMock = vi.hoisted(() => vi.fn())
const isUnauthorizedErrorMock = vi.hoisted(() => vi.fn(() => false))

let originalURL
let consoleErrorSpy
let UploadArchiveDialog

const ensureDomMatrix = vi.hoisted(() => () => {
  if (typeof globalThis.DOMMatrix === 'undefined') {
    class DOMMatrixPolyfill {
      constructor() {
        this.a = 1
        this.b = 0
        this.c = 0
        this.d = 1
        this.e = 0
        this.f = 0
      }
      multiplySelf() {
        return this
      }
      translateSelf() {
        return this
      }
      scaleSelf() {
        return this
      }
      rotateSelf() {
        return this
      }
    }
    globalThis.DOMMatrix = DOMMatrixPolyfill
    globalThis.DOMMatrixReadOnly = DOMMatrixPolyfill
  }
})

const pdfLoadMock = vi.hoisted(() =>
  vi.fn(async () => ({
    setTitle: vi.fn(),
    setAuthor: vi.fn(),
    setSubject: vi.fn(),
    setKeywords: vi.fn(),
    setProducer: vi.fn(),
    setCreator: vi.fn(),
    setCreationDate: vi.fn(),
    setModificationDate: vi.fn(),
    save: vi.fn(async () => new Uint8Array([1, 2, 3])),
  }))
)

vi.mock('@/api', () => ({
  courseService: courseServiceMock,
  archiveService: archiveServiceMock,
}))

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({
    add: toastAddMock,
  }),
}))

vi.mock('pdf-lib', () => ({
  PDFDocument: {
    load: pdfLoadMock,
  },
}))

vi.mock('@/utils/analytics', () => ({
  trackEvent: trackEventMock,
  EVENTS: {
    PREVIEW_ARCHIVE: 'preview-archive',
  },
}))

vi.mock('@/utils/http', () => ({
  isUnauthorizedError: isUnauthorizedErrorMock,
}))

const sampleCourses = {
  freshman: [
    { id: 'c1', name: 'Calculus I' },
    { id: 'c2', name: 'Physics' },
  ],
  sophomore: [],
  junior: [],
  senior: [],
  graduate: [],
  interdisciplinary: [],
  general: [],
}

const stubComponent = { template: '<div><slot /></div>' }

const componentStubs = {
  Dialog: stubComponent,
  Stepper: stubComponent,
  StepList: stubComponent,
  StepPanel: stubComponent,
  StepPanels: stubComponent,
  Step: stubComponent,
  Button: stubComponent,
  Select: stubComponent,
  AutoComplete: stubComponent,
  DatePicker: stubComponent,
  InputText: stubComponent,
  Checkbox: stubComponent,
  FileUpload: stubComponent,
  Divider: stubComponent,
  PdfPreviewModal: stubComponent,
  ProgressSpinner: stubComponent,
}

function mountDialog() {
  return mount(UploadArchiveDialog, {
    props: {
      modelValue: true,
      coursesList: sampleCourses,
    },
    global: {
      stubs: componentStubs,
    },
  })
}

const uploadResult = {
  success: true,
  archive: { id: 'a9', name: 'Final', is_mine: true, download_count: 0, file_size: 4096 },
  course: { id: 'c1', name: 'Calculus', category: 'freshman' },
  course_created: false,
}

describe('UploadArchiveDialog', () => {
  beforeAll(async () => {
    ensureDomMatrix()
    UploadArchiveDialog = (await import('@/components/UploadArchiveDialog.vue')).default
  })

  beforeEach(() => {
    trackEventMock.mockReset()
    toastAddMock.mockReset()
    archiveServiceMock.uploadArchive.mockResolvedValue({ data: uploadResult })
    archiveServiceMock.getProcessingStatus.mockResolvedValue({
      data: { step: 'done', file_size: 1024 },
    })
    courseServiceMock.getCourseArchives.mockResolvedValue({
      data: [{ professor: 'Prof. Lin' }, { professor: 'Prof. Chen' }, { professor: 'Prof. Lin' }],
    })
    isUnauthorizedErrorMock.mockReturnValue(false)
    pdfLoadMock.mockClear()
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    originalURL = globalThis.URL
    globalThis.URL = {
      createObjectURL: vi.fn(() => 'blob:url'),
      revokeObjectURL: vi.fn(),
    }
  })

  afterEach(() => {
    if (consoleErrorSpy) {
      consoleErrorSpy.mockRestore()
    }
    globalThis.URL = originalURL
  })

  it('validates and uploads archive successfully', async () => {
    const wrapper = mountDialog()
    const vm = wrapper.vm

    vm.form.category = 'freshman'
    vm.form.subject = 'Calculus I'
    vm.form.professor = 'Prof. Lin'
    vm.form.filename = 'midterm1'
    vm.form.type = 'midterm'
    vm.form.academicYear = new Date('2023-01-01')

    vm.validateFilename()
    expect(vm.isFilenameValid).toBe(true)

    vm.searchSubject({ query: 'calc' })
    expect(vm.availableSubjects.length).toBe(1)

    vm.onSubjectSelect({ value: { name: 'Calculus I', code: 'c1' } })
    expect(vm.form.subjectId).toBe('c1')

    await vm.fetchProfessorsForSubject('c1')
    expect(courseServiceMock.getCourseArchives).toHaveBeenCalledWith('c1')

    vm.searchProfessor({ query: '' })
    expect(vm.availableProfessors.length).toBe(2)

    vm.searchProfessor({ query: 'lin' })
    expect(vm.availableProfessors.length).toBe(1)

    const fakeFile = {
      name: 'midterm.pdf',
      size: 2048,
      arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)),
    }

    vm.form.file = fakeFile

    vm.previewUploadFile()
    expect(vm.showUploadPreview).toBe(true)
    expect(trackEventMock).toHaveBeenCalledWith('preview-archive', expect.any(Object))

    await vm.handleUpload()
    await flushPromises()

    expect(pdfLoadMock).toHaveBeenCalled()
    expect(archiveServiceMock.uploadArchive).toHaveBeenCalled()
    expect(vm.progress).toEqual({ step: 'done', sizeBefore: 4096, sizeAfter: 1024 })
    // The page adds the new archive from the response instead of reloading
    expect(wrapper.emitted('upload-success')).toEqual([[uploadResult]])

    wrapper.unmount()
  })

  it('sums up the entries before uploading and jumps back to the step to change', async () => {
    const activate = vi.fn()
    const wrapper = mount(UploadArchiveDialog, {
      props: { modelValue: true, coursesList: sampleCourses },
      global: {
        stubs: {
          ...componentStubs,
          Button: { props: ['label'], template: '<button>{{ label }}</button>' },
          StepPanel: {
            setup: () => ({ activate }),
            template: '<div><slot :activateCallback="activate" /></div>',
          },
        },
      },
    })
    // Another category empties the course, another course the professor
    for (const [field, value] of [
      ['category', 'freshman'],
      ['subject', 'Calculus I'],
    ]) {
      wrapper.vm.form[field] = value
      await flushPromises()
    }
    Object.assign(wrapper.vm.form, {
      professor: 'Prof. Lin',
      filename: 'midterm1',
      type: 'midterm',
      academicYear: new Date(2023, 0, 1),
      hasAnswers: true,
      file: { name: 'scan.pdf', size: 2 * 1024 * 1024 },
    })
    await flushPromises()

    const parts = wrapper.findAll('.upload-summary section')
    const values = (part) => part.findAll('dd').map((field) => field.text())
    expect(values(parts[0])).toEqual(['大一課程', 'Calculus I', 'Prof. Lin'])
    expect(values(parts[1])).toEqual(['2023', '期中考', 'midterm1', '是'])
    expect(parts[2].text()).toContain('scan.pdf')
    expect(parts[2].text()).toContain('2 MB')

    for (const part of parts) await part.get('button').trigger('click')
    expect(activate.mock.calls).toEqual([['1'], ['2'], ['3']])
    wrapper.unmount()
  })

  it('tells when the site already has the file, and still uploads it', async () => {
    const same = {
      id: 7,
      name: 'midterm',
      academic_year: 2024,
      archive_type: 'midterm',
      professor: 'Prof. Chen',
      course_id: 3,
      course_name: 'Physics',
    }
    const pdf = (text) => new File([text], 'exam.pdf', { type: 'application/pdf' })
    archiveServiceMock.findSameFile.mockResolvedValueOnce({ data: same })
    const wrapper = mountDialog()
    const { vm } = wrapper

    vm.form.file = pdf('abc')
    await vi.waitFor(() => expect(vm.sameFile).toEqual(same))
    const hash = 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
    expect(archiveServiceMock.findSameFile).toHaveBeenLastCalledWith(hash)
    expect(wrapper.text().replace(/\s+/g, ' ')).toContain('已有相同的檔案：Physics 2024 期中考')

    archiveServiceMock.getArchivePreviewUrl.mockResolvedValueOnce({ data: { url: 'https://x/a' } })
    await vm.previewSameFile()
    expect(archiveServiceMock.getArchivePreviewUrl).toHaveBeenCalledWith(3, 7)
    expect(vm.showUploadPreview).toBe(true)
    expect(vm.uploadPreviewUrl).toBe('https://x/a')
    expect(vm.uploadPreviewDetails.courseName).toBe('Physics')
    vm.closeUploadPreview()

    vm.form.academicYear = new Date('2023-01-01')
    await vm.handleUpload()
    const formData = archiveServiceMock.uploadArchive.mock.calls.at(-1)[0]
    expect(formData.get('original_sha256')).toBe(hash)

    // Another file clears the notice; a failed check leaves none
    archiveServiceMock.findSameFile.mockRejectedValueOnce(new Error('offline'))
    vm.form.file = pdf('other')
    await flushPromises()
    expect(vm.sameFile).toBeNull()
    wrapper.unmount()
  })

  it('covers helper utilities, watchers, and error branches', async () => {
    const wrapper = mountDialog()
    const vm = wrapper.vm

    expect(vm.getCategoryName('freshman')).toBe('大一課程')
    expect(vm.getCategoryName('unknown')).toBe('unknown')
    expect(vm.getArchiveTypeName('final')).toBe('期末考')
    expect(vm.formatFileSize(0)).toBe('0 Bytes')
    expect(vm.formatFileSize(2048)).toContain('KB')

    courseServiceMock.getCourseArchives.mockRejectedValueOnce(new Error('fetch error'))
    await vm.fetchProfessorsForSubject('c1')
    expect(vm.uploadFormProfessors).toEqual([])
    courseServiceMock.getCourseArchives.mockResolvedValue({ data: [] })

    vm.uploadFormProfessors = [
      { name: 'Prof. Lin', code: 'Prof. Lin' },
      { name: 'Prof. Chen', code: 'Prof. Chen' },
    ]
    vm.searchProfessor({ query: 'lin' })
    expect(vm.availableProfessors).toEqual([expect.objectContaining({ name: 'Prof. Lin' })])

    vm.onProfessorSelect({ value: 'Prof. Hsu' })
    expect(vm.form.professor).toBeNull()

    vm.onProfessorSelect({ value: { name: 'Prof. Hsu' } })
    expect(vm.form.professor).toBe('Prof. Hsu')

    vm.handleUploadPreviewError()
    expect(vm.uploadPreviewError).toBe(true)

    const clearSpy = vi.fn()
    vm.fileUpload = { clear: clearSpy }
    const file = {
      name: 'calc.pdf',
      size: 100,
      arrayBuffer: () => Promise.resolve(new ArrayBuffer(4)),
    }
    vm.onFileSelect({ files: [file] })
    await flushPromises()
    expect(clearSpy).toHaveBeenCalled()
    expect(vm.form.file).toEqual(file)

    vm.form.category = 'freshman'
    await flushPromises()
    expect(vm.form.subject).toBeNull()

    vm.form.subject = 'Calculus I'
    vm.form.subjectId = 'c1'
    await flushPromises()
    vm.form.subject = null
    await flushPromises()
    expect(vm.uploadFormProfessors).toEqual([])

    vm.fileUpload = { clear: vi.fn() }
    await wrapper.setProps({ modelValue: false })
    await flushPromises()
    expect(vm.form.category).toBeNull()
    expect(vm.uploadStep).toBe('1')

    wrapper.unmount()
  })

  it('starts every step at the top', async () => {
    const wrapper = mount(UploadArchiveDialog, {
      props: { modelValue: true, coursesList: sampleCourses },
      global: {
        stubs: {
          ...componentStubs,
          Dialog: { template: '<div><div class="p-dialog-content"><slot /></div></div>' },
        },
      },
    })
    const content = wrapper.get('.p-dialog-content').element
    wrapper.vm.uploadStep = '3'
    await flushPromises()

    // Scrolled down a long list of attachments
    content.scrollTop = 400
    wrapper.vm.goToStep(1)
    await flushPromises()
    expect(content.scrollTop).toBe(0)
    wrapper.unmount()
  })

  it('stops the upload and keeps the form when it is cancelled', async () => {
    const wrapper = mount(UploadArchiveDialog, {
      props: { modelValue: true, coursesList: sampleCourses },
      global: {
        stubs: {
          ...componentStubs,
          Dialog: { template: '<div><slot /><slot name="footer" /></div>' },
          Button: { props: ['label'], template: '<button>{{ label }}</button>' },
        },
      },
    })
    const vm = wrapper.vm
    const file = { name: 'a.pdf', size: 9, arrayBuffer: async () => new ArrayBuffer(8) }
    Object.assign(vm.form, { academicYear: new Date('2024-01-01'), file, attachments: [] })
    archiveServiceMock.uploadArchive.mockImplementationOnce(
      (_data, onProgress, signal) =>
        new Promise((_resolve, reject) => {
          onProgress(100)
          signal.addEventListener('abort', () => reject(new Error('canceled')))
        })
    )
    vm.uploadStep = '4'
    const upload = vm.handleUpload()
    await flushPromises()
    const cancel = wrapper.findAll('button').find((button) => button.text() === '取消上傳')
    await cancel.trigger('click')
    await upload

    expect(vm.progress).toBeNull()
    expect(vm.uploadStep).toBe('4')
    expect(vm.form.file).toEqual(file)
    expect(toastAddMock).not.toHaveBeenCalled()
    expect(wrapper.emitted('upload-success')).toBeUndefined()
    wrapper.unmount()
  })

  it('uploads the exam only when every attachment is fine', async () => {
    const wrapper = mountDialog()
    const vm = wrapper.vm
    archiveServiceMock.uploadArchive.mockResolvedValue({
      data: { archive: { id: 7, file_size: 10 }, course: { id: 'c1' } },
    })
    archiveServiceMock.getProcessingStatus.mockResolvedValue({ data: { step: 'done' } })
    archiveServiceMock.uploadAttachment
      .mockResolvedValueOnce({ data: { id: 1, name: 'q1.c', size: 5 } })
      .mockRejectedValueOnce({ response: { data: { detail: 'File contains malware' } } })
    Object.assign(vm.form, {
      category: 'freshman',
      academicYear: new Date('2024-01-01'),
      file: { name: 'midterm.pdf', size: 9, arrayBuffer: async () => new ArrayBuffer(8) },
      attachments: [
        { name: 'q1.c', size: 5 },
        { name: 'q2.c', size: 5 },
      ],
    })
    vm.uploadStep = '4'
    await vm.handleUpload()
    expect(archiveServiceMock.uploadArchive).not.toHaveBeenCalled()
    expect(vm.uploadStep).toBe('3')
    expect(vm.canGoOn).toBe(false)
    expect(vm.form.attachments[0]).toMatchObject({ name: 'q2.c', problem: '未通過安全性掃描' })

    vm.form.attachments = vm.form.attachments.slice(1)
    expect(vm.canGoOn).toBe(true)
    await vm.handleUpload()
    await flushPromises()
    // Not sent a second time
    expect(archiveServiceMock.uploadAttachment).toHaveBeenCalledTimes(2)
    const [sent] = archiveServiceMock.uploadArchive.mock.calls[0]
    expect(sent.get('attachment_ids')).toBe('[1]')
    expect(wrapper.emitted('upload-success')).toHaveLength(1)
    wrapper.unmount()
  })

  it('handles upload failures and unauthorized responses', async () => {
    const wrapper = mountDialog()
    const vm = wrapper.vm

    Object.assign(vm.form, {
      category: 'freshman',
      subject: 'Calculus I',
      subjectId: 'c1',
      professor: 'Prof. Lin',
      filename: 'midterm1',
      type: 'midterm',
      hasAnswers: true,
      academicYear: new Date('2024-01-01'),
    })

    const failingFile = {
      name: 'midterm.pdf',
      size: 1024,
      arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)),
    }
    vm.form.file = failingFile

    archiveServiceMock.uploadArchive.mockRejectedValueOnce(new Error('upload failed'))
    await vm.handleUpload()
    await flushPromises()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ severity: 'error', summary: '上傳失敗' })
    )

    toastAddMock.mockClear()
    vm.form.file = failingFile
    archiveServiceMock.uploadArchive.mockRejectedValueOnce({ response: { status: 429 } })
    await vm.handleUpload()
    await flushPromises()
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ summary: '上傳失敗', detail: '上傳次數已達上限，請稍後再試' })
    )

    toastAddMock.mockClear()
    archiveServiceMock.uploadArchive.mockRejectedValueOnce(new Error('unauthorized'))
    isUnauthorizedErrorMock.mockReturnValueOnce(true)
    await vm.handleUpload()
    await flushPromises()
    expect(toastAddMock).not.toHaveBeenCalled()
    expect(vm.uploading).toBe(false)

    wrapper.unmount()
  })

  it('manages preview lifecycle, validation, and clearing helpers', () => {
    const wrapper = mountDialog()
    const vm = wrapper.vm

    vm.form.filename = 'InvalidName'
    vm.validateFilename()
    expect(vm.isFilenameValid).toBe(false)

    vm.form.filename = 'validname1'
    vm.validateFilename()
    expect(vm.isFilenameValid).toBe(true)

    vm.form.category = null
    vm.searchSubject({ query: 'calc' })
    expect(vm.availableSubjects).toEqual([])

    vm.form.file = { name: 'archive.pdf', size: 512 }
    globalThis.URL.createObjectURL.mockImplementationOnce(() => {
      throw new Error('preview error')
    })
    vm.previewUploadFile()
    expect(vm.uploadPreviewError).toBe(true)
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ severity: 'error', summary: '預覽失敗' })
    )

    toastAddMock.mockClear()
    vm.form.file = { name: 'archive.pdf', size: 512 }
    vm.previewUploadFile()
    expect(vm.showUploadPreview).toBe(true)

    vm.closeUploadPreview()
    expect(globalThis.URL.revokeObjectURL).toHaveBeenCalled()
    expect(vm.showUploadPreview).toBe(false)

    const fileUploadClearSpy = vi.fn()
    vm.fileUpload = { clear: fileUploadClearSpy }
    vm.form.file = { name: 'tmp.pdf' }
    const removeSpy = vi.fn()
    vm.clearSelectedFile(removeSpy)
    expect(removeSpy).toHaveBeenCalledWith(0)
    expect(fileUploadClearSpy).toHaveBeenCalled()
    expect(vm.form.file).toBeNull()

    wrapper.unmount()
  })

  describe('professor suggestions', () => {
    it('loads professors only when a course is picked and drops them once the name is edited', async () => {
      const wrapper = mountDialog()
      const vm = wrapper.vm
      vm.form.category = 'freshman'
      await flushPromises()

      vm.onSubjectSelect({ value: { name: 'Calculus I', code: 'c1' } })
      await flushPromises()
      expect(courseServiceMock.getCourseArchives).toHaveBeenCalledTimes(1)
      expect(courseServiceMock.getCourseArchives).toHaveBeenCalledWith('c1')
      expect(vm.uploadFormProfessors.map((p) => p.name)).toEqual(['Prof. Chen', 'Prof. Lin'])

      vm.form.subject = 'Calculus II (new)'
      await flushPromises()
      expect(courseServiceMock.getCourseArchives).toHaveBeenCalledTimes(1)
      expect(vm.form.subjectId).toBeNull()
      expect(vm.uploadFormProfessors).toEqual([])

      wrapper.unmount()
    })

    it('keeps the professors of the course picked last when answers arrive out of order', async () => {
      const wrapper = mountDialog()
      const vm = wrapper.vm
      vm.form.category = 'freshman'
      await flushPromises()

      let resolveFirst
      courseServiceMock.getCourseArchives
        .mockImplementationOnce(() => new Promise((resolve) => (resolveFirst = resolve)))
        .mockResolvedValueOnce({ data: [{ professor: 'Prof. Second' }] })

      vm.onSubjectSelect({ value: { name: 'Calculus I', code: 'c1' } })
      vm.onSubjectSelect({ value: { name: 'Physics', code: 'p1' } })
      await flushPromises()
      resolveFirst({ data: [{ professor: 'Prof. First' }] })
      await flushPromises()

      expect(vm.form.subjectId).toBe('p1')
      expect(vm.uploadFormProfessors.map((p) => p.name)).toEqual(['Prof. Second'])

      wrapper.unmount()
    })
  })

  describe('file checks and upload errors', () => {
    const fillForm = async (vm, overrides = {}) => {
      // Changing the category clears the subject and changing the subject clears the
      // professor, so let those watchers run before filling the rest
      vm.form.category = 'freshman'
      await flushPromises()
      Object.assign(vm.form, { subject: '  Calculus I ', subjectId: 'c1' })
      await flushPromises()
      Object.assign(vm.form, {
        professor: ' Prof. Lin  ',
        filename: ' midterm1 ',
        type: 'midterm',
        hasAnswers: true,
        academicYear: new Date('2024-01-01'),
        file: { name: 'midterm.pdf', size: 1024, arrayBuffer: async () => new ArrayBuffer(8) },
        ...overrides,
      })
      await flushPromises()
    }

    it('explains why a picked file is rejected and keeps the previous one', async () => {
      const wrapper = mountDialog()
      const vm = wrapper.vm
      vm.fileUpload = { clear: vi.fn() }
      const previous = { name: 'ok.pdf', size: 10, type: 'application/pdf' }
      vm.form.file = previous

      const tooBig = { name: 'big.pdf', size: 12 * 1024 * 1024, type: 'application/pdf' }
      vm.onFileSelect({ originalEvent: { target: { files: [tooBig] } }, files: [] })
      await flushPromises()
      expect(toastAddMock).toHaveBeenCalledWith(
        expect.objectContaining({ severity: 'warn', detail: '檔案超過 10MB 上限' })
      )
      expect(vm.form.file).toEqual(previous)

      const docx = { name: 'notes.docx', size: 10, type: 'application/msword' }
      vm.onFileSelect({ originalEvent: { dataTransfer: { files: [docx] } }, files: [] })
      await flushPromises()
      expect(toastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ detail: '僅接受 PDF 檔案' })
      )
      expect(vm.form.file).toEqual(previous)

      wrapper.unmount()
    })

    it('trims names before uploading', async () => {
      const wrapper = mountDialog()
      const vm = wrapper.vm
      await fillForm(vm)

      await vm.handleUpload()
      await flushPromises()

      const formData = archiveServiceMock.uploadArchive.mock.calls.at(-1)[0]
      expect(formData.get('subject')).toBe('Calculus I')
      expect(formData.get('professor')).toBe('Prof. Lin')
      expect(formData.get('filename')).toBe('midterm1')
      wrapper.unmount()
    })

    it('tells the user how to handle an encrypted PDF', async () => {
      const wrapper = mountDialog()
      const vm = wrapper.vm
      await fillForm(vm)
      pdfLoadMock.mockRejectedValueOnce(
        new Error('Input document to `PDFDocument.load` is encrypted.')
      )

      await vm.handleUpload()
      await flushPromises()

      expect(archiveServiceMock.uploadArchive).not.toHaveBeenCalled()
      expect(toastAddMock).toHaveBeenCalledWith(
        expect.objectContaining({
          summary: '上傳失敗',
          detail: expect.stringContaining('密碼保護'),
        })
      )
      wrapper.unmount()
    })

    it.each([
      ['File is not a valid PDF', '檔案不是有效的 PDF'],
      ['PDF contains scripts or attachments', '含有程式碼或附件'],
    ])('shows the reason for a rejected upload: %s', async (detail, shown) => {
      const wrapper = mountDialog()
      const vm = wrapper.vm
      await fillForm(vm)
      archiveServiceMock.uploadArchive.mockClear()
      archiveServiceMock.uploadArchive.mockRejectedValueOnce({
        response: { status: 400, data: { detail } },
      })

      await vm.handleUpload()
      await flushPromises()

      expect(toastAddMock).toHaveBeenCalledWith(
        expect.objectContaining({ detail: expect.stringContaining(shown) })
      )
      wrapper.unmount()
    })
  })

  describe('progress', () => {
    const upload = async (vm) => {
      Object.assign(vm.form, {
        category: 'freshman',
        subject: 'Calculus I',
        professor: 'Prof. Lin',
        filename: 'midterm1',
        type: 'midterm',
        academicYear: new Date('2023-01-01'),
        file: {
          name: 'midterm.pdf',
          size: 2048,
          arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)),
        },
      })
      const done = vm.handleUpload()
      await flushPromises()
      return done
    }

    beforeEach(() => {
      vi.useFakeTimers()
      archiveServiceMock.getProcessingStatus.mockReset()
    })
    afterEach(() => vi.useRealTimers())

    it('shows the upload, then the scan', async () => {
      const wrapper = mountDialog()
      let report
      let finish
      archiveServiceMock.uploadArchive.mockImplementationOnce((_, onProgress) => {
        report = onProgress
        return new Promise((resolve) => (finish = resolve))
      })
      archiveServiceMock.getProcessingStatus.mockResolvedValue({ data: { step: 'done' } })
      const done = upload(wrapper.vm)
      await flushPromises()

      report(40)
      expect(wrapper.vm.progress).toEqual({ step: 'uploading', percent: 40 })
      report(100)
      expect(wrapper.vm.progress.step).toBe('checking')

      finish({ data: uploadResult })
      await done
      wrapper.unmount()
    })

    it('follows the server until it is done, also after a failed request', async () => {
      const wrapper = mountDialog()
      const status = archiveServiceMock.getProcessingStatus
      status
        .mockResolvedValueOnce({ data: { step: 'compressing', file_size: null } })
        .mockRejectedValueOnce(new Error('offline'))
        .mockResolvedValueOnce({ data: { step: 'reading_text', file_size: null } })
        .mockResolvedValueOnce({ data: { step: 'done', file_size: 1024 } })

      await upload(wrapper.vm)
      expect(status).toHaveBeenCalledWith('a9')
      expect(wrapper.vm.progress.step).toBe('compressing')
      await vi.advanceTimersByTimeAsync(1000)
      expect(wrapper.vm.progress.step).toBe('compressing')
      await vi.advanceTimersByTimeAsync(1000)
      expect(wrapper.vm.progress.step).toBe('reading_text')
      await vi.advanceTimersByTimeAsync(1000)
      expect(wrapper.vm.progress.step).toBe('done')
      await vi.advanceTimersByTimeAsync(5000)
      expect(status).toHaveBeenCalledTimes(4)
      wrapper.unmount()
    })

    it('stops asking when the dialog goes away', async () => {
      const wrapper = mountDialog()
      const status = archiveServiceMock.getProcessingStatus
      status.mockResolvedValue({ data: { step: 'waiting', file_size: null } })

      await upload(wrapper.vm)
      wrapper.unmount()
      await vi.advanceTimersByTimeAsync(5000)
      expect(status).toHaveBeenCalledTimes(1)
    })
  })
})
