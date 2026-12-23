import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import OperationLogTab from '@/components/OperationLogTab.vue'
import { describeReason, summarize } from '@/utils/operationLog'

const getOperationLogs = vi.hoisted(() => vi.fn())
const push = vi.hoisted(() => vi.fn())
const addToast = vi.hoisted(() => vi.fn())

vi.mock('@/api', () => ({ getOperationLogs }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: addToast }) }))

const NOW = new Date('2026-12-23T07:00:00Z')

const record = (values) => ({
  id: 1,
  // 14:31:08 in Taiwan
  created_at: '2026-12-23T06:31:08Z',
  user_id: 5,
  user_name: 'admin',
  user_now: 'admin',
  target_type: null,
  target_id: null,
  target_name: null,
  target_now: null,
  success: true,
  file_count: 0,
  details: {},
  ip: '140.113.0.5',
  device: 'Chrome，Windows',
  ...values,
})

const exam = {
  target_type: 'archive',
  target_id: 7,
  target_name: '計算機圖學概論 2017 final',
  target_now: { name: 'final', course_id: 3 },
}

const edited = record({
  ...exam,
  action: 'update_archive',
  details: {
    changes: [
      { field: 'academic_year', old: 2018, new: 2017 },
      { field: 'archive_type', old: 'midterm', new: 'final' },
      { field: 'has_answers', old: false, new: true },
      { field: 'password' },
    ],
  },
})

const refused = record({
  id: 2,
  user_name: 'user03',
  user_now: 'user03',
  action: 'upload_archive',
  target_type: 'archive',
  target_name: '線性代數 2025 midterm',
  success: false,
  details: {
    reason: 'File contains malware',
    files: [
      { name: 'sample.c', size: 15360, attachment: true, result: 'passed' },
      {
        name: 'testdata.txt',
        size: 2048,
        attachment: true,
        result: 'failed',
        reason: 'File contains malware',
      },
    ],
  },
})

const failedLogin = record({
  id: 3,
  user_id: null,
  user_name: null,
  user_now: null,
  action: 'login',
  success: false,
  details: { provider: 'local', reason: 'unknown_account' },
})

let wrapper

async function mountTab(items = [edited, refused, failedLogin], total = items.length, props = {}) {
  getOperationLogs.mockResolvedValue({ data: { items, total } })
  wrapper = mount(OperationLogTab, {
    props,
    global: { plugins: [PrimeVue], stubs: { teleport: true, transition: false } },
  })
  await flushPromises()
  return wrapper
}

const rowTexts = () =>
  wrapper
    .findAll('.p-datatable-tbody tr')
    .map((row) => row.findAll('td').map((cell) => cell.text()))

const lastParams = () => getOperationLogs.mock.lastCall[0]

async function openRow(index) {
  await wrapper.findAll('.p-datatable-tbody tr')[index].trigger('click')
  await flushPromises()
  return wrapper.find('.p-dialog')
}

const findButton = (label) =>
  wrapper.findAll('.p-dialog button').find((button) => button.text() === label)

