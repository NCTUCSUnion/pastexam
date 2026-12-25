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

// Black pages, tall enough that each fills the view
const longPdf = (pages: number) => {
  const numbers = [...Array(pages).keys()].map((page) => page + 3)
  return `%PDF-1.4
1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj
2 0 obj <</Type/Pages/Kids[${numbers.map((n) => `${n} 0 R`).join(' ')}]/Count ${pages}>> endobj
${numbers.map((n) => `${n} 0 obj <</Type/Page/Parent 2 0 R/MediaBox[0 0 200 280]>> endobj`).join('\n')}
trailer <</Root 1 0 R>>
%%EOF`
}

const scrollTop = (page: Page, selector: string) =>
  page.locator(selector).evaluate((element) => element.scrollTop)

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

  test('is moved and closed with the keyboard', async ({ page }) => {
    const dialog = await openPreview(page, longPdf(5))
    await expect(dialog.getByRole('region', { name: '考古題內容' })).toBeFocused()
    await page.keyboard.press('PageDown')
    await expect.poll(() => scrollTop(page, '.pdf-container')).toBeGreaterThan(100)

    // Never reaches the buttons behind the preview
    for (let count = 0; count < 12; count++) {
      await page.keyboard.press('Tab')
      expect(await dialog.evaluate((el) => el.contains(document.activeElement))).toBe(true)
    }

    // Escape first closes what is on top of the preview
    await clickWhenVisible(dialog.getByRole('button', { name: '回報' }))
    await expect(page.getByRole('dialog')).toHaveCount(2)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(1)
    await expect(dialog).toContainText('期末考')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
  })

  test('is closed by the back button, which then works as before', async ({ page }) => {
    await page.goto('/terms')
    const dialog = await openPreview(page, longPdf(2))
    await page.goBack()
    await expect(dialog).toBeHidden()
    await expect(page).toHaveURL(/\/archive$/)

    // Closed another way, it leaves nothing behind to go back over
    const preview = page.getByRole('button', { name: '預覽' }).first()
    await clickWhenVisible(preview)
    await clickWhenVisible(dialog.getByRole('button', { name: 'Close' }))
    await expect(dialog).toBeHidden()
    await clickWhenVisible(preview)
    await expect(dialog).toBeVisible()
    await page.goBack()
    await expect(dialog).toBeHidden()
    await expect(page).toHaveURL(/\/archive$/)
    await page.goBack()
    await expect(page).toHaveURL(/\/terms$/)
  })

  test('is not covered by the course menu when the screen becomes narrow', async ({ page }) => {
    await page.setViewportSize({ width: 1133, height: 744 })
    const dialog = await openPreview(page, longPdf(2))
    const sidebar = page.locator('.sidebar')
    const drawer = page.locator('.p-drawer')

    await page.setViewportSize({ width: 744, height: 1133 })
    await expect(sidebar).toBeHidden()
    await page.waitForTimeout(400)
    await expect(drawer).toHaveCount(0)
    await clickWhenVisible(dialog.getByRole('button', { name: 'Close' }))
    await expect(dialog).toBeHidden()

    // It can still be opened, and comes back beside the page on a wide screen
    await clickWhenVisible(page.getByRole('button', { name: '切換課程列表' }))
    await expect(drawer).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(drawer).toHaveCount(0)
    await page.setViewportSize({ width: 1133, height: 744 })
    await expect(sidebar).toHaveCSS('width', '300px')
  })

  test('stays at the same page when its width changes', async ({ page }) => {
    const dialog = await openPreview(page, longPdf(12))
    // Every page is drawn: all have the same height
    const heights = () =>
      dialog
        .locator('.pdf-page canvas')
        .evaluateAll((all) => new Set(all.map((canvas) => canvas.clientHeight)).size)
    await expect.poll(heights).toBe(1)
    await page
      .locator('.pdf-page')
      .nth(7)
      .evaluate((element) => element.scrollIntoView())

    const pageAtTop = () =>
      page.locator('.pdf-container').evaluate((container) => {
        const top = container.getBoundingClientRect().top + 1
        const pages = [...container.querySelectorAll('.pdf-page')]
        return pages.findIndex((element) => element.getBoundingClientRect().bottom > top)
      })
    const width = () => page.locator('.pdf-container').evaluate((element) => element.clientWidth)
    expect(await pageAtTop()).toBe(7)

    for (const name of ['關閉討論區', '最大化', '開啟討論區', '還原']) {
      const before = await width()
      await clickWhenVisible(dialog.getByRole('button', { name }))
      await expect.poll(width).not.toBe(before)
      // The discussion slides, and the pages are drawn again after that
      await page.waitForTimeout(600)
      await expect.poll(heights).toBe(1)
      expect(await pageAtTop(), name).toBe(7)
    }
    await page.setViewportSize({ width: 500, height: 900 })
    await page.waitForTimeout(600)
    expect(await pageAtTop()).toBe(7)
  })

  // Firefox keeps what is drawn on a canvas for a while after the page dropped it
  test('frees the pages it no longer shows', async ({ page }) => {
    const dialog = await openPreview(page, longPdf(5))
    const drawn = () =>
      dialog
        .locator('.pdf-page canvas')
        .evaluateAll((all: HTMLCanvasElement[]) => all.filter((canvas) => canvas.width).length)
    // Keeps the canvases of now, and tells how many of the kept ones still hold a picture
    const keep = () =>
      page.evaluate(() => {
        const all = document.querySelectorAll<HTMLCanvasElement>('.pdf-page canvas')
        Object.assign(window, { kept: [...all] })
      })
    const held = () =>
      page.evaluate(
        () =>
          (window as unknown as { kept: HTMLCanvasElement[] }).kept.filter(
            ({ width, height }) => width || height
          ).length
      )
    await page.waitForTimeout(600)
    await expect.poll(drawn).toBe(5)

    // Drawn again for another width
    await keep()
    await clickWhenVisible(dialog.getByRole('button', { name: '關閉討論區' }))
    await expect.poll(held).toBe(0)
    await page.waitForTimeout(600)
    await expect.poll(drawn).toBe(5)

    await keep()
    expect(await held()).toBe(5)
    await page.keyboard.press('Escape')
    await expect(dialog).toBeHidden()
    expect(await held()).toBe(0)
  })
})
