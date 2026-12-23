import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import PrimeVue from 'primevue/config'
import NotificationSettingsDialog from '@/components/NotificationSettingsDialog.vue'
import { usePush } from '@/utils/usePush'

const toastAdd = vi.hoisted(() => vi.fn())
const pushService = vi.hoisted(() => ({
  getState: vi.fn(),
  saveDevice: vi.fn(async () => {}),
  removeDevice: vi.fn(async () => {}),
  unsubscribeCourse: vi.fn(async () => {}),
}))
const webPush = vi.hoisted(() => ({
  getPushSupport: vi.fn(),
  requestPushPermission: vi.fn(),
  getPushSubscription: vi.fn(),
  isSubscribedWith: vi.fn(),
  subscribeBrowser: vi.fn(),
}))

vi.mock('@/api', () => ({ pushService }))
vi.mock('@/utils/webPush', () => webPush)
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAdd }) }))

const SUBSCRIPTION = {
  endpoint: 'https://fcm.googleapis.com/abc',
  toJSON: () => ({ endpoint: 'https://fcm.googleapis.com/abc', keys: { p256dh: 'p', auth: 'a' } }),
  unsubscribe: vi.fn(),
}
const COURSES = [
  { id: 1, name: '微積分' },
  { id: 2, name: '線性代數' },
]
const ALL_ON = { announcement: true, course_exam: true, report_result: true }

// `enabled`: whether this device already gets notifications
async function open({ enabled = false, publicKey = 'key', courses = [] } = {}) {
  webPush.getPushSubscription.mockResolvedValue(enabled ? SUBSCRIPTION : null)
  webPush.isSubscribedWith.mockReturnValue(enabled)
  pushService.getState.mockResolvedValue({
    data: { public_key: publicKey, preferences: enabled ? ALL_ON : null, courses },
  })
  const wrapper = mount(NotificationSettingsDialog, {
    props: { visible: true },
    global: {
      plugins: [PrimeVue],
      stubs: {
        Dialog: { template: '<div><slot name="header" /><slot /><slot name="footer" /></div>' },
      },
    },
  })
  await flushPromises()
  const input = (id) => wrapper.find(`#${id}`)
  return {
    wrapper,
    device: input('push-device'),
    types: [input('push-announcement'), input('push-course_exam'), input('push-report_result')],
    async press(label) {
      await wrapper
        .findAll('button')
        .find((button) => button.text() === label)
        .trigger('click')
      await flushPromises()
    },
    async toggle(field) {
      await field.trigger('change')
      await flushPromises()
    },
  }
}

const isClosed = (wrapper) => wrapper.emitted('update:visible')?.at(-1)[0] === false

describe('NotificationSettingsDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    usePush().reset()
    webPush.getPushSupport.mockReturnValue('supported')
    webPush.requestPushPermission.mockResolvedValue('granted')
    webPush.subscribeBrowser.mockResolvedValue(SUBSCRIPTION)
  })

  it('asks for the permission at once but only saves on 儲存', async () => {
    const { wrapper, device, types, toggle, press } = await open()
    expect(device.element.checked).toBe(false)
    expect(types.map((type) => type.element.disabled)).toEqual([true, true, true])
    expect(wrapper.text()).not.toContain('訂閱的課程')

    await toggle(device)
    expect(webPush.requestPushPermission).toHaveBeenCalledTimes(1)
    expect(device.element.checked).toBe(true)
    expect(types.map((type) => type.element.disabled)).toEqual([false, false, false])
    expect(webPush.subscribeBrowser).not.toHaveBeenCalled()

    await toggle(types[0])
    await press('儲存')
    expect(webPush.subscribeBrowser).toHaveBeenCalledWith('key')
    expect(pushService.saveDevice).toHaveBeenCalledWith(SUBSCRIPTION.toJSON(), {
      announcement: false,
      course_exam: true,
      report_result: true,
    })
    expect(isClosed(wrapper)).toBe(true)
  })

  it('goes back off with a notice when the browser denies it', async () => {
    webPush.requestPushPermission.mockResolvedValue('denied')
    const { wrapper, device, toggle } = await open()
    await toggle(device)
    expect(device.element.checked).toBe(false)
    expect(wrapper.text()).toContain('瀏覽器已封鎖本網站的通知，請至瀏覽器的網站設定改為允許。')
  })

  it('goes back off without a notice when the question is dismissed', async () => {
    webPush.requestPushPermission.mockResolvedValue('default')
    const { wrapper, device, toggle } = await open()
    await toggle(device)
    expect(device.element.checked).toBe(false)
    expect(wrapper.text()).not.toContain('瀏覽器')
  })

  it.each([
    ['install', 'key', '請先將網站加入主畫面，再從主畫面開啟並啟用通知。'],
    ['unsupported', 'key', '這個瀏覽器不支援推播通知。'],
    ['supported', null, '系統目前未啟用推播通知。'],
    ['install', null, '系統目前未啟用推播通知。'],
  ])('cannot be turned on with support "%s" and key %s', async (support, publicKey, notice) => {
    webPush.getPushSupport.mockReturnValue(support)
    const { wrapper, device } = await open({ publicKey })
    expect(device.element.disabled).toBe(true)
    expect(device.element.checked).toBe(false)
    expect(wrapper.text()).toContain(notice)
  })

  it('turns this device off on 儲存', async () => {
    const { device, toggle, press } = await open({ enabled: true })
    expect(device.element.checked).toBe(true)
    await toggle(device)
    expect(pushService.removeDevice).not.toHaveBeenCalled()
    await press('儲存')
    expect(pushService.removeDevice).toHaveBeenCalledWith(SUBSCRIPTION.endpoint)
    expect(SUBSCRIPTION.unsubscribe).toHaveBeenCalled()
    expect(usePush().state.preferences).toBeNull()
  })

  it('removes courses on 儲存 and not on 取消', async () => {
    const first = await open({ courses: COURSES })
    expect(first.wrapper.text()).toContain('訂閱的課程')
    await first.wrapper.find('[aria-label="取消訂閱 微積分"]').trigger('click')
    expect(first.wrapper.text()).not.toContain('微積分')
    await first.press('取消')
    expect(isClosed(first.wrapper)).toBe(true)
    expect(pushService.unsubscribeCourse).not.toHaveBeenCalled()

    const second = await open({ courses: COURSES })
    expect(second.wrapper.text()).toContain('微積分')
    await second.wrapper.find('[aria-label="取消訂閱 微積分"]').trigger('click')
    await second.press('儲存')
    expect(pushService.unsubscribeCourse.mock.calls).toEqual([[1]])
    expect(usePush().state.courses).toEqual([COURSES[1]])
    // The device was off and stays off
    expect(pushService.saveDevice).not.toHaveBeenCalled()
    expect(pushService.removeDevice).not.toHaveBeenCalled()
  })

  it('stays open when saving fails', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    pushService.saveDevice.mockRejectedValueOnce(new Error('offline'))
    const { wrapper, press } = await open({ enabled: true })
    await press('儲存')
    expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({ severity: 'error' }))
    expect(wrapper.emitted('update:visible')).toBeUndefined()
  })

  it('closes when the settings cannot be loaded', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    pushService.getState.mockRejectedValue(new Error('offline'))
    const wrapper = mount(NotificationSettingsDialog, {
      props: { visible: true },
      global: { plugins: [PrimeVue], stubs: { Dialog: true } },
    })
    await flushPromises()
    expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({ summary: '載入失敗' }))
    expect(isClosed(wrapper)).toBe(true)
  })
})
