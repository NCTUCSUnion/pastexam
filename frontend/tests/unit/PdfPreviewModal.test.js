import { describe, it, expect, vi, beforeEach, afterEach, beforeAll } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick } from 'vue'

const unauthorizedCallbacks = vi.hoisted(() => [])
let consoleErrorSpy
let PdfPreviewModal
// One entry per document asked for: { url, load(numPages, bytes), fail(error), destroy }
const pdfTasks = vi.hoisted(() => [])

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

vi.mock('@/utils/useUnauthorizedEvent.js', () => ({
  useUnauthorizedEvent: (handler) => {
    unauthorizedCallbacks.push(handler)
  },
}))

vi.mock('pdfjs-dist', () => ({
  GlobalWorkerOptions: {},
  getDocument: ({ url }) => {
    const task = { url, destroy: vi.fn() }
    task.promise = new Promise((resolve, reject) => {
      task.load = (bytes = [1]) =>
        resolve({ numPages: 2, getData: async () => new Uint8Array(bytes) })
      task.fail = reject
    })
    pdfTasks.push(task)
    return task
  },
}))
vi.mock('@tato30/vue-pdf/minimal', () => ({
  VuePDF: { template: '<div class="vue-pdf"></div>' },
}))

const toastAddMock = vi.hoisted(() => vi.fn())
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAddMock }) }))

const stubComponent = { template: '<div><slot /></div>' }

