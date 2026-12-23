// SHA-256 of a file as lowercase hex, or null where the browser offers no crypto (plain http)
export async function sha256Hex(file) {
  if (!globalThis.crypto?.subtle) return null
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('')
}
