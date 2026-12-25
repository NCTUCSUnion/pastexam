import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import HomeView from '@/views/Home.vue'
import { highlightCode } from '@/utils/highlight'

const memeResponse = vi.hoisted(() => ({
  content: "console.log('Hello Vitest!')",
  language: 'javascript',
}))

const statisticsPayload = vi.hoisted(() => ({
  totalUsers: 120,
  totalDownloads: 45,
  onlineUsers: 7,
  totalArchives: 15,
  totalCourses: 8,
  activeToday: 3,
}))

const memeServiceMock = vi.hoisted(() => ({
  getRandomMeme: vi.fn(() => Promise.resolve({ data: memeResponse })),
}))

const statisticsServiceMock = vi.hoisted(() => ({
  getSystemStatistics: vi.fn(() => Promise.resolve({ data: { data: statisticsPayload } })),
}))

vi.mock('@/api', () => ({
  memeService: memeServiceMock,
  statisticsService: statisticsServiceMock,
}))

vi.mock('@/utils/highlight', () => ({
  highlightCode: vi.fn(() => memeResponse.content),
}))

// The background keeps asking for the next frame, so running every timer would never end
vi.mock('@/utils/letterField', () => ({ createLetterField: vi.fn(() => null) }))

describe('HomeView', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    memeServiceMock.getRandomMeme.mockReset()
    memeServiceMock.getRandomMeme.mockResolvedValue({ data: memeResponse })
    statisticsServiceMock.getSystemStatistics.mockReset()
    statisticsServiceMock.getSystemStatistics.mockResolvedValue({
      data: { success: true, data: statisticsPayload },
    })
  })

  afterEach(() => {
    vi.clearAllMocks()
    vi.useRealTimers()
  })

  it('links to the repository with the version it was built from', async () => {
    const version = async () => {
      vi.resetModules()
      const { default: View } = await import('@/views/Home.vue')
      const wrapper = mount(View)
      await flushPromises()
      const link = wrapper.get('a.repository-link')
      expect(link.attributes('href')).toBe('https://github.com/NCTUCSUnion/pastexam')
      return link.text()
    }
    expect(await version()).toBe('dev')
    vi.stubEnv('VITE_APP_VERSION', 'v3.0.0')
    expect(await version()).toBe('v3.0.0')
    vi.unstubAllEnvs()
  })

  it('renders fetched meme text and statistics', async () => {
    const wrapper = mount(HomeView)

    await flushPromises()
    vi.runAllTimers()
    await flushPromises()

    const languageBadge = wrapper.get('.language-badge')
    expect(languageBadge.text()).toBe(memeResponse.language)

    const codeBlock = wrapper.get('code')
    expect(codeBlock.html()).toContain('console.log')

    const statCards = wrapper.findAll('.stat-card')
    expect(statCards.length).toBe(6)
    expect(statCards[0].text()).toContain('使用者總數')
    expect(statCards[0].text()).toContain(String(statisticsPayload.totalUsers))
  })

  it('highlights once and types the highlighted code out', async () => {
    highlightCode.mockImplementationOnce(
      () => '<span class="hljs-built_in">console</span>.<span class="hljs-title">log</span>(1)'
    )
    memeServiceMock.getRandomMeme.mockResolvedValueOnce({
      data: { content: 'console.log(1)', language: 'javascript' },
    })

    const wrapper = mount(HomeView)
    await flushPromises()
    await vi.dynamicImportSettled()
    await flushPromises()

    const code = wrapper.get('code').element
    vi.advanceTimersByTime(30 * 9)
    expect(code.textContent).toBe('console.l')
    expect(code.querySelector('.hljs-built_in').textContent).toBe('console')

    vi.runAllTimers()
    expect(code.innerHTML).toBe(
      '<span class="hljs-built_in">console</span>.<span class="hljs-title">log</span>(1)'
    )
    expect(highlightCode).toHaveBeenCalledTimes(1)
    expect(highlightCode).toHaveBeenCalledWith('console.log(1)', 'javascript')
  })

  it('requests the meme and the statistics at the same time', async () => {
    let resolveMeme
    memeServiceMock.getRandomMeme.mockImplementationOnce(
      () => new Promise((resolve) => (resolveMeme = resolve))
    )
    mount(HomeView)
    await flushPromises()
    expect(statisticsServiceMock.getSystemStatistics).toHaveBeenCalled()
    resolveMeme({ data: memeResponse })
    await flushPromises()
  })

  it('falls back to default meme when API returns invalid payload', async () => {
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    memeServiceMock.getRandomMeme.mockResolvedValueOnce({ data: { content: null } })

    const wrapper = mount(HomeView)
    await flushPromises()
    vi.runAllTimers()
    await flushPromises()

    expect(wrapper.vm.selectedMeme.code).toContain('API connection failed')
    expect(consoleErrorSpy).toHaveBeenCalledWith('Invalid API response format:', { content: null })

    consoleErrorSpy.mockRestore()
  })

  it('handles meme fetch failures gracefully', async () => {
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    memeServiceMock.getRandomMeme.mockRejectedValueOnce(new Error('network'))

    const wrapper = mount(HomeView)
    await flushPromises()
    vi.runAllTimers()
    await flushPromises()

    expect(wrapper.vm.selectedMeme.code).toContain('API connection failed')
    expect(wrapper.vm.selectedMeme.language).toBe('javascript')
    expect(consoleErrorSpy).toHaveBeenLastCalledWith('Error fetching meme:', expect.any(Error))

    consoleErrorSpy.mockRestore()
  })

  it('uses NaN placeholders when statistics fetching fails', async () => {
    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    statisticsServiceMock.getSystemStatistics.mockRejectedValueOnce(new Error('stats'))

    const wrapper = mount(HomeView)
    await flushPromises()
    vi.runAllTimers()
    await flushPromises()

    expect(wrapper.vm.statisticValues.totalUsers).toBe('NaN')
    expect(wrapper.vm.statisticValues.totalDownloads).toBe('NaN')
    expect(wrapper.vm.statsLoaded).toBe(true)
    expect(consoleErrorSpy).toHaveBeenLastCalledWith(
      'Error fetching statistics:',
      expect.any(Error)
    )

    consoleErrorSpy.mockRestore()
  })
})
