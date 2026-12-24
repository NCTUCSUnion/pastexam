import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import PrimeVue from 'primevue/config'
import FavoriteArchives from '@/components/FavoriteArchives.vue'

const getFavoritesMock = vi.hoisted(() => vi.fn())
const toastAddMock = vi.hoisted(() => vi.fn())
const store = vi.hoisted(() => ({ loadMyArchives: vi.fn(), isFavorite: null }))

vi.mock('@/api', () => ({ myArchiveService: { getFavorites: getFavoritesMock } }))
vi.mock('@/utils/useMyArchives', () => ({ useMyArchives: () => store }))
vi.mock('@/utils/useBreakpoint', () => ({ useBreakpoint: () => ({ isMobile }) }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAddMock }) }))

const isMobile = ref(false)

const exam = (id) => ({
  id,
  name: `exam${id}`,
  academic_year: 2024,
  archive_type: 'final',
  professor: '王小明',
  course_id: id * 10,
  course_name: `課程${id}`,
})

const mountList = async () => {
  const wrapper = mount(FavoriteArchives, { global: { plugins: [PrimeVue] } })
  await flushPromises()
  return wrapper
}

describe('FavoriteArchives', () => {
  const ids = ref([])

  beforeEach(() => {
    ids.value = [2, 1]
    store.isFavorite = (id) => ids.value.includes(id)
    getFavoritesMock.mockReset()
    getFavoritesMock.mockResolvedValue({ data: [exam(2), exam(1)] })
    toastAddMock.mockReset()
  })

  it.each([
    ['computer', false, 'tbody tr'],
    ['phone', true, '.favorite-card'],
  ])('lists all favorites on a %s', async (_device, mobile, rowSelector) => {
    isMobile.value = mobile
    const wrapper = await mountList()
    const rows = () => wrapper.findAll(rowSelector)
    expect(wrapper.find('.favorites-header').text()).toMatch(/收藏\s*2 份/)
    expect(rows()).toHaveLength(2)
    expect(rows()[0].text()).toContain('課程2')
    expect(rows()[0].text()).toContain('期末考')

    const [remove, preview, download] = rows()[0].findAll('button')
    expect(remove.attributes('aria-label')).toBe('取消收藏')
    await remove.trigger('click')
    await preview.trigger('click')
    await download.trigger('click')
    for (const event of ['remove', 'preview', 'download']) {
      expect(wrapper.emitted(event)).toEqual([[exam(2)]])
    }

    // Removed, and back in its place after that failed
    ids.value = [1]
    await nextTick()
    expect(rows().map((row) => row.text().includes('課程1'))).toEqual([true])
    ids.value = [1, 2]
    await nextTick()
    expect(rows()[0].text()).toContain('課程2')
    wrapper.unmount()
  })

  it('says so when they cannot be loaded', async () => {
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    getFavoritesMock.mockRejectedValueOnce(new Error('offline'))
    const wrapper = await mountList()
    expect(wrapper.get('[role="alert"]').text()).toContain('無法載入收藏')

    getFavoritesMock.mockResolvedValueOnce({ data: [exam(1)] })
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('課程1')
    consoleErrorSpy.mockRestore()
    wrapper.unmount()
  })
})
