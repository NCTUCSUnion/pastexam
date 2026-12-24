import { describe, it, expect } from 'vitest'
import { trackKeyboardFocus } from '@/utils/keyboardFocus'

describe('trackKeyboardFocus', () => {
  it('marks the page only while the keyboard is used to move', () => {
    const root = document.createElement('div')
    trackKeyboardFocus(root)
    const press = (key) => window.dispatchEvent(new KeyboardEvent('keydown', { key }))

    press('a')
    expect(root.classList.contains('keyboard-focus')).toBe(false)
    press('Tab')
    expect(root.classList.contains('keyboard-focus')).toBe(true)
    window.dispatchEvent(new Event('pointerdown'))
    expect(root.classList.contains('keyboard-focus')).toBe(false)
  })
})
