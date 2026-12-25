import { describe, it, expect } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import Accordion from 'primevue/accordion'
import AccordionPanel from 'primevue/accordionpanel'
import AccordionHeader from 'primevue/accordionheader'
import AccordionContent from 'primevue/accordioncontent'
import NotificationCenterModal from '@/components/NotificationCenterModal.vue'
import NotificationSettingsDialog from '@/components/NotificationSettingsDialog.vue'

const notifications = [
  {
    id: 1,
    title: '公告一',
    body: '內容一',
    severity: 'info',
    created_at: '2025-01-01T00:00:00Z',
  },
  {
    id: 2,
    title: 'Markdown 公告',
    body: '這是 **粗體** 和 [連結](https://example.com)',
    severity: 'danger',
    created_at: '2025-01-02T00:00:00Z',
    updated_at: '2025-01-03T00:00:00Z',
  },
]

const stubComponent = { template: '<div><slot /></div>' }

const mountCenter = (list) =>
  mount(NotificationCenterModal, {
    props: { visible: true, notifications: list },
    global: {
      plugins: [PrimeVue],
      components: { Accordion, AccordionPanel, AccordionHeader, AccordionContent },
      stubs: { Dialog: stubComponent, Tag: stubComponent, Button: stubComponent },
    },
  })

describe('NotificationCenterModal', () => {
  it('opens a notice in place when its row is clicked', async () => {
    const wrapper = mountCenter(notifications)
    const rows = wrapper.findAll('.p-accordionheader')
    expect(rows.map((row) => row.text())).toEqual([
      expect.stringContaining('公告一'),
      expect.stringContaining('Markdown 公告'),
    ])
    expect(wrapper.text()).not.toContain('內容一')

    await rows[0].trigger('click')
    expect(wrapper.text()).toContain('內容一')
    expect(wrapper.emitted('mark-seen')).toEqual([[notifications[0]]])

    // One at a time, and closing one does not count as reading it again
    await rows[1].trigger('click')
    expect(rows[0].attributes('aria-expanded')).toBe('false')
    await rows[1].trigger('click')
    expect(wrapper.emitted('mark-seen')).toEqual([[notifications[0]], [notifications[1]]])

    await rows[0].trigger('click')
    await wrapper.setProps({ visible: false })
    expect(rows[0].attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })

  it('stays open when escape closes the settings on top of it', async () => {
    const wrapper = mount(NotificationCenterModal, {
      props: { visible: true, notifications: [] },
      global: {
        plugins: [PrimeVue],
        stubs: { NotificationSettingsDialog: true, transition: false },
      },
      attachTo: document.body,
    })
    const pressEscape = async () => {
      document.dispatchEvent(new KeyboardEvent('keydown', { code: 'Escape' }))
      await flushPromises()
    }
    await flushPromises()
    document.querySelector('[aria-label="通知設定"]').click()
    await flushPromises()
    await pressEscape()
    expect(wrapper.emitted('update:visible')).toBeUndefined()

    wrapper.findComponent(NotificationSettingsDialog).vm.$emit('update:visible', false)
    await flushPromises()
    await pressEscape()
    expect(wrapper.emitted('update:visible')).toEqual([[false]])
    wrapper.unmount()
  })

  it('renders the Markdown of a notice', async () => {
    const list = { ...notifications[1], body: '**粗體**\n\n- 項目一\n- 項目二' }
    const wrapper = mountCenter([list])
    await wrapper.get('.p-accordionheader').trigger('click')
    expect(wrapper.get('.markdown-content strong').text()).toBe('粗體')
    expect(wrapper.findAll('.markdown-content li')).toHaveLength(2)
    wrapper.unmount()
  })

  it('shows a load error with a retry button instead of "no notices"', async () => {
    const wrapper = mount(NotificationCenterModal, {
      props: { visible: true, notifications: [], loading: false, error: true },
      global: {
        stubs: {
          Dialog: stubComponent,
          DataTable: stubComponent,
          Column: { template: '<template />' },
          Tag: stubComponent,
          Button: {
            props: ['label'],
            emits: ['click'],
            template: '<button @click="$emit(\'click\')">{{ label }}</button>',
          },
          ProgressSpinner: stubComponent,
        },
      },
    })

    expect(wrapper.text()).toContain('無法載入公告')
    expect(wrapper.text()).not.toContain('目前沒有公告')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })
})
