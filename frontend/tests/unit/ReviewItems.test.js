import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, shallowMount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import ReviewItems from '@/components/ReviewItems.vue'

const getReviewItems = vi.hoisted(() => vi.fn())
const getPendingCount = vi.hoisted(() => vi.fn())
const handleReviewItem = vi.hoisted(() => vi.fn())
const processAgain = vi.hoisted(() => vi.fn())
const listCourses = vi.hoisted(() => vi.fn())
const getCourseArchives = vi.hoisted(() => vi.fn())
const toastAdd = vi.hoisted(() => vi.fn())

vi.mock('@/api', () => ({
  reportService: { getReviewItems, getPendingCount, handleReviewItem, processAgain },
  courseService: { listCourses, getCourseArchives },
}))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAdd }) }))

const item = {
  id: 5,
  type: 'wrong_archive',
  reason: 'year_or_type',
  title: '作業系統 2024 期中考',
  description: '是 2023 年',
  details: {},
  reporter_name: 'user01',
  archive_id: 9,
  course_id: 7,
  created_at: '2026-12-23T06:31:00Z',
  handled_at: null,
}

async function mountList() {
  const wrapper = shallowMount(ReviewItems)
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  getReviewItems.mockResolvedValue({ data: { items: [item], total: 1 } })
  getPendingCount.mockResolvedValue({ data: { count: 4 } })
  handleReviewItem.mockResolvedValue({ data: {} })
})

describe('ReviewItems', () => {
  it('shows what waits and tells how many', async () => {
    const wrapper = await mountList()
    expect(getReviewItems).toHaveBeenCalledWith({
      state: 'pending',
      type: undefined,
      page: 1,
      page_size: 10,
    })
    expect(wrapper.emitted('pending-count')).toEqual([[1]])
  })

  it('says that loading failed instead of that nothing waits', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getReviewItems.mockRejectedValueOnce(new Error('offline'))
    const wrapper = mount(ReviewItems, { global: { plugins: [PrimeVue] } })
    await flushPromises()
    expect(wrapper.text()).toContain('無法載入待處理事項')
    expect(wrapper.text()).not.toContain('目前沒有待處理事項')

    getReviewItems.mockResolvedValueOnce({ data: { items: [], total: 0 } })
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('目前沒有待處理事項')
  })

  it('starts at the first page when a filter changes', async () => {
    const wrapper = await mountList()
    wrapper.vm.onPage({ first: 20, rows: 10 })
    await flushPromises()
    expect(getReviewItems.mock.calls.at(-1)[0].page).toBe(3)
    wrapper.vm.type = 'site_issue'
    await flushPromises()
    expect(getReviewItems.mock.calls.at(-1)[0]).toMatchObject({ type: 'site_issue', page: 1 })
    // The total of one type is not the number that waits
    expect(wrapper.emitted('pending-count')).toHaveLength(2)
  })

  it('saves the result and refreshes the list', async () => {
    const wrapper = await mountList()
    wrapper.vm.openItem(item)
    wrapper.vm.result = '年份已更正'
    await wrapper.vm.finish()
    expect(handleReviewItem).toHaveBeenCalledWith(5, '年份已更正')
    expect(wrapper.vm.dialogVisible).toBe(false)
    expect(getReviewItems).toHaveBeenCalledTimes(2)
  })

  it('keeps the dialog open when saving fails, and closes it when already handled', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const wrapper = await mountList()
    wrapper.vm.openItem(item)
    wrapper.vm.result = '年份已更正'
    handleReviewItem.mockRejectedValueOnce(new Error('offline'))
    await wrapper.vm.finish()
    expect(wrapper.vm.dialogVisible).toBe(true)
    expect(wrapper.vm.result).toBe('年份已更正')
    handleReviewItem.mockRejectedValueOnce({ response: { status: 409 } })
    await wrapper.vm.finish()
    expect(wrapper.vm.dialogVisible).toBe(false)
    expect(toastAdd.mock.calls.at(-1)[0].detail).toBe('這筆事項已由其他管理員處理')
  })

  it('answers what the site noticed with one click', async () => {
    processAgain.mockResolvedValue({ data: {} })
    const failed = {
      ...item,
      id: 6,
      type: 'processing_failed',
      details: { failed: ['ocr'], kept_original: true },
    }
    const wrapper = await mountList()
    expect(wrapper.vm.contentOf(failed)).toBe('文字辨識失敗，已保留原始檔案')
    expect(wrapper.vm.contentOf({ type: 'orientation', details: { pages: [2, 3] } })).toBe(
      '2 頁方向無法判斷'
    )
    await wrapper.vm.processAgain(failed)
    expect(processAgain).toHaveBeenCalledWith(6)
    await wrapper.vm.confirmFine(failed)
    expect(handleReviewItem).toHaveBeenCalledWith(6, '確認無誤')
    expect(getReviewItems).toHaveBeenCalledTimes(3)
  })

  it('says how many files a user downloaded', async () => {
    const wrapper = await mountList()
    expect(wrapper.vm.contentOf({ type: 'downloads', details: { count: 132 } })).toBe(
      '單日下載 132 份'
    )
  })

  it('opens the reported exam for editing', async () => {
    listCourses.mockResolvedValue({ data: { junior: [{ id: 7, name: '作業系統' }] } })
    getCourseArchives.mockResolvedValue({
      data: [
        {
          id: 9,
          name: 'midterm',
          professor: '王小明',
          archive_type: 'midterm',
          has_answers: true,
          academic_year: 2024,
          attachments: [],
        },
      ],
    })
    const wrapper = await mountList()
    wrapper.vm.openItem(item)
    await wrapper.vm.editArchive()
    expect(wrapper.vm.editing).toMatchObject({
      courseId: 7,
      archive: { id: 9, type: 'midterm', hasAnswers: true, year: 2024 },
      professors: [{ name: '王小明', code: '王小明' }],
    })
    expect(wrapper.vm.editVisible).toBe(true)
    // Escape would take the typed result with it, behind the edit dialog
    expect(wrapper.findComponent({ name: 'Dialog' }).props('closeOnEscape')).toBe(false)

    // Another item was opened before the exam arrived
    wrapper.vm.editVisible = false
    const preparing = wrapper.vm.editArchive()
    wrapper.vm.openItem({ ...item, id: item.id + 1 })
    await preparing
    expect(wrapper.vm.editVisible).toBe(false)
  })
})
