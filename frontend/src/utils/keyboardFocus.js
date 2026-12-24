// Dialogs and the side menu focus a button when they open, and phones sometimes draw the
// keyboard outline around it. The outline is for people who move with the keyboard, so
// style.css hides it on buttons unless the last input was one of these keys.
const MOVE_KEYS = new Set(['Tab', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'])

export function trackKeyboardFocus(root = document.documentElement) {
  window.addEventListener(
    'keydown',
    (event) => {
      if (MOVE_KEYS.has(event.key)) root.classList.add('keyboard-focus')
    },
    true
  )
  window.addEventListener('pointerdown', () => root.classList.remove('keyboard-focus'), true)
}
