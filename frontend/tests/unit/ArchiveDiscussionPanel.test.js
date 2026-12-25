import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const sockets = vi.hoisted(() => [])

const discussionToastAddMock = vi.hoisted(() => vi.fn())

vi.mock('primevue/usetoast', () => ({
  useToast: () => ({ add: discussionToastAddMock }),
}))

vi.mock('@/api', () => ({
  discussionService: {
    openArchiveDiscussionWebSocket: vi.fn(() => {
      const ws = {
        readyState: 1,
        send: vi.fn(),
        close: vi.fn(),
      }
      sockets.push(ws)
      return ws
    }),
    deleteArchiveMessage: vi.fn(),
  },
  userService: {
    updateMyNickname: vi.fn(),
  },
}))

vi.mock('@/utils/auth', () => ({
  getCurrentUser: () => ({ id: 1, is_admin: false }),
}))

vi.mock('@/utils/analytics', () => ({
  trackEvent: vi.fn(),
  EVENTS: { DISCUSSION_SEND_MESSAGE: 'discussion-send-message' },
}))

import ArchiveDiscussionPanel from '@/components/ArchiveDiscussionPanel.vue'
import { discussionService } from '@/api'

const ButtonStub = {
  props: ['label'],
  emits: ['click'],
  template: '<button @click="$emit(\'click\')">{{ label }}<slot /></button>',
}

const TextareaStub = {
  props: ['modelValue'],
  emits: ['update:modelValue'],
  template:
    '<textarea :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
}

const mountPanel = () =>
  mount(ArchiveDiscussionPanel, {
    props: { courseId: 1, archiveId: 2, enabled: true },
    global: {
      provide: { toast: { add: vi.fn() } },
      stubs: {
        Button: ButtonStub,
        Textarea: TextareaStub,
        Dialog: true,
        ProgressSpinner: true,
        InputText: true,
        Checkbox: true,
      },
    },
  })

const lastSocket = () => sockets[sockets.length - 1]

const receive = async (ws, data) => {
  await ws.onmessage({ data: JSON.stringify(data) })
  await flushPromises()
}

const message = (id, userId = 2, content = `msg ${id}`) => ({
  id,
  archive_id: 2,
  user_id: userId,
  user_name: `user ${userId}`,
  content,
  created_at: '2026-11-13T00:00:00Z',
})

