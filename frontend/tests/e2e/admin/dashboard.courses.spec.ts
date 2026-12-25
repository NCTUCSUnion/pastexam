import { adminTest as test, expect } from '../support/adminTest'
import { mockAdminCourseEndpoints } from '../support/adminFixtures'
import { JSON_HEADERS } from '../support/constants'
import { clickWhenVisible } from '../support/ui'

test.describe('Admin Dashboard › Courses', () => {
  test.beforeEach(async ({ page }) => {
    await page.route('**/api/notifications/active', async (route) => {
      await route.fulfill({
        status: 200,
        headers: JSON_HEADERS,
        body: JSON.stringify([]),
      })
    })
  })

  test('allows creating, editing, and deleting courses', async ({ page }) => {
    const { createPayloads, updatePayloads, deleteIds } = await mockAdminCourseEndpoints(page)
    // Changes update the table from the server's answers instead of loading the list again
    let courseListRequests = 0
    page.on('request', (request) => {
      if (request.method() === 'GET' && request.url().includes('/api/courses/admin/courses')) {
        courseListRequests += 1
      }
    })

    await page.goto('/admin', { waitUntil: 'networkidle' })
    await expect(page).toHaveURL(/\/admin$/)

    await clickWhenVisible(page.getByRole('tab', { name: '課程管理' }))
    await expect(page.getByRole('row', { name: /資料結構/ })).toBeVisible()
    await expect(page.getByRole('row', { name: /演算法/ })).toBeVisible()

    const createButton = page.getByRole('button', { name: '新增課程' })
    await clickWhenVisible(createButton)

    const createDialog = page.getByRole('dialog', { name: '新增課程' })
    await expect(createDialog).toBeVisible()

    await createDialog.getByPlaceholder('輸入課程名稱').fill('線性代數')

    const categoryTrigger = createDialog
      .locator('label', { hasText: '分類' })
      .locator('xpath=following-sibling::*[1]')
    await clickWhenVisible(categoryTrigger)
    await clickWhenVisible(page.getByRole('option', { name: '大二課程' }))

    await Promise.all([
      page.waitForResponse(
        (response) =>
          response.url().includes('/api/courses/admin/courses') &&
          response.request().method() === 'POST'
      ),
      clickWhenVisible(createDialog.getByRole('button', { name: '新增' })),
    ])

    await expect(page.getByRole('row', { name: /線性代數/ })).toBeVisible()
    expect(createPayloads.at(-1)).toMatchObject({ name: '線性代數', category: 'sophomore' })

    const editRow = page.getByRole('row', { name: /資料結構/ })
    await clickWhenVisible(editRow.getByRole('button', { name: '編輯' }))

    const editDialog = page.getByRole('dialog', { name: '編輯課程' })
    await expect(editDialog).toBeVisible()

    const nameInput = editDialog.getByPlaceholder('輸入課程名稱')
    await nameInput.fill('資料結構 (更新)')

    const editCategoryTrigger = editDialog
      .locator('label', { hasText: '分類' })
      .locator('xpath=following-sibling::*[1]')
    await clickWhenVisible(editCategoryTrigger)
    await clickWhenVisible(page.getByRole('option', { name: '研究所課程' }))

    await Promise.all([
      page.waitForResponse(
        (response) =>
          response.url().includes('/api/courses/admin/courses') &&
          response.request().method() === 'PUT'
      ),
      clickWhenVisible(editDialog.getByRole('button', { name: '更新' })),
    ])

    expect(updatePayloads.at(-1)).toMatchObject({
      payload: { name: '資料結構 (更新)', category: 'graduate' },
    })
    await expect(page.getByRole('row', { name: /資料結構 \(更新\)/ })).toBeVisible()
    await expect(page.getByRole('row', { name: /研究所課程/ })).toBeVisible()

    const deleteRow = page.getByRole('row', { name: /線性代數/ })
    await clickWhenVisible(deleteRow.getByRole('button', { name: '刪除' }))

    const dialog = page.getByRole('alertdialog', { name: '刪除確認' })
    await expect(dialog).toBeVisible()

    await Promise.all([
      page.waitForResponse(
        (response) =>
          response.url().includes('/api/courses/admin/courses') &&
          response.request().method() === 'DELETE'
      ),
      clickWhenVisible(dialog.getByRole('button', { name: '刪除' })),
    ])

    expect(deleteIds.length).toBeGreaterThan(0)
    await expect(page.getByRole('row', { name: /線性代數/ })).toHaveCount(0)
    expect(courseListRequests).toBe(1)
  })

  test('lists courses by grade like the course menu', async ({ page }) => {
    await mockAdminCourseEndpoints(page, [
      { id: 1, name: '通識 A', category: 'general' },
      { id: 2, name: '大二 B', category: 'sophomore' },
      { id: 3, name: '大三 A', category: 'junior' },
      { id: 4, name: '大二 A', category: 'sophomore' },
      { id: 5, name: '大一 A', category: 'freshman' },
    ])
    await page.goto('/admin', { waitUntil: 'networkidle' })

    const table = page.getByRole('tabpanel', { name: '課程管理' })
    const names = table.locator('tbody > tr > td:first-child')
    // Courses of one category are sorted by name
    await expect(names).toHaveText(['大一 A', '大二 A', '大二 B', '大三 A', '通識 A'])

    const header = table.getByRole('columnheader', { name: '分類' })
    await expect(header).toHaveAttribute('aria-sort', 'ascending')
    await clickWhenVisible(header)
    await expect(header).toHaveAttribute('aria-sort', 'descending')
    await expect(names.first()).toHaveText('通識 A')
    await expect(names.last()).toHaveText('大一 A')
  })
})
