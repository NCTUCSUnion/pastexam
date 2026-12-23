const BASE64_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'

const toUtf8Bytes = (text: string): number[] => {
  const bytes: number[] = []
  for (const char of text) {
    const codePoint = char.codePointAt(0) ?? 0
    if (codePoint <= 0x7f) {
      bytes.push(codePoint)
    } else if (codePoint <= 0x7ff) {
      bytes.push(0xc0 | (codePoint >> 6))
      bytes.push(0x80 | (codePoint & 0x3f))
    } else if (codePoint <= 0xffff) {
      bytes.push(0xe0 | (codePoint >> 12))
      bytes.push(0x80 | ((codePoint >> 6) & 0x3f))
      bytes.push(0x80 | (codePoint & 0x3f))
    } else {
      bytes.push(0xf0 | (codePoint >> 18))
      bytes.push(0x80 | ((codePoint >> 12) & 0x3f))
      bytes.push(0x80 | ((codePoint >> 6) & 0x3f))
      bytes.push(0x80 | (codePoint & 0x3f))
    }
  }
  return bytes
}

const toBase64 = (text: string): string => {
  const bytes = toUtf8Bytes(text)
  let output = ''

  for (let i = 0; i < bytes.length; i += 3) {
    const byte1 = bytes[i]
    const byte2 = i + 1 < bytes.length ? bytes[i + 1] : 0
    const byte3 = i + 2 < bytes.length ? bytes[i + 2] : 0

    const combined = (byte1 << 16) | (byte2 << 8) | byte3

    output += BASE64_ALPHABET[(combined >> 18) & 63]
    output += BASE64_ALPHABET[(combined >> 12) & 63]
    output += i + 1 < bytes.length ? BASE64_ALPHABET[(combined >> 6) & 63] : '='
    output += i + 2 < bytes.length ? BASE64_ALPHABET[combined & 63] : '='
  }

  return output
}

const encodeTokenSegment = (input: Record<string, unknown>) =>
  toBase64(JSON.stringify(input)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

export const buildJwt = (payload: Record<string, unknown>) => {
  const header = encodeTokenSegment({ alg: 'HS256', typ: 'JWT' })
  const body = encodeTokenSegment(payload)
  return `${header}.${body}.signature`
}
