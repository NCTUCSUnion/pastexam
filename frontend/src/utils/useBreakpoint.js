import { ref, computed, onMounted, onBeforeUnmount } from 'vue'

// The one place that decides between the phone and desktop layouts (Tailwind's md breakpoint)
export const DESKTOP_MEDIA_QUERY = '(min-width: 768px)'

function matchesDesktop() {
  if (typeof window === 'undefined') return true
  if (typeof window.matchMedia === 'function') {
    return window.matchMedia(DESKTOP_MEDIA_QUERY).matches
  }
  return window.innerWidth >= 768
}

export function useBreakpoint() {
  const isDesktop = ref(matchesDesktop())
  const isMobile = computed(() => !isDesktop.value)
  const update = () => {
    isDesktop.value = matchesDesktop()
  }

  let mediaQuery = null
  onMounted(() => {
    if (typeof window === 'undefined') return
    if (typeof window.matchMedia === 'function') {
      mediaQuery = window.matchMedia(DESKTOP_MEDIA_QUERY)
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
