import { onScopeDispose, watch } from 'vue'

// What the Back button closes, the lowest first. Each has an entry in the browser's
// history, and `overlays` in the state of an entry says how many were open then.
const open = []
// Whether the browser is still going back over entries of what was closed another way
let goingBack = false

const entries = () => window.history.state?.overlays ?? 0

function matchHistory() {
  if (goingBack) return
  const unused = entries() - open.length
  if (unused > 0) {
    goingBack = true
    window.history.go(-unused)
  }
  while (entries() < open.length) {
    // The router keeps its own values in the state
    window.history.pushState({ ...window.history.state, overlays: entries() + 1 }, '')
  }
}

window.addEventListener('popstate', () => {
  if (goingBack) {
    goingBack = false
    matchHistory()
    return
  }
  while (open.length > entries()) open.pop()()
})

// Makes the browser's Back button call `close` while `isOpen`, instead of leaving the page
export function useBackToClose(isOpen, close) {
  const remove = () => {
    const index = open.indexOf(close)
    if (index === -1) return
    open.splice(index, 1)
    matchHistory()
  }
  watch(
    isOpen,
    (now) => {
      if (!now) return remove()
      open.push(close)
      matchHistory()
    },
    { immediate: true }
  )
  onScopeDispose(remove)
}