describe('PdfPreviewModal', () => {
  beforeAll(async () => {
    ensureDomMatrix()
    PdfPreviewModal = (await import('@/components/PdfPreviewModal.vue')).default
  })

  beforeEach(() => {
    unauthorizedCallbacks.length = 0
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      }
    )
    pdfTasks.length = 0
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    consoleErrorSpy.mockRestore()
  })

  it('handles pdf events and download workflow', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: {
        visible: true,
        previewUrl: '',
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
          VuePdfEmbed: stubComponent,
        },
      },
    })

    const vm = wrapper.vm

    vm.handlePdfError(new Error('failed'))
    expect(vm.pdfError).toBe(true)
    expect(wrapper.emitted('error')).toBeTruthy()

    vm.handlePdfLoaded()
    expect(vm.pdfError).toBe(false)

    vm.onHide()
    expect(wrapper.emitted('hide')).toBeTruthy()

    vm.handleDownload()
    expect(vm.downloading).toBe(true)
    const downloadEmit = wrapper.emitted('download')
    expect(downloadEmit).toBeTruthy()
    const [complete, getPdfBytes] = downloadEmit[0]
    complete()
    expect(vm.downloading).toBe(false)
    // Nothing loaded yet: no bytes to save
    await expect(getPdfBytes()).resolves.toBeNull()
    // The loaded PDF is handed over instead of being downloaded again
    await wrapper.setProps({ previewUrl: 'https://example.com/a.pdf' })
    pdfTasks[0].load([1])
    await flushPromises()
    await expect(getPdfBytes()).resolves.toEqual(new Uint8Array([1]))
    // After an error there are none to save
    vm.handlePdfError(new Error('failed'))
    await expect(getPdfBytes()).resolves.toBeNull()

    unauthorizedCallbacks.forEach((cb) => cb())
    expect(wrapper.emitted('update:visible')).toBeTruthy()

    wrapper.unmount()
  })

  it('lists the attachments and asks for the one to download', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: { visible: true, previewUrl: '' },
      global: {
        stubs: {
          Dialog: { template: '<div><slot /><slot name="footer" /></div>' },
          ProgressSpinner: stubComponent,
          Popover: stubComponent,
          Button: { props: ['label'], template: '<button>{{ label }}</button>' },
        },
      },
    })
    expect(wrapper.text()).not.toContain('附件')

    const attachment = { id: 1, name: 'midterm.pka', size: 2048 }
    await wrapper.setProps({ attachments: [attachment] })
    expect(wrapper.text()).toContain('附件 (1)')
    expect(wrapper.text()).toContain('2 KB')
    await wrapper.find('[aria-label="下載 midterm.pka"]').trigger('click')
    expect(wrapper.emitted('download-attachment')).toEqual([[attachment]])
    wrapper.unmount()
  })

  it('handles loading lifecycle for pdf task', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: {
        visible: true,
        previewUrl: 'https://example.com/file.pdf',
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
        },
      },
    })

    expect(wrapper.vm.pdfLoading).toBe(true)
    pdfTasks[0].load()
    await flushPromises()
    expect(wrapper.vm.pdfLoading).toBe(false)
    expect(wrapper.vm.pdfError).toBe(false)
    expect(wrapper.vm.pages).toBe(2)

    // the next document fails to load
    await wrapper.setProps({ previewUrl: 'https://example.com/other.pdf' })
    expect(wrapper.vm.pdfLoading).toBe(true)
    pdfTasks[1].fail(new Error('load failed'))
    await flushPromises()
    expect(wrapper.vm.pdfError).toBe(true)
    expect(wrapper.emitted('error')).toBeTruthy()

    // clear url resets loading/error
    await wrapper.setProps({ previewUrl: '' })
    await nextTick()
    expect(wrapper.vm.pdfLoading).toBe(false)
    expect(wrapper.vm.pdfError).toBe(false)

    wrapper.unmount()
  })

  it('never shows or saves a document that belongs to another preview', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: { visible: true, previewUrl: 'https://example.com/a.pdf' },
      global: {
        stubs: { Dialog: stubComponent, ProgressSpinner: stubComponent, Button: stubComponent },
      },
    })
    wrapper.vm.handleDownload()
    const getPdfBytes = wrapper.emitted('download')[0][1]
    pdfTasks[0].load([1])
    await flushPromises()

    // The next preview waits for its link: the first PDF is gone, not offered under its name
    await wrapper.setProps({ previewUrl: '' })
    expect(pdfTasks[0].destroy).toHaveBeenCalled()
    await expect(getPdfBytes()).resolves.toBeNull()

    // A slow document that arrives after a newer one does not replace it
    await wrapper.setProps({ previewUrl: 'https://example.com/b.pdf' })
    await wrapper.setProps({ previewUrl: 'https://example.com/c.pdf' })
    pdfTasks[2].load([3])
    await flushPromises()
    pdfTasks[1].load([2])
    await flushPromises()
    await expect(getPdfBytes()).resolves.toEqual(new Uint8Array([3]))

    // Nor does its error
    await wrapper.setProps({ previewUrl: 'https://example.com/d.pdf' })
    await wrapper.setProps({ previewUrl: 'https://example.com/e.pdf' })
    pdfTasks[3].fail(new Error('destroyed'))
    await flushPromises()
    expect(wrapper.vm.pdfError).toBe(false)

    wrapper.unmount()
    expect(pdfTasks[4].destroy).toHaveBeenCalled()
  })

  it('can disable discussion panel explicitly', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: {
        visible: true,
        previewUrl: '',
        courseId: 1,
        archiveId: 2,
        showDiscussion: false,
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
          ArchiveDiscussionPanel: { template: '<div class="discussion-panel-stub"></div>' },
        },
      },
    })

    expect(wrapper.find('.discussion-panel-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('only creates the discussion panel once it is opened', async () => {
    localStorage.setItem('discussion-desktop-default-open', '0')
    const wrapper = mount(PdfPreviewModal, {
      props: {
        visible: true,
        previewUrl: '',
        courseId: 1,
        archiveId: 2,
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
          ArchiveDiscussionPanel: { template: '<div class="discussion-panel-stub"></div>' },
        },
      },
    })

    // The stubbed dialogs render every slot, so look inside the desktop side panel only
    expect(wrapper.find('.discussion-wrapper .discussion-panel-stub').exists()).toBe(false)
    wrapper.vm.handleDiscussionClick()
    await nextTick()
    expect(wrapper.find('.discussion-wrapper .discussion-panel-stub').exists()).toBe(true)
    // Collapsing keeps it, so the closing animation still has content
    wrapper.vm.handleDiscussionClick()
    await nextTick()
    expect(wrapper.find('.discussion-wrapper .discussion-panel-stub').exists()).toBe(true)

    localStorage.removeItem('discussion-desktop-default-open')
    wrapper.unmount()
  })

  it('renders discussion panel when enabled and ids present', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: {
        visible: true,
        previewUrl: '',
        courseId: 1,
        archiveId: 2,
        showDiscussion: true,
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
          ArchiveDiscussionPanel: { template: '<div class="discussion-panel-stub"></div>' },
        },
      },
    })

    expect(wrapper.find('.discussion-panel-stub').exists()).toBe(true)
    wrapper.unmount()
  })

  it('connects the discussion once the first page shows, or the PDF failed', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: { visible: true, previewUrl: 'https://files/a.pdf', courseId: 1, archiveId: 2 },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
          ArchiveDiscussionPanel: { name: 'Panel', props: ['enabled'], template: '<div />' },
        },
      },
    })
    const enabled = () => wrapper.findComponent({ name: 'Panel' }).props('enabled')
    expect(enabled()).toBe(false)
    pdfTasks[0].load()
    await flushPromises()
    expect(enabled()).toBe(false)
    wrapper.vm.handlePdfLoaded()
    await nextTick()
    expect(enabled()).toBe(true)

    await wrapper.setProps({ previewUrl: 'https://files/b.pdf' })
    expect(enabled()).toBe(false)
    pdfTasks[1].fail(new Error('gone'))
    await flushPromises()
    expect(enabled()).toBe(true)
    wrapper.unmount()
  })

  it('copies a link that opens this exam', async () => {
    const writeText = vi.fn().mockResolvedValueOnce()
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    const wrapper = mount(PdfPreviewModal, {
      props: { visible: true, previewUrl: '', courseId: 3, archiveId: 42 },
      global: {
        stubs: {
          Dialog: stubComponent,
          ProgressSpinner: stubComponent,
          Button: stubComponent,
          ArchiveDiscussionPanel: true,
        },
      },
    })
    await wrapper.vm.copyLink()
    expect(writeText).toHaveBeenCalledWith(`${location.origin}/archive?course=3&archive=42`)
    expect(toastAddMock).toHaveBeenLastCalledWith(expect.objectContaining({ severity: 'success' }))

    writeText.mockRejectedValueOnce(new Error('denied'))
    await wrapper.vm.copyLink()
    expect(toastAddMock).toHaveBeenLastCalledWith(expect.objectContaining({ severity: 'error' }))
    vi.unstubAllGlobals()
    wrapper.unmount()
  })

  it('offers to add the exam to the favorites or to remove it', async () => {
    const wrapper = mount(PdfPreviewModal, {
      props: { visible: true, previewUrl: '', courseId: 3, archiveId: 42 },
      global: {
        stubs: {
          Dialog: {
            template: '<div><slot name="maximizebutton" :maximizeCallback="() => {}" /></div>',
          },
          Button: { props: ['icon'], template: '<button :data-icon="icon"></button>' },
          ArchiveDiscussionPanel: true,
        },
      },
    })
    const star = () => wrapper.find('button')
    expect(star().attributes()).toMatchObject({
      'data-icon': 'pi pi-star',
      'aria-label': '收藏',
      title: '收藏',
    })
    await star().trigger('click')
    expect(wrapper.emitted('toggle-favorite')).toHaveLength(1)

    await wrapper.setProps({ favorite: true })
    expect(star().attributes()).toMatchObject({
      'data-icon': 'pi pi-star-fill',
      'aria-label': '取消收藏',
      title: '取消收藏',
    })
    wrapper.unmount()
  })
})
