// The name a downloaded archive is saved under; the API signs download links with
// the same name
export function archiveFileName({ year, courseName, professor, name }) {
  return `${year}_${courseName}_${professor}_${name}.pdf`
}

function clickLink(link) {
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  link.remove()
}

// Save bytes the page already has, e.g. the PDF shown in the preview
export function saveBytes(bytes, fileName, type = 'application/pdf') {
  const url = window.URL.createObjectURL(new Blob([bytes], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  clickLink(link)
  // Revoke later: some browsers read the blob after click() returns, Safari on phones
  // only once the user agreed to the download
  setTimeout(() => window.URL.revokeObjectURL(url), 60_000)
}

// Hand a download link to the browser. The link answers with
// Content-Disposition: attachment, so the browser saves the file (with its own
// progress) and the page stays where it is.
export function startDownload(url) {
  const link = document.createElement('a')
  link.href = url
  // Also stays when the link fails, instead of showing the storage's error. Browsers only
  // do this for files under the address of the site. The name still comes from the answer.
  link.download = ''
  link.rel = 'noopener'
  clickLink(link)
}
