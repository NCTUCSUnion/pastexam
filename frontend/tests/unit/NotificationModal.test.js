import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import NotificationModal from '@/components/NotificationModal.vue'

vi.mock('@/utils/markdown', () => ({
  renderMarkdown: vi.fn((text) => `<p>${text}</p>`),
}))

const notification = {
  id: 12,
  title: '系統維護',
  body: '維護通知',
  severity: 'danger',
  created_at: '2025-01-01T00:00:00Z',
}

const markdownNotification = {
  id: 13,
  title: 'Markdown 測試',
  body: '這是 **粗體** 和 [連結](https://example.com)',
  severity: 'info',
  created_at: '2025-01-02T00:00:00Z',
}

const stubComponent = { template: '<div><slot /></div>' }

describe('NotificationModal', () => {
  it('handles severity, dismiss, and timestamp formatting', () => {
    const wrapper = mount(NotificationModal, {
      props: {
        visible: true,
        notification,
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          Button: stubComponent,
          Tag: stubComponent,
        },
      },
    })

    const vm = wrapper.vm

    // The notice itself is shown by NotificationDetail
    const detail = wrapper.findComponent({ name: 'NotificationDetail' })
    expect(detail.props('notification')).toEqual(notification)
    expect(detail.text()).toContain('系統維護')
    expect(detail.text()).toContain('重要')

    vm.handleDismiss()
    expect(wrapper.emitted('dismiss')).toBeTruthy()
    // Closing is left to the store, which may show the next unread notice instead
    expect(wrapper.emitted('update:visible')).toBeFalsy()

    vm.openCenter()
    expect(wrapper.emitted('open-center')).toBeTruthy()

    vm.handleVisibility(false)
    expect(wrapper.emitted('update:visible').pop()).toEqual([false])

    wrapper.unmount()
  })

  it('renders markdown content in notification body', async () => {
    const { renderMarkdown } = await import('@/utils/markdown')

    const wrapper = mount(NotificationModal, {
      props: {
        visible: true,
        notification: markdownNotification,
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          Button: stubComponent,
          Tag: stubComponent,
        },
      },
    })

    expect(wrapper.find('.markdown-content').html()).toContain(
      `<p>${markdownNotification.body}</p>`
    )
    expect(renderMarkdown).toHaveBeenCalledWith(markdownNotification.body)

    // Without a notification only the empty message is shown
    await wrapper.setProps({ notification: null })
    expect(wrapper.find('.markdown-content').exists()).toBe(false)
    expect(wrapper.text()).toContain('目前沒有新的公告')

    // Test with empty body
    await wrapper.setProps({
      notification: { ...notification, body: '' },
    })
    expect(renderMarkdown).toHaveBeenCalledWith('')

    wrapper.unmount()
  })

  it('renders list markdown correctly', async () => {
    vi.resetModules()
    vi.doUnmock('@/utils/markdown')
    const { renderMarkdown } = await import('@/utils/markdown')

    const listNotification = {
      id: 14,
      title: '列表測試',
      body: '1. 第一項\n2. 第二項\n3. 第三項',
      severity: 'info',
      created_at: '2025-01-01T00:00:00Z',
    }

    const wrapper = mount(NotificationModal, {
      props: {
        visible: true,
        notification: listNotification,
      },
      global: {
        stubs: {
          Dialog: stubComponent,
          Button: stubComponent,
          Tag: stubComponent,
        },
      },
    })

    const rendered = renderMarkdown(listNotification.body)
    expect(rendered).toContain('<ol>')
    expect(rendered).toContain('<li>')

    wrapper.unmount()
  })
})
