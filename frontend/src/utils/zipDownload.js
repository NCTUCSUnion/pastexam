import { saveBytes } from './download'

const PARALLEL_DOWNLOADS = 4

// Characters that Windows does not allow in names, or that would make a folder
const safeName = (name) => name.replace(/[\\/:*?"<>|]/g, '_')

function uniqueNames(files) {
  const used = new Set()
  return files.map(({ name, folder }) => {
    const path = folder ? `${safeName(folder)}/${safeName(name)}` : safeName(name)
    const [, base, extension] = path.match(/^(.*?)(\.[^.]*)?$/s)
    let unique = `${base}${extension ?? ''}`
    for (let n = 2; used.has(unique); n += 1) unique = `${base} (${n})${extension ?? ''}`
    used.add(unique)
    return unique
  })
}

// Fetches `files` ([{ url, name, folder? }]) and saves them as one ZIP. `onProgress` gets
// the number of files that arrived. Returns those that failed; nothing is saved when all
// of them did.
export async function downloadAsZip(files, zipName, { onProgress, signal } = {}) {
  const names = uniqueNames(files)
  const contents = new Array(files.length).fill(null)
  let next = 0
  let arrived = 0

  const fetchFiles = async () => {
    while (next < files.length) {
      const index = next
      next += 1
      try {
        const response = await fetch(files[index].url, { signal })
        if (!response.ok) throw new Error(`HTTP ${response.status}`)
        contents[index] = await response.blob()
        arrived += 1
        onProgress?.(arrived)
      } catch (error) {
        if (signal?.aborted) throw error
        console.error('Failed to fetch a file for the ZIP:', error)
      }
    }
  }
  const [{ downloadZip }] = await Promise.all([
    import('client-zip'),
    ...Array.from({ length: PARALLEL_DOWNLOADS }, fetchFiles),
  ])

  const entries = names
    .map((name, index) => ({ name, input: contents[index] }))
    .filter((entry) => entry.input)
  if (entries.length) {
    // PDFs are compressed already, so they are only packed together
    const zip = await downloadZip(entries).blob()
    signal?.throwIfAborted()
    saveBytes(zip, safeName(zipName), 'application/zip')
  }
  return files.filter((_, index) => !contents[index])
}
