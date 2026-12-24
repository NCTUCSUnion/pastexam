import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, reactive } from 'vue'
import PrimeVue from 'primevue/config'
import MyArchivesMenu from '@/components/MyArchivesMenu.vue'

const store = vi.hoisted(() => ({ state: null }))
vi.mock('@/utils/useMyArchives', () => ({ useMyArchives: () => store }))

const exam = (id) => ({
  id,
  name: 'midterm',
  academic_year: 2024,
  archive_type: 'midterm',
  professor: '王小明',
  course_id: id * 10,
  course_name: `課程${id}`,
})

const mountMenu = () =>
  mount(MyArchivesMenu, {
    props: { expandedKeys: { favorites: true } },
    global: { plugins: [PrimeVue] },
  })

const headers = (wrapper) => wrapper.findAll('.p-panelmenu-header')

describe('MyArchivesMenu', () => {
  beforeEach(() => {
    store.state = reactive({ favorites: { items: [], ids: [] }, recent: [] })
  })

  it('leaves out blocks without content', async () => {
    const wrapper = mountMenu()
    expect(wrapper.find('.p-panelmenu').exists()).toBe(false)

    store.state.recent = [exam(1)]
    await nextTick()
    expect(headers(wrapper).map((header) => header.text())).toEqual(['最近看過'])
    expect(headers(wrapper)[0].attributes('aria-expanded')).not.toBe('true')
    wrapper.unmount()
  })

  it('lists the exams and opens the one clicked', async () => {
    store.state.favorites = { items: [exam(1), exam(2)], ids: [1, 2] }
    store.state.recent = [exam(3)]
    const wrapper = mountMenu()
    expect(headers(wrapper).map((header) => header.attributes('aria-label'))).toEqual([
      '收藏',
      '最近看過',
    ])
    expect(headers(wrapper)[0].attributes('aria-expanded')).toBe('true')

    const items = wrapper.findAll('[role="treeitem"]')
    expect(items.map((item) => item.attributes('aria-label'))).toEqual([
      '課程1 2024 期中考 · 王小明 · midterm',
      '課程2 2024 期中考 · 王小明 · midterm',
      '課程3 2024 期中考 · 王小明 · midterm',
    ])
    expect(items[1].find('small').text()).toBe('2024 期中考 · 王小明 · midterm')

    await items[1].find('.p-panelmenu-item-content').trigger('click')
    expect(wrapper.emitted('select')).toEqual([[exam(2)]])
    expect(wrapper.emitted('show-favorites')).toBeUndefined()

    await headers(wrapper)[1].trigger('click')
    expect(wrapper.emitted('update:expandedKeys').at(-1)).toEqual([
      { favorites: true, recent: true },
    ])
    wrapper.unmount()
  })

  it('offers all favorites when there are more', async () => {
    store.state.favorites = { items: [1, 2, 3, 4, 5].map(exam), ids: [1, 2, 3, 4, 5, 6] }
    const wrapper = mountMenu()
    const last = wrapper.findAll('[role="treeitem"]').at(-1)
    expect(last.attributes('aria-label')).toBe('查看全部')
    await last.find('.p-panelmenu-item-content').trigger('click')
    expect(wrapper.emitted('show-favorites')).toHaveLength(1)
    wrapper.unmount()
  })
})
