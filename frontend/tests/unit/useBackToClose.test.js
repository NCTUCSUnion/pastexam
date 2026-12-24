import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import { useBackToClose } from '@/utils/useBackToClose.js'

const scopes = []

function overlay() {
  const isOpen = ref(false)
  const scope = effectScope()
  scopes.push(scope)
  scope.run(() => useBackToClose(isOpen, () => (isOpen.value = false)))
  return isOpen
}

const wentBack = () =>
  new Promise((resolve) => window.addEventListener('popstate', resolve, { once: true }))

const back = () => {
  const arrived = wentBack()
  window.history.back()
  return arrived.then(() => nextTick())
}

const overlays = () => window.history.state?.overlays ?? 0

describe('useBackToClose', () => {
  afterEach(async () => {
    scopes.splice(0).forEach((scope) => scope.stop())
    await vi.waitFor(() => expect(overlays()).toBe(0))
  })

  it('closes the top one first', async () => {
    window.history.replaceState({ position: 3 }, '')
    const [preview, report] = [overlay(), overlay()]
    preview.value = true
    await nextTick()
    report.value = true
    await nextTick()
    expect(window.history.state).toEqual({ position: 3, overlays: 2 })

    await back()
    expect([preview.value, report.value]).toEqual([true, false])
    await back()
    expect(preview.value).toBe(false)
    expect(window.history.state).toEqual({ position: 3 })
  })

  it('goes back over the entry of one that was closed another way', async () => {
    const preview = overlay()
    preview.value = true
    await nextTick()
    preview.value = false
    await vi.waitFor(() => expect(overlays()).toBe(0))
  })

  it('keeps one open that was opened while the browser was still going back', async () => {
    const preview = overlay()
    preview.value = true
    await nextTick()
    const arrived = wentBack()
    preview.value = false
    await nextTick()
    preview.value = true
    await arrived
    expect(overlays()).toBe(1)
    expect(preview.value).toBe(true)
    await back()
    expect(preview.value).toBe(false)
  })
})
