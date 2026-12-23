import { describe, it, expect, afterEach, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { useBreakpoint, DESKTOP_MEDIA_QUERY } from '@/utils/useBreakpoint.js'

function mountProbe() {
  let state
  const Probe = defineComponent({
    setup() {
      state = useBreakpoint()
      return () => h('div')
    },
  })
  const wrapper = mount(Probe)
  return { wrapper, state }
}

describe('useBreakpoint', () => {
  const originalMatchMedia = window.matchMedia
  const originalWidth = window.innerWidth

  afterEach(() => {
    window.matchMedia = originalMatchMedia
    Object.defineProperty(window, 'innerWidth', { value: originalWidth, configurable: true })
  })

  it('follows the desktop media query as it changes', async () => {
    const listeners = new Set()
    let matches = false
    window.matchMedia = vi.fn((query) => ({
      get matches() {
        return query === DESKTOP_MEDIA_QUERY && matches
      },
      addEventListener: (_type, fn) => listeners.add(fn),
      removeEventListener: (_type, fn) => listeners.delete(fn),
    }))

    const { wrapper, state } = mountProbe()
    expect(state.isMobile.value).toBe(true)

    matches = true
    listeners.forEach((fn) => fn())
    await nextTick()
    expect(state.isDesktop.value).toBe(true)
    expect(state.isMobile.value).toBe(false)

    wrapper.unmount()
    expect(listeners.size).toBe(0)
  })

  it('falls back to the window width without matchMedia', () => {
    window.matchMedia = undefined
    Object.defineProperty(window, 'innerWidth', { value: 390, configurable: true })
    const { wrapper, state } = mountProbe()
    expect(state.isMobile.value).toBe(true)

    Object.defineProperty(window, 'innerWidth', { value: 768, configurable: true })
    window.dispatchEvent(new Event('resize'))
    expect(state.isDesktop.value).toBe(true)
    wrapper.unmount()
  })
})