describe('OperationLogTab', () => {
  beforeEach(() => {
    vi.useFakeTimers({ now: NOW, toFake: ['Date', 'setTimeout', 'clearTimeout'] })
    vi.clearAllMocks()
    window.matchMedia ??= () => ({
      matches: false,
      addEventListener() {},
      removeEventListener() {},
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    vi.useRealTimers()
  })

  it('lists the last seven days', async () => {
    await mountTab()
    expect(getOperationLogs).toHaveBeenCalledTimes(1)
    expect(lastParams()).toEqual({ page: 1, page_size: 10, days: 7 })
    expect(rowTexts()).toEqual([
      [
        '12/23 14:31:08',
        'admin',
        '修改考古題',
        '計算機圖學概論 2017 final',
        '學年、類型、附解答、密碼',
        '成功',
        '140.113.0.5',
      ],
      [
        '12/23 14:31:08',
        'user03',
        '上傳考古題',
        '線性代數 2025 midterm',
        'testdata.txt 未通過安全性掃描',
        '失敗',
        '140.113.0.5',
      ],
      ['12/23 14:31:08', '—', '登入', '—', '帳號密碼，帳號不存在', '失敗', '140.113.0.5'],
    ])
    // Only what still exists is a link
    expect(wrapper.findAll('.log-link')).toHaveLength(1)
  })

  it('shows what one user did on one day when asked to', async () => {
    const request = { user: { id: 5, name: 'user02' }, action: 'download', day: '2026-12-21' }
    const expected = {
      page: 1,
      page_size: 10,
      user_id: 5,
      action: 'download',
      start: '2026-12-21',
      end: '2026-12-21',
    }
    await mountTab([], 0, { request })
    expect(lastParams()).toEqual(expected)

    await wrapper.setProps({ request: { ...request, user: { id: 6, name: 'user03' } } })
    await flushPromises()
    expect(lastParams()).toEqual({ ...expected, user_id: 6 })
  })

  it('filters and pages on the server', async () => {
    await mountTab([edited], 40)
    const { vm } = wrapper
    vm.onPage({ first: 20, rows: 10 })
    await flushPromises()
    expect(lastParams().page).toBe(3)

    await wrapper.find('input[placeholder="搜尋對象"]').setValue(' 圖學 ')
    await wrapper.find('input[placeholder="搜尋使用者"]').setValue('user')
    expect(getOperationLogs).toHaveBeenCalledTimes(2)
    vi.advanceTimersByTime(300)
    await flushPromises()
    expect(getOperationLogs).toHaveBeenCalledTimes(3)
    expect(lastParams()).toEqual({ page: 1, page_size: 10, days: 7, target: '圖學', user: 'user' })

    vm.action = 'login'
    vm.success = false
    vm.range = 1
    await flushPromises()
    expect(lastParams()).toMatchObject({ action: 'login', success: false, days: 1 })
  })

  it('waits for both days of a range', async () => {
    await mountTab()
    wrapper.vm.range = 'custom'
    await flushPromises()
    expect(wrapper.find('.custom-range').exists()).toBe(true)
    wrapper.vm.customDates = [new Date(2026, 10, 3), null]
    await flushPromises()
    expect(getOperationLogs).toHaveBeenCalledTimes(1)
    wrapper.vm.customDates = [new Date(2026, 10, 3), new Date(2026, 11, 1)]
    await flushPromises()
    expect(lastParams()).toEqual({
      page: 1,
      page_size: 10,
      start: '2026-11-03',
      end: '2026-12-01',
    })
  })

  it('opens an exam, and asks for the tab of anything else', async () => {
    const course = record({
      id: 4,
      action: 'update_course',
      target_type: 'course',
      target_id: 3,
      target_name: '舊課名',
      target_now: { name: '新課名', course_id: null },
      details: { changes: [{ field: 'name', old: '舊課名', new: '新課名' }] },
    })
    await mountTab([edited, course])
    const [examLink, courseLink] = wrapper.findAll('.log-link')
    expect(examLink.attributes('href')).toContain('/archive?course=3&archive=7')
    await examLink.trigger('click')
    expect(push).toHaveBeenCalledWith({ path: '/archive', query: { course: 3, archive: 7 } })
    await courseLink.trigger('click')
    expect(wrapper.emitted('find')).toEqual([['course', '新課名']])
    expect(wrapper.find('.p-dialog').exists()).toBe(false)
  })

  it('opens the details from the keyboard', async () => {
    await mountTab()
    await wrapper.find('button.log-time').trigger('click')
    await flushPromises()
    expect(wrapper.vm.opened.id).toBe(wrapper.vm.records[0].id)
  })

  it('shows an edit with its values and then only that exam', async () => {
    await mountTab()
    const dialog = await openRow(0)
    expect(dialog.find('.p-dialog-title').text()).toBe('修改考古題')
    expect(dialog.find('.log-details').text()).toContain('2026/12/23 14:31:08')
    expect(dialog.find('.log-details').text()).toContain('Chrome，Windows')
    const cells = dialog
      .findAll('.p-datatable-tbody tr')
      .map((row) => row.findAll('td').map((cell) => cell.text()))
    expect(cells).toEqual([
      ['學年', '2018', '2017'],
      ['類型', '期中考', '期末考'],
      ['附解答', '否', '是'],
      ['密碼', '—', '—'],
    ])

    await dialog.find('.log-link').trigger('click')
    expect(wrapper.emitted('find')).toEqual([['user', 'admin']])

    await openRow(0)
    wrapper.vm.action = 'login'
    await findButton('這份考古題的紀錄').trigger('click')
    await flushPromises()
    expect(lastParams()).toEqual({
      page: 1,
      page_size: 10,
      days: 7,
      target_type: 'archive',
      target_id: 7,
    })
    const search = wrapper.find('input[placeholder="搜尋對象"]')
    expect(search.element.value).toBe('計算機圖學概論 2017 final')

    // Typing makes it an ordinary search again
    await search.setValue('圖學')
    vi.advanceTimersByTime(300)
    await flushPromises()
    expect(lastParams()).toEqual({ page: 1, page_size: 10, days: 7, target: '圖學' })
  })

  it('shows why an upload failed and then only that user', async () => {
    await mountTab()
    const dialog = await openRow(1)
    expect(dialog.find('.log-details').text()).toContain('有附件未通過安全性掃描')
    expect(dialog.find('.scan-failed').text()).toBe('未通過')
    expect(dialog.text()).toContain('15 KB')

    await findButton('這位使用者的紀錄').trigger('click')
    await flushPromises()
    expect(lastParams()).toEqual({ page: 1, page_size: 10, days: 7, user_id: 5 })
  })

  it('offers no filter for a login without an account', async () => {
    await mountTab()
    const dialog = await openRow(2)
    expect(dialog.text()).toContain('登入方式')
    expect(dialog.find('.p-dialog-footer').exists()).toBe(false)
  })

  it('refreshes quietly when the tab is shown again', async () => {
    await mountTab()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getOperationLogs.mockRejectedValue(new Error('offline'))
    await wrapper.setProps({ active: false })
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(getOperationLogs).toHaveBeenCalledTimes(2)
    expect(addToast).not.toHaveBeenCalled()
    expect(rowTexts()).toHaveLength(3)

    wrapper.vm.action = 'login'
    await flushPromises()
    expect(addToast).toHaveBeenCalledTimes(1)
  })
})

describe('operation log texts', () => {
  const files = [{ name: 'a.pdf' }, { name: 'b.c', attachment: true }]

  it.each([
    [{ action: 'login', details: { provider: 'google' } }, 'Google'],
    [{ action: 'logout' }, '—'],
    [{ action: 'download', target_type: 'archive', file_count: 1 }, '—'],
    [{ action: 'download', target_type: 'course', file_count: 12 }, '12 份'],
    [{ action: 'download', details: { attachment: 'a.c' } }, '附件 a.c'],
    [{ action: 'upload_archive', details: { files } }, '附件 1 個'],
    [{ action: 'upload_archive', details: { files: files.slice(0, 1) } }, '—'],
    [{ action: 'create_course', details: { category: 'senior' } }, '大四課程'],
    [{ action: 'delete_course', details: { archives: ['a', 'b'] } }, '考古題 2 份'],
    [{ action: 'create_user', details: { is_admin: true } }, '管理員'],
    [
      { action: 'update_user', details: { changes: [{ field: 'is_admin', new: true }] } },
      '設為管理員',
    ],
  ])('summarizes %o', (values, text) => {
    expect(summarize(record(values))).toBe(text)
  })

  it('names the PDF when it is at fault', () => {
    const failed = record({
      action: 'upload_archive',
      success: false,
      details: { reason: 'File is not a valid PDF', files },
    })
    expect(summarize(failed)).toBe('a.pdf 不是有效的 PDF')
    expect(describeReason(failed)).toBe('檔案不是有效的 PDF')
    failed.details.reason = 'Something new'
    expect(summarize(failed)).toBe('Something new')
  })
})
