import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import NotificationDetail from '@/components/NotificationDetail.vue'
import { formatDateTime } from '@/utils/time'

vi.mock('@/utils/markdown', () => ({
  renderMarkdown: vi.fn((text) => `<p>${text}</p>`),
}))

const TagStub = {
  props: ['severity'],
  template: '<span class="tag" :data-severity="severity"><slot /></span>',
}

describe('NotificationDetail', () => {
  it('shows the title, update time, importance, body and extra content', () => {
    const notification = {
      title: '停機公告',
      body: '今晚維護',
      severity: 'danger',
      created_at: '2025-01-01T00:00:00Z',
      updated_at: '2025-01-02T03:04:00Z',
    }
    const wrapper = mount(NotificationDetail, {
      props: { notification },
      slots: { default: '<button class="extra">OK</button>' },
      global: { stubs: { Tag: TagStub } },
    })

    expect(wrapper.text()).toContain('停機公告')
    expect(wrapper.text()).toContain(`更新於 ${formatDateTime(notification.updated_at)}`)
    expect(wrapper.find('.tag').attributes('data-severity')).toBe('danger')
    expect(wrapper.find('.tag').text()).toBe('重要')
    expect(wrapper.find('.markdown-content').html()).toContain('<p>今晚維護</p>')
    expect(wrapper.find('.notification-body').classes()).not.toContain('scrollable')
    expect(wrapper.find('.extra').exists()).toBe(true)
    wrapper.unmount()
  })

  it('treats other severities as normal and can scroll long notices', () => {
    const wrapper = mount(NotificationDetail, {
      props: { notification: { title: 'x', severity: 'info' }, scrollable: true },
      global: { stubs: { Tag: TagStub } },
    })
    expect(wrapper.find('.tag').text()).toBe('一般')
    expect(wrapper.find('.notification-body').classes()).toContain('scrollable')
    expect(wrapper.text()).toContain('更新於 —')
    wrapper.unmount()
  })
})
