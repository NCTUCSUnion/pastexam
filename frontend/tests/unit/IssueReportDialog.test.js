import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import IssueReportDialog from '@/components/IssueReportDialog.vue'

const slotStub = { template: '<div><slot name="header" /><slot /></div>' }

const mountDialog = (type) =>
  mount(IssueReportDialog, {
    props: { visible: true, issueTypes: [], canSubmit: false, type },
    global: {
      stubs: { Dialog: slotStub, Select: true, InputText: true, Textarea: true, Button: true },
    },
  })

describe('IssueReportDialog', () => {
  it('asks for the course and professor of a missing exam instead of a title', async () => {
    const wrapper = mountDialog('missing-exam')
    expect(wrapper.find('#missing-course').exists()).toBe(true)
    expect(wrapper.find('#missing-professor').exists()).toBe(true)
    expect(wrapper.find('#issue-title').exists()).toBe(false)

    await wrapper.setProps({ type: 'bug' })
    expect(wrapper.find('#missing-course').exists()).toBe(false)
    expect(wrapper.find('#issue-title').exists()).toBe(true)
    wrapper.unmount()
  })
})
