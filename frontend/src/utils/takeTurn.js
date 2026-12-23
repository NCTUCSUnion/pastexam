// Longer than one refresh of the session with its retry can take
const LOCK_TIMEOUT_MS = 15_000

// Runs the callback while no other tab runs one of the same name. A tab the phone
// suspended keeps its turn, so after a while it is not waited for any longer.
export async function takeTurn(name, callback) {
  if (!navigator.locks) return callback()
  const waiting = new AbortController()
  const timer = setTimeout(() => waiting.abort(), LOCK_TIMEOUT_MS)
  let started = false
  try {
    return await navigator.locks.request(name, { signal: waiting.signal }, () => {
      started = true
      clearTimeout(timer)
      return callback()
    })
  } catch (error) {
    if (started) throw error
    return callback()
  } finally {
    clearTimeout(timer)
  }
}
