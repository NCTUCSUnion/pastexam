import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import SystemStatusTab from '@/components/SystemStatusTab.vue'

const getSystemStatus = vi.hoisted(() => vi.fn())
const checkSystem = vi.hoisted(() => vi.fn())
const addToast = vi.hoisted(() => vi.fn())

vi.mock('@/api', () => ({ getSystemStatus, checkSystem }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: addToast }) }))

const days = [...Array(28).fill(null), true, false]
const checked_at = '2026-12-23T06:35:00Z'

const status = {
  items: [
    {
      item: 'nycu_login',
      status: 'unreachable',
      detail: '逾時未回應',
      since: '2026-12-23T06:20:00Z',
      checked_at,
      days,
    },
    {
      item: 'backup',
      status: 'error',
      detail: '上次備份於 2026/12/01 04:00',
      since: '2026-12-09T20:00:00Z',
      checked_at: '2026-12-22T06:35:00Z',
      days,
    },
    { item: 'virus_scan', status: 'disabled', detail: '未設定', since: null, checked_at, days: [] },
    { item: 'storage', status: null, detail: null, since: null, checked_at: null, days: [] },
  ],
  incidents: [
    ['2026-12-23T06:20:00Z', null],
    ['2026-12-19T18:11:00Z', '2026-12-19T18:29:00Z'],
    ['2026-12-18T00:00:00Z', '2026-12-18T03:05:00Z'],
    ['2026-12-10T00:00:00Z', '2026-12-12T01:00:00Z'],
  ].map(([started_at, ended_at], id) => ({
    id,
    item: 'nycu_login',
    status: 'unreachable',
    started_at,
    ended_at,
  })),
}

let wrapper

async function mountTab() {
  wrapper = mount(SystemStatusTab, { global: { plugins: [PrimeVue] } })
  await flushPromises()
}

const rows = (index) => {
  const table = wrapper.findAll('.p-datatable')[index]
  return table
    .findAll('.p-datatable-tbody tr')
    .map((row) => row.findAll('td').map((cell) => cell.text()))
}

const clickCheck = async () => {
  await wrapper.find('button').trigger('click')
  await flushPromises()
}

describe('SystemStatusTab', () => {
  beforeEach(() => {
    vi.useFakeTimers({ now: new Date('2026-12-23T07:00:00Z'), toFake: ['Date'] })
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getSystemStatus.mockResolvedValue({ data: status })
  })

  afterEach(() => {
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('shows every item, its days and the latest trouble', async () => {
    await mountTab()
    expect(rows(0)).toEqual([
      ['NYCU 登入', '無法連線', '', '14:20 起逾時未回應', '14:35'],
      ['備份', '異常', '', '上次備份於 2026/12/01 04:00', '12/22 14:35'],
      ['病毒掃描', '未啟用', '', '未設定', '14:35'],
      ['檔案儲存', '—', '', '—', '—'],
    ])
    const strip = wrapper.find('.days')
    expect(strip.attributes('aria-label')).toBe('1 天有異常')
    expect(strip.findAll('.unknown')).toHaveLength(28)
    expect(
      strip
        .findAll('i')
        .slice(-2)
        .map((day) => day.classes())
    ).toEqual([['good'], ['bad']])
    expect(rows(1)).toEqual([
      ['2026/12/23 14:20', 'NYCU 登入', '無法連線', '尚未恢復'],
      ['2026/12/20 02:11', 'NYCU 登入', '無法連線', '18 分鐘'],
      ['2026/12/18 08:00', 'NYCU 登入', '無法連線', '3 小時 5 分鐘'],
      ['2026/12/10 08:00', 'NYCU 登入', '無法連線', '2 天 1 小時'],
    ])
  })

  it('says that loading failed instead of showing no trouble', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    getSystemStatus.mockRejectedValueOnce(new Error('offline'))
    await mountTab()
    expect(wrapper.text()).toContain('無法載入系統狀態')
    expect(wrapper.text()).not.toContain('最近異常')
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('最近異常')
  })

  it('checks again on request', async () => {
    await mountTab()
    checkSystem.mockResolvedValue({ data: { items: [], incidents: [] } })
    await clickCheck()
    expect(rows(1)).toEqual([['無']])

    checkSystem.mockRejectedValue({ response: { status: 429 } })
    await clickCheck()
    expect(addToast.mock.lastCall[0].detail).toBe('檢查次數過多，請稍後再試')
  })

  it('loads again when the tab is shown again', async () => {
    await mountTab()
    await wrapper.setProps({ active: false })
    expect(getSystemStatus).toHaveBeenCalledTimes(1)
    getSystemStatus.mockRejectedValue(new Error('offline'))
    await wrapper.setProps({ active: true })
    await flushPromises()
    expect(getSystemStatus).toHaveBeenCalledTimes(2)
    expect(addToast).toHaveBeenCalledTimes(1)
    // What was shown stays
    expect(rows(0)).toHaveLength(4)
  })
})
