import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const archiveServiceMock = vi.hoisted(() => ({ addAttachment: vi.fn(), deleteAttachment: vi.fn() }))
const toastAddMock = vi.hoisted(() => vi.fn())
vi.mock('@/api', () => ({ archiveService: archiveServiceMock }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAddMock }) }))

const { checkAttachments, saveAttachments } = await import('@/utils/attachments')
const { default: AttachmentPicker } = await import('@/components/AttachmentPicker.vue')

const file = (name, size = 10) => ({ name, size })

describe('attachments', () => {
  beforeEach(() => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    archiveServiceMock.addAttachment.mockImplementation(async (_course, _archive, { name }) => ({
      data: { id: `new-${name}`, name, size: 10 },
    }))
    archiveServiceMock.deleteAttachment.mockResolvedValue({})
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.clearAllMocks()
  })

  it('says why files cannot be added', () => {
    const big = 10 * 1024 * 1024 + 1
    const { accepted, problems } = checkAttachments(
      [file('q1.c')],
      [file('Q1.C'), file('q2.H'), file('x.exe'), file('b.txt', big), file('e.txt', 0)]
    )
    expect(accepted).toEqual([file('q2.H')])
    expect(problems).toEqual([
      'Q1.C：已經有同名的附件',
      'x.exe：不支援這種檔案',
      'b.txt：檔案超過 10MB 上限',
      'e.txt：檔案是空的',
    ])

    const many = Array.from({ length: 11 }, (_, index) => file(`${index}.c`))
    expect(checkAttachments([], many).accepted).toHaveLength(10)
    expect(checkAttachments([], many).problems).toEqual(['10.c：最多 10 個附件'])
  })

  it('deletes removed attachments first, then adds new ones and goes on after a failure', async () => {
    const kept = { id: 1, ...file('kept.c') }
    const removed = { id: 2, ...file('removed.c') }
    const stuck = { id: 3, ...file('stuck.c') }
    archiveServiceMock.deleteAttachment.mockImplementation(async (_course, _archive, id) => {
      if (id === 3) throw new Error('offline')
      return {}
    })
    archiveServiceMock.addAttachment.mockRejectedValueOnce({
      response: { status: 400, data: { detail: 'File contains malware' } },
    })

    const { attachments, problems } = await saveAttachments(
      'c1',
      'a1',
      [kept, file('virus.c'), file('new.c')],
      { saved: [kept, removed, stuck] }
    )
    expect(attachments.map(({ name }) => name)).toEqual(['kept.c', 'stuck.c', 'new.c'])
    expect(problems).toEqual([
      'stuck.c：發生錯誤，請稍後再試',
      'virus.c：檔案未通過安全性掃描，無法上傳',
    ])
    expect(archiveServiceMock.deleteAttachment).toHaveBeenCalledWith('c1', 'a1', 2)
  })

  it('picks and removes files', async () => {
    const wrapper = mount(AttachmentPicker, {
      props: { modelValue: [file('q1.c')] },
      global: { stubs: { Button: { template: '<button><slot /></button>' } } },
    })
    const input = wrapper.find('input[type="file"]')
    Object.defineProperty(input.element, 'files', { value: [file('q2.c'), file('x.exe')] })
    await input.trigger('change')
    expect(
      wrapper
        .emitted('update:modelValue')
        .at(-1)[0]
        .map(({ name }) => name)
    ).toEqual(['q1.c', 'q2.c'])
    expect(toastAddMock).toHaveBeenCalledWith(
      expect.objectContaining({ detail: 'x.exe：不支援這種檔案' })
    )

    await wrapper.find('[aria-label="移除 q1.c"]').trigger('click')
    expect(wrapper.emitted('update:modelValue').at(-1)).toEqual([[file('q2.c')]])
  })
})
