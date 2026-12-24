import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import IssueReportDialog from '@/components/IssueReportDialog.vue'
import MyReports from '@/components/MyReports.vue'
import ReportArchiveDialog from '@/components/ReportArchiveDialog.vue'
import { setIssueContextProvider } from '@/utils/issueContext.js'

const createReport = vi.hoisted(() => vi.fn())
const getMyReports = vi.hoisted(() => vi.fn())
const toastAdd = vi.hoisted(() => vi.fn())

vi.mock('@/api', () => ({ reportService: { createReport, getMyReports } }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAdd }) }))
vi.mock('vue-router', () => ({ useRoute: () => ({ fullPath: '/archive' }) }))

const slotStub = { template: '<div><slot name="header" /><slot /><slot name="footer" /></div>' }
const field = {
  props: ['modelValue'],
  emits: ['update:modelValue'],
  template:
    '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
}
const stubs = {
  Dialog: slotStub,
  Tabs: slotStub,
  TabList: slotStub,
  Tab: true,
  Tag: { template: '<span><slot /></span>' },
  Select: field,
  InputText: field,
  Textarea: field,
  ProgressSpinner: true,
  Button: {
    props: ['label', 'disabled'],
    template: '<button :disabled="disabled">{{ label }}</button>',
  },
}

const mountIt = (component, props = {}) =>
  mount(component, { props: { visible: true, ...props }, global: { stubs } })

const button = (wrapper, label) => wrapper.findAll('button').find((b) => b.text() === label)

beforeEach(() => {
  vi.clearAllMocks()
  createReport.mockResolvedValue({ data: {} })
  getMyReports.mockResolvedValue({ data: [] })
})

describe('IssueReportDialog', () => {
  it('goes to the reports when a notification about one is clicked while it is open', async () => {
    const wrapper = mountIt(IssueReportDialog, { tab: 'new' })
    expect(getMyReports).not.toHaveBeenCalled()
    await wrapper.setProps({ tab: 'mine', openCount: 1 })
    expect(getMyReports).toHaveBeenCalledTimes(1)
    // Another one was handled while the reports are shown
    await wrapper.setProps({ openCount: 2 })
    expect(getMyReports).toHaveBeenCalledTimes(2)
  })

  it('sends a site issue with the page it is about, then shows the reports', async () => {
    const unregister = setIssueContextProvider(() => ({
      course: { id: 7, name: '作業系統' },
      preview: { open: true, name: '期末考' },
    }))
    const wrapper = mountIt(IssueReportDialog)
    unregister()
    expect(button(wrapper, '送出').element.disabled).toBe(true)

    await wrapper.get('#issue-type').setValue('bug')
    await wrapper.get('#issue-title').setValue('無法放大')
    await wrapper.get('#issue-description').setValue('沒有反應')
    await button(wrapper, '送出').trigger('click')
    await flushPromises()

    expect(createReport).toHaveBeenCalledWith({
      type: 'site_issue',
      reason: 'bug',
      title: '無法放大',
      description: '沒有反應',
      page: '/archive · 作業系統 · 期末考',
    })
    expect(getMyReports).toHaveBeenCalled()
  })

  it('asks for the course and professor of a missing exam instead of a title', async () => {
    const wrapper = mountIt(IssueReportDialog)
    await wrapper.get('#issue-type').setValue('missing_archive')
    expect(wrapper.find('#issue-title').exists()).toBe(false)

    await wrapper.get('#missing-course').setValue('機率')
    expect(button(wrapper, '送出').element.disabled).toBe(true)
    await wrapper.get('#missing-professor').setValue('王小明')
    await button(wrapper, '送出').trigger('click')
    await flushPromises()

    expect(createReport).toHaveBeenCalledWith({
      type: 'missing_archive',
      course: '機率',
      professor: '王小明',
      year: '',
      archive_type: null,
      description: '',
    })
  })

  it('keeps what was written when sending fails', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    createReport.mockRejectedValue({ response: { status: 429 } })
    const wrapper = mountIt(IssueReportDialog)
    await wrapper.get('#issue-type').setValue('question')
    await wrapper.get('#issue-title').setValue('標題')
    await wrapper.get('#issue-description').setValue('內容')
    await button(wrapper, '送出').trigger('click')
    await flushPromises()

    expect(wrapper.get('#issue-title').element.value).toBe('標題')
    expect(toastAdd).toHaveBeenCalledWith(
      expect.objectContaining({ severity: 'error', detail: '回報次數已達上限，請稍後再試' })
    )
  })
})

describe('MyReports', () => {
  it('opens the result of a handled report only', async () => {
    getMyReports.mockResolvedValue({
      data: [
        { id: 2, type: 'site_issue', reason: 'bug', title: '無法放大', created_at: '2026-12-23' },
        {
          id: 1,
          type: 'wrong_archive',
          reason: 'year_or_type',
          title: '作業系統 2024 期中考',
          created_at: '2026-12-20',
          handled_at: '2026-12-21',
          result: '年份已更正',
        },
      ],
    })
    const wrapper = mountIt(MyReports)
    await flushPromises()

    expect(wrapper.text()).toContain('Bug / 程式錯誤')
    expect(wrapper.text()).toContain('待處理')
    expect(wrapper.text()).not.toContain('年份已更正')
    const rows = wrapper.findAll('button.report-row')
    expect(rows).toHaveLength(1)
    await rows[0].trigger('click')
    expect(wrapper.text()).toContain('年份已更正')
    await rows[0].trigger('click')
    expect(wrapper.text()).not.toContain('年份已更正')
  })
})

describe('ReportArchiveDialog', () => {
  it('stays with its exam when the page opens another one', async () => {
    const wrapper = mountIt(ReportArchiveDialog, { archiveId: 9, archiveTitle: '作業系統 2024' })
    await wrapper.setProps({ archiveId: null, archiveTitle: '演算法' })
    expect(wrapper.text()).toContain('作業系統 2024')
    await wrapper.findAll('input')[0].setValue('incomplete')
    await button(wrapper, '送出').trigger('click')
    expect(createReport).toHaveBeenCalledWith(expect.objectContaining({ archive_id: 9 }))
  })

  it('needs a reason, and an explanation for "other"', async () => {
    const wrapper = mountIt(ReportArchiveDialog, {
      archiveId: 9,
      archiveTitle: '作業系統 2024 期中考',
    })
    expect(wrapper.text()).toContain('作業系統 2024 期中考')
    const [reason, description] = wrapper.findAll('input')
    expect(button(wrapper, '送出').element.disabled).toBe(true)
    await reason.setValue('other')
    expect(button(wrapper, '送出').element.disabled).toBe(true)
    await description.setValue('少了最後一題')
    await button(wrapper, '送出').trigger('click')
    await flushPromises()

    expect(createReport).toHaveBeenCalledWith({
      type: 'wrong_archive',
      archive_id: 9,
      reason: 'other',
      description: '少了最後一題',
    })
    expect(wrapper.emitted('update:visible').at(-1)).toEqual([false])
  })
})
