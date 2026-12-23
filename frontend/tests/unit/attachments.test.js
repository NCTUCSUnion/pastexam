import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const archiveServiceMock = vi.hoisted(() => ({ uploadAttachment: vi.fn() }))
const toastAddMock = vi.hoisted(() => vi.fn())
vi.mock('@/api', () => ({ archiveService: archiveServiceMock }))
vi.mock('primevue/usetoast', () => ({ useToast: () => ({ add: toastAddMock }) }))

const { attachmentIds, checkAttachments, hasProblem, uploadAttachments } =
  await import('@/utils/attachments')
const { default: AttachmentPicker } = await import('@/components/AttachmentPicker.vue')

const file = (name, size = 10) => ({ name, size })

describe('attachments', () => {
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

    const many = Array.from({ length: 21 }, (_, index) => file(`${index}.c`))
    expect(checkAttachments([], many).accepted).toHaveLength(20)
    expect(checkAttachments([], many).problems).toEqual(['20.c：最多 20 個附件'])
  })

  it('uploads the picked files and puts refused ones first', async () => {
    const kept = { id: 1, ...file('kept.c') }
    archiveServiceMock.uploadAttachment.mockImplementation(async ({ name }) => {
      if (name === 'virus.c') {
        throw { response: { status: 400, data: { detail: 'File contains malware' } } }
      }
      return { data: { id: 2, name, size: 10 } }
    })

    const files = await uploadAttachments([kept, file('virus.c'), file('new.c')], {
      archive_name: '線性代數 2025 midterm',
    })
    expect(files).toEqual([
      { ...file('virus.c'), problem: '未通過安全性掃描' },
      kept,
      { id: 2, ...file('new.c') },
    ])
    expect(hasProblem(files)).toBe(true)
    expect(attachmentIds(files.slice(1))).toBe('[1,2]')

    // The operation log shows both files as one upload
    const contexts = archiveServiceMock.uploadAttachment.mock.calls.map((call) => call[3])
    expect(contexts[0]).toMatchObject({ archive_name: '線性代數 2025 midterm' })
    expect(contexts[0].upload_key).toBeTruthy()
    expect(contexts[1]).toEqual(contexts[0])

    // Not the fault of the file, so it can be tried again
    archiveServiceMock.uploadAttachment.mockRejectedValueOnce({ response: { status: 503 } })
    await expect(uploadAttachments([file('new.c')])).rejects.toEqual({ response: { status: 503 } })
  })

  it('picks and removes files', async () => {
    const wrapper = mount(AttachmentPicker, {
      props: { modelValue: [file('q1.c')] },
      global: {
        stubs: {
          Button: { props: ['label'], template: '<button>{{ label }}</button>' },
          Dialog: {
            props: ['visible'],
            template:
              '<div v-if="visible"><slot name="header" /><slot /><slot name="footer" /></div>',
          },
        },
      },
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

    // The list is in a dialog of its own
    expect(wrapper.text()).toContain('2 個')
    expect(wrapper.text()).not.toContain('q1.c')
    await wrapper.findAll('button')[0].trigger('click')
    await wrapper.find('[aria-label="移除 q1.c"]').trigger('click')
    expect(wrapper.emitted('update:modelValue').at(-1)).toEqual([[file('q2.c')]])
  })
  it('counts files that were refused and opens the file chooser when there are none', async () => {
    const wrapper = mount(AttachmentPicker, {
      props: { modelValue: [{ ...file('v.c'), problem: '未通過安全性掃描' }, file('q.c')] },
      global: {
        stubs: {
          Button: { props: ['label'], template: '<button>{{ label }}</button>' },
          Dialog: true,
        },
      },
    })
    expect(wrapper.text()).toContain('2 個，1 個未通過')

    await wrapper.setProps({ modelValue: [] })
    const choose = vi.spyOn(wrapper.find('input[type="file"]').element, 'click')
    expect(wrapper.find('button').text()).toBe('新增附件')
    await wrapper.find('button').trigger('click')
    expect(choose).toHaveBeenCalled()
  })
})
