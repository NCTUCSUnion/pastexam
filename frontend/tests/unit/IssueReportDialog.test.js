import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import IssueReportDialog from '@/components/IssueReportDialog.vue'

const slotStub = { template: '<div><slot name="header" /><slot /></div>' }

describe('IssueReportDialog', () => {
  it('tells the reporter that the issue will be public', () => {
    const wrapper = mount(IssueReportDialog, {
      props: { visible: true, issueTypes: [], canSubmit: false },
      global: {
        stubs: { Dialog: slotStub, Select: true, InputText: true, Textarea: true, Button: true },
      },
    })

    const notice = wrapper.find('.issue-public-notice')
    expect(notice.exists()).toBe(true)
    expect(notice.text()).toContain('公開的 GitHub issue')
    expect(notice.text()).toContain('聯絡方式')
    wrapper.unmount()
  })
})