describe('ArchiveDiscussionPanel', () => {
  beforeEach(() => {
    sockets.length = 0
    vi.useRealTimers()
  })

  it('shows a reconnect prompt instead of the empty state when history never arrives', async () => {
    const wrapper = mountPanel()
    await flushPromises()
    const ws = lastSocket()

    ws.onclose({ code: 4401 })
    await flushPromises()

    expect(wrapper.text()).toContain('無法連線到討論區')
    expect(wrapper.text()).not.toContain('還沒有人發起討論')

    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('重新連線'))
      .trigger('click')
    expect(sockets.length).toBe(2)
  })

  it('gives up on a discussion the server refuses', async () => {
    vi.useFakeTimers()
    discussionToastAddMock.mockClear()
    mountPanel()
    await flushPromises()
    // The server accepts the socket before it closes it
    lastSocket().onopen()
    lastSocket().onclose({ code: 1008 })
    await vi.advanceTimersByTimeAsync(60_000)
    expect(sockets.length).toBe(1)
    expect(discussionToastAddMock).toHaveBeenCalledTimes(1)
  })

  it('stops reconnecting when the history never arrives', async () => {
    vi.useFakeTimers()
    mountPanel()
    await flushPromises()
    for (let i = 0; i < 20; i += 1) {
      lastSocket().onopen()
      lastSocket().onclose({ code: 1006 })
      await vi.advanceTimersByTimeAsync(10_000)
    }
    expect(sockets.length).toBe(7)
  })

  it('replaces a socket that ended with the access token without showing it', async () => {
    const wrapper = mountPanel()
    await flushPromises()
    const first = lastSocket()
    first.onopen()
    await receive(first, { type: 'history', messages: [message(1)] })

    first.onclose({ code: 4401 })
    await wrapper.vm.$nextTick()
    expect(wrapper.text()).toContain('msg 1')
    expect(wrapper.text()).not.toContain('無法連線到討論區')
    expect(wrapper.find('textarea').attributes('disabled')).toBeUndefined()
    await flushPromises()
    expect(sockets.length).toBe(2)

    // What was posted in between comes with the new history, or before it
    const second = lastSocket()
    second.onopen()
    await receive(second, { type: 'message', message: message(3) })
    await receive(second, { type: 'history', messages: [message(1), message(2)] })
    const text = wrapper.text()
    expect(['msg 1', 'msg 2', 'msg 3'].map((m) => text.split(m).length - 1)).toEqual([1, 1, 1])
  })

  it('shows the empty state once history is loaded', async () => {
    const wrapper = mountPanel()
    await flushPromises()

    await receive(lastSocket(), { type: 'history', messages: [] })

    expect(wrapper.text()).toContain('還沒有人發起討論')
  })

  it('restores the draft when the server rejects the message', async () => {
    const wrapper = mountPanel()
    await flushPromises()
    const ws = lastSocket()
    ws.onopen()
    await receive(ws, { type: 'history', messages: [] })

    const textarea = wrapper.find('textarea')
    await textarea.setValue('my long answer')
    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('送出'))
      .trigger('click')
    expect(ws.send).toHaveBeenCalledTimes(1)
    expect(textarea.element.value).toBe('')

    await receive(ws, { type: 'error', code: 'rate_limited', detail: 'too fast' })

    expect(textarea.element.value).toBe('my long answer')
  })

  describe('when the connection is lost right after sending', () => {
    // Sends `texts`, loses the connection and connects again
    const sendAndReconnect = async (texts, { code = 1006, history = [], typed = '' } = {}) => {
      vi.useFakeTimers()
      const wrapper = mountPanel()
      await flushPromises()
      const first = lastSocket()
      first.onopen()
      await receive(first, { type: 'history', messages: [message(1, 1, 'thanks')] })
      const textarea = wrapper.find('textarea')
      const button = wrapper.findAll('button').find((b) => b.text().includes('送出'))
      for (const text of texts) {
        await textarea.setValue(text)
        await button.trigger('click')
      }
      expect(first.send).toHaveBeenCalledTimes(texts.length)
      await textarea.setValue(typed)
      first.onclose({ code })
      await vi.advanceTimersByTimeAsync(500)
      expect(sockets.length).toBe(2)
      const second = lastSocket()
      second.onopen()
      await receive(second, {
        type: 'history',
        messages: [message(1, 1, 'thanks'), ...history],
      })
      return { textarea, button, second }
    }

    it.each([1006, 4401])('hands back what did not arrive (code %i)', async (code) => {
      // The same words were sent before, which is not this message
      const { textarea } = await sendAndReconnect(['thanks'], { code })
      expect(textarea.element.value).toBe('thanks')
    })

    it('hands back nothing that did arrive', async () => {
      const { textarea } = await sendAndReconnect([' first ', 'second'], {
        history: [message(2, 1, 'first'), message(3, 2, 'second')],
      })
      // The other one with these words is from another user
      expect(textarea.element.value).toBe('second')
    })

    it('keeps what was typed since', async () => {
      const { textarea } = await sendAndReconnect(['lost'], { typed: 'next' })
      expect(textarea.element.value).toBe('lost\nnext')
    })

    it('hands it back once, and not while it is on its way again', async () => {
      const { textarea, button, second } = await sendAndReconnect(['lost'])
      await button.trigger('click')
      expect(second.send).toHaveBeenCalledTimes(1)
      await receive(second, { type: 'history', messages: [] })
      expect(textarea.element.value).toBe('')
      await receive(second, { type: 'message', message: message(2, 1, 'lost') })

      second.onclose({ code: 1006 })
      await vi.advanceTimersByTimeAsync(500)
      await receive(lastSocket(), { type: 'history', messages: [] })
      expect(textarea.element.value).toBe('')
    })
  })

  it('does not hand a lost message to another exam', async () => {
    const wrapper = mountPanel()
    await flushPromises()
    lastSocket().onopen()
    await receive(lastSocket(), { type: 'history', messages: [] })
    await wrapper.find('textarea').setValue('about this exam')
    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('送出'))
      .trigger('click')

    await wrapper.setProps({ archiveId: 3 })
    await flushPromises()
    await receive(lastSocket(), { type: 'history', messages: [] })
    expect(wrapper.find('textarea').element.value).toBe('')
  })

  it('ignores duplicate messages and keeps them ordered by id', async () => {
    const wrapper = mountPanel()
    await flushPromises()
    const ws = lastSocket()
    await receive(ws, { type: 'history', messages: [message(1), message(3)] })

    await receive(ws, { type: 'message', message: message(3) })
    await receive(ws, { type: 'message', message: message(2) })

    const texts = wrapper.text()
    expect(texts.match(/msg 3/g)).toHaveLength(1)
    expect(texts.indexOf('msg 1')).toBeLessThan(texts.indexOf('msg 2'))
    expect(texts.indexOf('msg 2')).toBeLessThan(texts.indexOf('msg 3'))
  })

  it('keeps messages that arrive before the history, once each and in order', async () => {
    const wrapper = mountPanel()
    await flushPromises()
    const ws = lastSocket()

    // Broadcast while the server was reading the history: 2 made it into the
    // history too, 3 did not, and 1 was deleted after it was read
    await receive(ws, { type: 'message', message: message(3) })
    await receive(ws, { type: 'message', message: message(2) })
    await receive(ws, { type: 'delete', message_id: 1 })
    await receive(ws, { type: 'history', messages: [message(1), message(2)] })

    const texts = wrapper.text()
    expect(texts).not.toContain('msg 1')
    expect(texts.match(/msg 2/g)).toHaveLength(1)
    expect(texts.match(/msg 3/g)).toHaveLength(1)
    expect(texts.indexOf('msg 2')).toBeLessThan(texts.indexOf('msg 3'))
  })

  it("takes the user's own name from the history instead of /users/me", async () => {
    const wrapper = mountPanel()
    await flushPromises()
    const ws = lastSocket()
    await receive(ws, {
      type: 'history',
      messages: [],
      me: { nickname: 'Nick', name: 'student01' },
    })

    // A message of this user shows the nickname from the history frame
    await receive(ws, { type: 'message', message: { ...message(5, 1), user_name: 'other' } })
    expect(wrapper.text()).toContain('Nick')
  })

  it('says why a message cannot be deleted when the exam was moved or deleted', async () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const wrapper = mountPanel()
    await flushPromises()
    await receive(lastSocket(), { type: 'history', messages: [message(1, 1)] })

    for (const [reason, detail] of [
      ['Archive not found', '這份考古題可能已被移動或刪除'],
      ['Message not found', '無法刪除訊息，請稍後再試'],
    ]) {
      discussionService.deleteArchiveMessage.mockRejectedValueOnce({
        response: { status: 404, data: { detail: reason } },
      })
      await wrapper.vm.deleteMessage(message(1, 1))
      expect(discussionToastAddMock).toHaveBeenLastCalledWith(
        expect.objectContaining({ summary: '刪除失敗', detail })
      )
    }
    consoleSpy.mockRestore()
  })

  it('retries when the ticket cannot be fetched', async () => {
    vi.useFakeTimers()
    discussionService.openArchiveDiscussionWebSocket.mockRejectedValueOnce(new Error('network'))
    mountPanel()
    await flushPromises()
    expect(sockets.length).toBe(0)

    // The next attempt asks for a fresh ticket and connects
    vi.advanceTimersByTime(500)
    await flushPromises()
    expect(sockets.length).toBe(1)
    vi.useRealTimers()
  })

  it('does not open a socket after it is closed while the ticket was on its way', async () => {
    let resolveSocket
    discussionService.openArchiveDiscussionWebSocket.mockImplementationOnce(
      () => new Promise((resolve) => (resolveSocket = resolve))
    )
    const wrapper = mountPanel()
    await flushPromises()
    wrapper.unmount()

    const late = { readyState: 1, send: vi.fn(), close: vi.fn() }
    resolveSocket(late)
    await flushPromises()
    expect(late.close).toHaveBeenCalled()
    expect(late.onmessage).toBeUndefined()
  })
})
