import { userTest as test, expect } from '../support/userTest'
import { JSON_HEADERS } from '../support/constants'
import { clickWhenVisible } from '../support/ui'
import type { Page } from '@playwright/test'

const PDF_URL = 'https://example.com/preview.pdf'

const json = (body: unknown) => ({ status: 200, headers: JSON_HEADERS, body: JSON.stringify(body) })

// Shows the course 資料結構 with one exam, whose file is `pdf`
async function openCourse(page: Page, pdf: string) {
  const exam = {
    id: 201,
    academic_year: 2024,
    name: '期末考',
    archive_type: 'final',
    professor: '王教授',
    has_answers: true,
    download_count: 0,
    is_mine: false,
    preview_url: PDF_URL,
  }
  await page.route('**/api/notifications/active', (route) => route.fulfill(json([])))
  await page.route('**/api/courses', (route) =>
    route.fulfill(json({ freshman: [{ id: 101, name: '資料結構' }] }))
  )
  await page.route('**/api/courses/101/archives', (route) => route.fulfill(json([exam])))
  await page.route('**/api/users/me/recent/201', (route) => route.fulfill(json([])))
  await page.route('**/api/auth/ws-ticket', (route) => route.fulfill(json({ ticket: 'ticket' })))
  await page.routeWebSocket(/\/discussion\/ws/, (socket) =>
    socket.send(JSON.stringify({ type: 'history', messages: [] }))
  )
  await page.route(PDF_URL, (route) =>
    route.fulfill({
      status: 200,
      headers: { 'content-type': 'application/pdf', 'access-control-allow-origin': '*' },
      body: pdf,
    })
  )
  await page.route('**/api/courses/archives/search?*', (route) =>
    route.fulfill(json({ items: [], has_more: false }))
  )
  await page.goto('/archive')
  await page.getByPlaceholder('搜尋課程或考古題').fill('資料')
  await clickWhenVisible(page.getByRole('button', { name: '資料結構' }).first())
}

async function openPreview(page: Page, pdf: string) {
  await openCourse(page, pdf)
  await clickWhenVisible(page.getByRole('button', { name: '預覽' }).first())
  const dialog = page.getByRole('dialog').first()
  await expect(dialog.locator('.pdf-page canvas').first()).toBeVisible()
  return dialog
}

// A black square in the middle of a page, as a scanner that saves CCITT fax images does
const SCANNED_PDF = `%PDF-1.4
1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj
2 0 obj <</Type/Pages/Kids[3 0 R]/Count 1>> endobj
3 0 obj <</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</XObject<</Scan 5 0 R>>>>>> endobj
4 0 obj <</Length 27>> stream
200 0 0 200 0 0 cm /Scan Do
endstream endobj
5 0 obj <</Type/XObject/Subtype/Image/Width 64/Height 64/BitsPerComponent 1/ColorSpace/DeviceGray/Filter[/ASCIIHexDecode/CCITTFaxDecode]/DecodeParms[null <</K -1/Columns 64/Rows 64/BlackIs1 true>>]/Length 69>> stream
26a0786ffffffffc82e37fffffffffffffffffffffffffffffff8ffffffff0010010>
endstream endobj
trailer <</Root 1 0 R>>
%%EOF`

test.describe('User › Exam preview', () => {
  test('shows scans in the formats of scanners', async ({ page }) => {
    const dialog = await openPreview(page, SCANNED_PDF)
    const middle = () =>
      dialog
        .locator('.pdf-page canvas')
        .first()
        .evaluate((canvas: HTMLCanvasElement) => {
          const { width, height } = canvas
          const pixel = canvas.getContext('2d').getImageData(width / 2, height / 2, 1, 1).data
          return [...pixel]
        })
    await expect.poll(middle).toEqual([0, 0, 0, 255])
  })
})
