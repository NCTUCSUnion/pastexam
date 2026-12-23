const DATE_OPTIONS = { year: 'numeric', month: '2-digit', day: '2-digit' }
const DATE_TIME_OPTIONS = { ...DATE_OPTIONS, hour: '2-digit', minute: '2-digit' }

// Formats a date in Traditional Chinese; empty values show as a dash and unreadable ones as given
export function formatZhTw(value, options) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-TW', options)
}

export const formatDate = (value) => formatZhTw(value, DATE_OPTIONS)

export const formatDateTime = (value) => formatZhTw(value, DATE_TIME_OPTIONS)

export function formatRelativeTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)

  const now = new Date()
  const diffInMs = Math.max(now - date, 0)
  const diffInHours = Math.floor(diffInMs / (1000 * 60 * 60))
  const diffInDays = Math.floor(diffInHours / 24)

  if (diffInDays === 0) {
    if (diffInHours === 0) {
      const diffInMinutes = Math.floor(diffInMs / (1000 * 60))
      if (diffInMinutes < 1) {
        return '剛剛'
      } else if (diffInMinutes < 60) {
        return `${diffInMinutes} 分鐘前`
      }
    }
    return `${diffInHours} 小時前`
  } else if (diffInDays === 1) {
    return '昨天'
  } else if (diffInDays < 7) {
    return `${diffInDays} 天前`
  }

  return date.toLocaleString('zh-TW', DATE_TIME_OPTIONS)
}
