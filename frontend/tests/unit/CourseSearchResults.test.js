import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import CourseSearchResults from '@/components/CourseSearchResults.vue'

const archive = {
  id: 7,
  name: 'midterm',
  academic_year: 2024,
  archive_type: 'midterm',
  professor: '王小明',
  course_id: 3,
  course_name: '作業系統概論',
}

const mountResults = (props) =>
  mount(CourseSearchResults, {
    props: { courses: [], ...props },
    global: {
      stubs: {
        Button: { template: '<button type="button"><slot /></button>' },
      },
    },
  })

describe('CourseSearchResults', () => {
  it('shows courses and exams in their own groups', async () => {
    const course = { id: 3, label: '作業系統概論' }
    const wrapper = mountResults({ courses: [course], archives: [archive] })
    expect(wrapper.findAll('.search-heading').map((item) => item.text())).toEqual([
      '課程',
      '考古題',
    ])
    const [courseButton, archiveButton] = wrapper.findAll('button')
    expect(archiveButton.find('.ellipsis').text()).toBe('作業系統概論')
    expect(archiveButton.find('small').text().replace(/\s+/g, ' ')).toBe(
      '2024 期中考 · 王小明 · midterm'
    )
    await courseButton.trigger('click')
    await archiveButton.trigger('click')
    expect(wrapper.emitted('select')).toEqual([[course]])
    expect(wrapper.emitted('select-archive')).toEqual([[archive]])
    expect(wrapper.text()).not.toContain('僅顯示')
  })

  it('says when not every exam is listed', () => {
    expect(mountResults({ archives: [archive], hasMore: true }).text()).toContain('僅顯示前 1 份')
  })

  it('does not report an empty result while the search is running', async () => {
    const wrapper = mountResults({ loading: true })
    expect(wrapper.text()).not.toContain('查無搜尋結果')
    await wrapper.setProps({ loading: false })
    expect(wrapper.text()).toContain('查無搜尋結果')
  })
})
