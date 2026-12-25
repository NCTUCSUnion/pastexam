import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import OrientationDialog from '@/components/OrientationDialog.vue'

const turnPages = vi.hoisted(() => vi.fn())
const getArchivePreviewUrl = vi.hoisted(() => vi.fn())
const toastAdd = vi.hoisted(() => vi.fn())
const getPage = vi.hoisted(() => vi.fn())

vi.mock('@/api', () => ({
  archiveService: { getArchivePreviewUrl },
  reportService: { turnPages },
}))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAdd }) }))
vi.mock('pdfjs-dist', () => ({
  GlobalWorkerOptions: {},
  getDocument: () => ({ promise: Promise.resolve({ getPage }), destroy: vi.fn() }),
}))
vi.mock('pdfjs-dist/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }))

const slotStub = { template: '<div><slot name="header" /><slot /><slot name="footer" /></div>' }
const Button = {
  props: ['label', 'disabled'],
  template: '<button :disabled="disabled">{{ label }}</button>',
}

const item = {
  id: 5,
  title: '線性代數 2019 期中考',
  archive_id: 9,
  course_id: 7,
  details: { pages: [3, 4, 8] },
}

async function open() {
  const wrapper = mount(OrientationDialog, {
    props: { visible: true, item },
    global: { stubs: { Dialog: slotStub, ProgressSpinner: true, Button } },
  })
  await flushPromises()
  const find = (name) =>
    wrapper
      .findAll('button')
      .find((button) => button.text() === name || button.attributes('aria-label') === name)
  const press = async (name) => {
    await find(name).trigger('click')
    await flushPromises()
  }
  return { wrapper, find, press }
}

let rotations
beforeEach(() => {
  vi.clearAllMocks()
  rotations = []
  getArchivePreviewUrl.mockResolvedValue({ data: { url: '/file.pdf' } })
  getPage.mockImplementation(async () => ({
    rotate: 90,
    getViewport: ({ rotation }) => ({ width: 100, height: 200, rotation }),
    render: ({ viewport }) => {
      rotations.push(viewport.rotation)
      return { promise: Promise.resolve(), cancel: vi.fn() }
    },
  }))
  turnPages.mockResolvedValue({ data: {} })
})

describe('OrientationDialog', () => {
  it('saves the turns once every page was seen', async () => {
    const { wrapper, find, press } = await open()
    expect(getPage).toHaveBeenLastCalledWith(3)
    expect(find('套用到全部').element.disabled).toBe(true)
    await press('向右旋轉')
    // On top of how the page is turned already
    expect(rotations).toEqual([90, 180])
    expect(find('儲存').element.disabled).toBe(true)

    await press('下一頁')
    await press('向左旋轉')
    await press('下一頁')
    expect(getPage).toHaveBeenLastCalledWith(8)
    expect(find('儲存').element.disabled).toBe(false)
    await press('儲存')

    expect(turnPages).toHaveBeenCalledWith(5, { 3: 1, 4: 3, 8: 0 })
    expect(wrapper.emitted('done')).toHaveLength(1)
    expect(wrapper.emitted('update:visible').at(-1)).toEqual([false])
  })

  it('applies the turn of one page to all', async () => {
    const { press } = await open()
    await press('向左旋轉')
    await press('套用到全部')
    await press('下一頁')
    await press('下一頁')
    await press('儲存')
    expect(turnPages).toHaveBeenCalledWith(5, { 3: 3, 4: 3, 8: 3 })
  })

  it('leaves the file alone when everything is right', async () => {
    const { press } = await open()
    await press('向右旋轉')
    await press('確認無誤')
    expect(turnPages).toHaveBeenCalledWith(5, { 3: 0, 4: 0, 8: 0 })
  })

  it('changes pages only once the file is there', async () => {
    let answer
    getArchivePreviewUrl.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
    const { wrapper, find, press } = await open()
    expect(find('下一頁').element.disabled).toBe(true)
    await press('下一頁')
    answer({ data: { url: '/file.pdf' } })
    await flushPromises()
    expect(wrapper.text()).not.toContain('無法載入檔案')
    expect(getPage).toHaveBeenLastCalledWith(3)
    await press('下一頁')
    expect(getPage).toHaveBeenLastCalledWith(4)
  })

  it('shows the other pages when one cannot be drawn', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getPage.mockRejectedValueOnce(new Error('broken'))
    const { wrapper, press } = await open()
    expect(wrapper.text()).toContain('無法載入檔案')
    await press('下一頁')
    expect(wrapper.text()).not.toContain('無法載入檔案')
  })

  it('stays open when saving fails, and says when the file cannot be shown', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    turnPages.mockRejectedValueOnce(new Error('offline'))
    const { wrapper, press } = await open()
    await press('確認無誤')
    expect(wrapper.emitted('done')).toBeUndefined()
    expect(toastAdd.mock.calls.at(-1)[0].severity).toBe('error')

    getArchivePreviewUrl.mockRejectedValueOnce(new Error('gone'))
    const second = await open()
    expect(second.wrapper.text()).toContain('無法載入檔案')
    expect(second.find('儲存').element.disabled).toBe(true)
  })
})
