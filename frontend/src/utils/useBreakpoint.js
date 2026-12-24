import { ref, computed, onMounted, onBeforeUnmount } from 'vue'

// The one place that decides between the phone and desktop layouts (Tailwind's md breakpoint)
export const DESKTOP_MEDIA_QUERY = '(min-width: 768px)'
export const CARDS_MEDIA_QUERY = '(min-width: 1024px)'

function matchesDesktop(query) {
  if (typeof window === 'undefined') return true
  if (typeof window.matchMedia === 'function') {
    return window.matchMedia(query).matches
  }
  return window.innerWidth >= Number(query.match(/\d+/)[0])
}

export function useBreakpoint(query = DESKTOP_MEDIA_QUERY) {
  const isDesktop = ref(matchesDesktop(query))
  const isMobile = computed(() => !isDesktop.value)
  const update = () => {
    isDesktop.value = matchesDesktop(query)
  }

  let mediaQuery = null
  onMounted(() => {
    if (typeof window === 'undefined') return
    if (typeof window.matchMedia === 'function') {
      mediaQuery = window.matchMedia(query)
      mediaQuery.addEventListener('change', update)
    } else {
      window.addEventListener('resize', update, { passive: true })
    }
    update()
  })

  onBeforeUnmount(() => {
    if (mediaQuery) {
      mediaQuery.removeEventListener('change', update)
      mediaQuery = null
    } else if (typeof window !== 'undefined') {
      window.removeEventListener('resize', update)
    }
  })

  return { isDesktop, isMobile }
}
