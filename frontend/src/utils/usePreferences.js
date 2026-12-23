import { getLocalItem, setLocalItem } from './storage'

export function getBooleanPreference(key, defaultValue = false) {
  try {
    const raw = getLocalItem(key)
    if (raw === null) return defaultValue
    if (raw === '1' || raw === 'true') return true
    if (raw === '0' || raw === 'false') return false
    return defaultValue
  } catch {
    return defaultValue
  }
}

export function setBooleanPreference(key, value) {
  try {
    setLocalItem(key, value ? '1' : '0')
  } catch {
    // ignore
  }
}
