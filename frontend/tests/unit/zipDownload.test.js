import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const saveBytesMock = vi.hoisted(() => vi.fn())
const downloadZipMock = vi.hoisted(() => vi.fn())
vi.mock('@/utils/download', () => ({ saveBytes: saveBytesMock }))
vi.mock('client-zip', () => ({ downloadZip: downloadZipMock }))

const { downloadAsZip } = await import('@/utils/zipDownload')

const file = (name, url = name) => ({ name, url })

describe('downloadAsZip', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    downloadZipMock.mockReturnValue({ blob: async () => 'zip' })
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => ({ ok: url !== 'gone', status: 404, blob: async () => `<${url}>` }))
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('packs the files under safe and unique names', async () => {
    const onProgress = vi.fn()
    const failed = await downloadAsZip(
      [file('2024_A/B_final.pdf', '1'), file('x.pdf', '2'), file('x.pdf', '3')],
      'C++: 程式.zip',
      { onProgress }
    )
    expect(failed).toEqual([])
    expect(downloadZipMock).toHaveBeenCalledWith([
      { name: '2024_A_B_final.pdf', input: '<1>' },
      { name: 'x.pdf', input: '<2>' },
      { name: 'x (2).pdf', input: '<3>' },
    ])
    expect(onProgress).toHaveBeenLastCalledWith(3)
    expect(saveBytesMock).toHaveBeenCalledWith('zip', 'C++_ 程式.zip', 'application/zip')
  })

  it('puts files with a folder into it', async () => {
    const inFolder = (name) => ({ ...file(name), folder: '2024_A/B_附件' })
    await downloadAsZip([file('q1.c'), inFolder('q1.c'), inFolder('../q1.c')], 'z.zip')
    expect(downloadZipMock.mock.calls[0][0].map((entry) => entry.name)).toEqual([
      'q1.c',
      '2024_A_B_附件/q1.c',
      '2024_A_B_附件/.._q1.c',
    ])
  })

  it('leaves out files that fail and saves nothing when all do', async () => {
    expect(await downloadAsZip([file('a.pdf'), file('b.pdf', 'gone')], 'z.zip')).toEqual([
      file('b.pdf', 'gone'),
    ])
    expect(downloadZipMock.mock.calls[0][0]).toHaveLength(1)

    saveBytesMock.mockClear()
    expect(await downloadAsZip([file('b.pdf', 'gone')], 'z.zip')).toEqual([file('b.pdf', 'gone')])
    expect(saveBytesMock).not.toHaveBeenCalled()
  })

  it('stops without saving when cancelled', async () => {
    const abort = new AbortController()
    fetch.mockImplementation(async () => {
      abort.abort()
      throw new Error('aborted')
    })
    await expect(
      downloadAsZip([file('a.pdf')], 'z.zip', { signal: abort.signal })
    ).rejects.toThrow()
    expect(saveBytesMock).not.toHaveBeenCalled()
  })
})
