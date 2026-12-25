import { createServer, type RequestListener } from 'node:http'
import type { AddressInfo } from 'node:net'
import { userTest as test, expect } from '../support/userTest'
import { JSON_HEADERS } from '../support/constants'
import { clickWhenVisible } from '../support/ui'

test.describe('User › Archive browsing', () => {
  test('says on a phone that the exam of a link is gone, above the course menu', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    const json = (body: unknown) => ({
      status: 200,
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    })
    await page.route('**/api/notifications/active', (route) => route.fulfill(json([])))
    await page.route('**/api/courses', (route) =>
      route.fulfill(json({ freshman: [{ id: 101, name: '資料結構' }] }))
    )
    await page.route('**/api/courses/999/archives', (route) =>
      route.fulfill({ ...json({ detail: 'Course not found' }), status: 404 })
    )
    await page.goto('/archive?course=999&archive=1')

    await expect(page.getByRole('dialog').getByPlaceholder('搜尋課程或考古題')).toBeVisible()
    const text = page.getByText('這份考古題可能已被移動或刪除')
    await expect(text).toBeVisible()
    const isOnTop = () =>
      text.evaluate((element) => {
        const { left, right, top, bottom } = element.getBoundingClientRect()
        const y = (top + bottom) / 2
        return [left + 1, right - 1].every((x) => document.elementFromPoint(x, y) === element)
      })
    await expect.poll(isOnTop).toBe(true)
  })

  test('restricts admin area and supports archive browsing', async ({ page }) => {
    const coursesResponse = {
      freshman: [
        { id: 101, name: '資料結構' },
        { id: 102, name: '離散數學' },
      ],
      sophomore: [],
      junior: [],
      senior: [],
      graduate: [],
      interdisciplinary: [],
      general: [],
    }

    let archiveDownloadCount = 3
    const archivesResponse = () => [
      {
        id: 201,
        academic_year: 2024,
        name: '期末考',
        archive_type: 'final',
        professor: '王教授',
        has_answers: true,
        download_count: archiveDownloadCount,
        is_mine: false,
        // The preview opens with this link, without asking for one
        preview_url: 'https://example.com/preview.pdf',
      },
    ]

    await page.route('**/api/notifications/active', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify([]),
      })
    })

    await page.route('**/api/courses', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify(coursesResponse),
      })
    })

    await page.route('**/api/courses/101/archives', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify(archivesResponse()),
      })
    })

    await page.route('**/api/courses/archives/search?*', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({ items: [], has_more: false }),
      })
    })

    let previewEndpointCalled = false
    await page.route('**/api/courses/101/archives/201/preview', async (route) => {
      previewEndpointCalled = true
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({
          url: 'https://example.com/preview.pdf',
          ws_ticket: 'preview-ticket',
        }),
      })
    })

    // Without a ticket from /preview the discussion asks for one
    const ticketPurposes: string[] = []
    await page.route('**/api/auth/ws-ticket', async (route) => {
      ticketPurposes.push(route.request().postDataJSON().purpose)
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({ ticket: 'discussion-ticket' }),
      })
    })

    const exam = {
      id: 201,
      name: '期末考',
      academic_year: 2024,
      archive_type: 'final',
      professor: '王教授',
      course_id: 101,
      course_name: '資料結構',
    }
    await page.route('**/api/users/me/recent/201', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify([exam]),
      })
    })
    await page.route('**/api/users/me/favorites/201', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({ items: [exam], ids: [exam.id] }),
      })
    })

    let downloadEndpointCalled = false
    await page.route('**/api/courses/101/archives/201/download', async (route) => {
      downloadEndpointCalled = true
      archiveDownloadCount = 4
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify({ url: 'https://example.com/download.pdf' }),
      })
    })

    // One blank page; pdf.js does without the cross-reference table
    const pdfBody = `%PDF-1.4
1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj
2 0 obj <</Type/Pages/Kids[3 0 R]/Count 1>> endobj
3 0 obj <</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>> endobj
trailer <</Root 1 0 R>>
%%EOF`

    await page.route('https://example.com/preview.pdf', async (route) => {
      await route.fulfill({
        status: 200,
        headers: { 'content-type': 'application/pdf', 'access-control-allow-origin': '*' },
        body: pdfBody,
      })
    })

    await page.route('https://example.com/download.pdf', async (route) => {
      await route.fulfill({
        status: 200,
        headers: { 'content-type': 'application/pdf' },
        body: pdfBody,
      })
    })

    await page.addInitScript(() => {
      const OriginalWebSocket = window.WebSocket

      class FakeDiscussionWebSocket {
        static OPEN = 1
        static CLOSED = 3

        constructor(url) {
          this.url = url
          ;(window as unknown as { __discussionUrls: string[] }).__discussionUrls ??= []
          ;(window as unknown as { __discussionUrls: string[] }).__discussionUrls.push(url)
          this.readyState = FakeDiscussionWebSocket.OPEN
          this.onopen = null
          this.onmessage = null
          this.onerror = null
          this.onclose = null
          this.__listeners = {}

          setTimeout(() => {
            this.onopen?.()
            this.__emit('open', {})

            const history = { type: 'history', messages: [] }
            const evt = { data: JSON.stringify(history) }
            this.onmessage?.(evt)
            this.__emit('message', evt)
          }, 0)
        }

        addEventListener(type, handler) {
          this.__listeners[type] = this.__listeners[type] || []
          this.__listeners[type].push(handler)
        }

        removeEventListener(type, handler) {
          const list = this.__listeners[type] || []
          this.__listeners[type] = list.filter((h) => h !== handler)
        }

        __emit(type, event) {
          ;(this.__listeners[type] || []).forEach((handler) => {
            try {
              handler(event)
            } catch {
              // ignore
            }
          })
        }

        send() {
          // ignore in test
        }

        close(code = 1000) {
          this.readyState = FakeDiscussionWebSocket.CLOSED
          const evt = { code }
          this.onclose?.(evt)
          this.__emit('close', evt)
        }
      }

      window.WebSocket = class PatchedWebSocket {
        constructor(url, protocols) {
          if (typeof url === 'string' && url.includes('/discussion/ws')) {
            return new FakeDiscussionWebSocket(url)
          }
          return new OriginalWebSocket(url, protocols)
        }
      }
    })

    await page.goto('/admin')

    await expect(page).toHaveURL(/\/archive$/)

    const uploadButton = page.getByRole('button', { name: '上傳考古題' })
    await expect(uploadButton).toBeVisible()

    const searchInput = page.getByPlaceholder('搜尋課程或考古題')
    await searchInput.fill('資料')

    await clickWhenVisible(page.getByRole('button', { name: '資料結構' }).first())

    await expect(page.locator('.archive-table')).toBeVisible()
    await expect(page.getByRole('row', { name: /期末考/ })).toBeVisible()

    const archiveRow = page.getByRole('row', { name: /期末考/ })
    await expect(archiveRow.getByRole('button', { name: '編輯' })).toHaveCount(0)
    await expect(archiveRow.getByRole('button', { name: '刪除' })).toHaveCount(0)

    await clickWhenVisible(archiveRow.getByRole('button', { name: '預覽' }))

    const previewDialog = page.getByRole('dialog').first()
    await expect(previewDialog).toBeVisible()
    await expect(previewDialog).toContainText('期末考')
    await expect(previewDialog.locator('.pdf-page canvas')).toBeVisible()
    // The discussion connects after the first page, with a ticket instead of the access token
    await expect
      .poll(() =>
        page.evaluate(
          () => (window as unknown as { __discussionUrls?: string[] }).__discussionUrls ?? []
        )
      )
      .toEqual([expect.stringContaining('ticket=discussion-ticket')])
    expect(ticketPurposes).toEqual(['discussion:201'])
    expect(previewEndpointCalled).toBe(false)
    await clickWhenVisible(previewDialog.getByRole('button', { name: '下載' }))

    await expect.poll(() => downloadEndpointCalled).toBeTruthy()

    await clickWhenVisible(previewDialog.getByRole('button', { name: '收藏', exact: true }))
    await expect(previewDialog.getByRole('button', { name: '取消收藏' })).toBeVisible()

    await clickWhenVisible(previewDialog.getByRole('button', { name: 'Close' }))
    await expect(previewDialog).toBeHidden()

    const downloadCell = archiveRow.locator('td').nth(4)
    await expect(downloadCell).toHaveText(/\b4\b/)

    // Both lists show above the courses once the search is cleared
    await searchInput.fill('')
    const recentBlock = page.getByRole('button', { name: '最近看過' })
    await expect(recentBlock).toBeVisible()
    await expect(recentBlock).not.toHaveAttribute('aria-expanded', 'true')
    await clickWhenVisible(page.getByRole('treeitem', { name: '資料結構 2024 期末考 · 王教授' }))
    await expect(previewDialog).toContainText('期末考')
  })

  test('stays on the page when the storage does not hand out a file', async ({ page, baseURL }) => {
    const json = (body: unknown) => ({
      status: 200,
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    })
    const exam = {
      id: 201,
      academic_year: 2024,
      name: '期末考',
      archive_type: 'final',
      professor: '王教授',
      has_answers: true,
      download_count: 0,
      is_mine: false,
    }
    // The storage is under the address of the site, as in production. Playwright cannot
    // answer the request of a download in Chromium, so a server does. The rest of its
    // address shows the site.
    let storage: RequestListener
    const server = createServer((req, res) => storage(req, res))
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
    const site = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
    await page.route(
      ({ origin, pathname }) => origin === site && !pathname.startsWith('/rustfs/'),
      async (route) => {
        const { pathname, search } = new URL(route.request().url())
        const response = await route.fetch({ url: new URL(pathname + search, baseURL).href })
        await route.fulfill({ response })
      }
    )
    await page.route('**/api/notifications/active', (route) => route.fulfill(json([])))
    await page.route('**/api/courses', (route) =>
      route.fulfill(json({ freshman: [{ id: 101, name: '資料結構' }] }))
    )
    await page.route('**/api/courses/101/archives', (route) => route.fulfill(json([exam])))
    await page.route('**/api/courses/archives/search?*', (route) =>
      route.fulfill(json({ items: [], has_more: false }))
    )
    await page.route('**/api/courses/101/archives/201/download', (route) =>
      route.fulfill(json({ url: `${site}/rustfs/exam.pdf` }))
    )

    await page.goto(`${site}/archive`)
    await page.getByPlaceholder('搜尋課程或考古題').fill('資料')
    await clickWhenVisible(page.getByRole('button', { name: '資料結構' }).first())
    const row = page.getByRole('row', { name: /期末考/ })

    let answered = false
    storage = (_req, res) => {
      res.writeHead(403, { 'content-type': 'application/xml' })
      res.end('<Error><Code>AccessDenied</Code></Error>', () => (answered = true))
    }
    await clickWhenVisible(row.getByRole('button', { name: '下載' }))
    await expect.poll(() => answered).toBe(true)
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/archive$/)
    await expect(row).toBeVisible()

    // A file that is there keeps the name the storage gives it
    storage = (_req, res) => {
      const name = encodeURIComponent('2024_資料結構.pdf')
      res.writeHead(200, {
        'content-type': 'application/pdf',
        'content-disposition': `attachment; filename="archive.pdf"; filename*=UTF-8''${name}`,
      })
      res.end('%PDF-1.4')
    }
    const saved = page.waitForEvent('download', (download) =>
      download.suggestedFilename().endsWith('.pdf')
    )
    await clickWhenVisible(row.getByRole('button', { name: '下載' }))
    expect((await saved).suggestedFilename()).toBe('2024_資料結構.pdf')
    await expect(page).toHaveURL(/\/archive$/)
    server.close()
  })
})
