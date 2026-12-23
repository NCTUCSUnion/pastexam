import { describe, it, expect, vi, afterEach } from 'vitest'
import { notifyError } from '@/utils/notifyError'

describe('notifyError', () => {
  afterEach(() => vi.restoreAllMocks())

  it('logs the error and shows an error toast', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const toast = { add: vi.fn() }
    const error = new Error('boom')

    notifyError(toast, error, { log: 'Load failed:', summary: '載入失敗', detail: '請稍後再試' })

    expect(consoleSpy).toHaveBeenCalledWith('Load failed:', error)
    expect(toast.add).toHaveBeenCalledWith({
      severity: 'error',
      summary: '載入失敗',
      detail: '請稍後再試',
      life: 3000,
    })
  })

  it('keeps a custom toast duration', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const toast = { add: vi.fn() }
    notifyError(toast, new Error('x'), { log: 'x', summary: 's', detail: 'd', life: 8000 })
    expect(toast.add).toHaveBeenCalledWith(expect.objectContaining({ life: 8000 }))
  })

  it('logs but shows no toast for an expired session', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const toast = { add: vi.fn() }
    const error = { response: { status: 401 } }

    notifyError(toast, error, { log: 'Load failed:', summary: 's', detail: 'd' })

    expect(consoleSpy).toHaveBeenCalledWith('Load failed:', error)
    expect(toast.add).not.toHaveBeenCalled()
  })
})
