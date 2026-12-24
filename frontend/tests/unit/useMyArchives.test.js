import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'

const service = vi.hoisted(() => ({
  getMyArchives: vi.fn(),
  addFavorite: vi.fn(),
  removeFavorite: vi.fn(),
  recordView: vi.fn(),
}))
const userRef = vi.hoisted(() => ({ value: { id: 1 } }))

vi.mock('@/api', () => ({ myArchiveService: service }))
vi.mock('@/utils/auth', () => ({ getCurrentUser: () => userRef.value }))

import { useMyArchives } from '@/utils/useMyArchives'

const { state, isFavorite, loadMyArchives, resetMyArchives, setFavorite, recordView } =
  useMyArchives()

const exam = (id) => ({ id, name: `exam${id}`, course_id: 1, course_name: 'Calculus' })
const favorites = (...ids) => ({ items: ids.slice(0, 5).map(exam), ids })
const idsOf = (archives) => archives.map((archive) => archive.id)

// A request that is answered when the test says so
function deferred(mock) {
  let settle
  mock.mockReturnValueOnce(
    new Promise((resolve, reject) => {
      settle = { resolve: (data) => resolve({ data }), reject }
    })
  )
  return settle
}

describe('useMyArchives', () => {
  let consoleErrorSpy

  beforeEach(async () => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    Object.values(service).forEach((mock) => mock.mockReset())
    userRef.value = { id: 1 }
    resetMyArchives()
    service.getMyArchives.mockResolvedValue({
      data: { favorites: favorites(6, 5, 4, 3, 2, 1), recent: [exam(9)] },
    })
    await loadMyArchives()
  })

  afterEach(() => {
    consoleErrorSpy.mockRestore()
  })

  it('shows a favorite at once and then what the server answers', async () => {
    const answer = deferred(service.removeFavorite)
    const saved = setFavorite(exam(6), false)
    expect(isFavorite(6)).toBe(false)
    expect(idsOf(state.favorites.items)).toEqual([5, 4, 3, 2])

    // The sixth moves up into the menu
    answer.resolve(favorites(5, 4, 3, 2, 1))
    await saved
    expect(idsOf(state.favorites.items)).toEqual([5, 4, 3, 2, 1])

    service.addFavorite.mockResolvedValueOnce({ data: favorites(7, 5, 4, 3, 2, 1) })
    const added = setFavorite(exam(7), true)
    expect(isFavorite(7)).toBe(true)
    expect(idsOf(state.favorites.items)).toEqual([7, 5, 4, 3, 2])
    await added
  })

  it('goes back when the request fails', async () => {
    service.addFavorite.mockRejectedValueOnce(new Error('offline'))
    await expect(setFavorite(exam(7), true)).rejects.toThrow('offline')
    expect(state.favorites).toEqual(favorites(6, 5, 4, 3, 2, 1))
  })

  it('sends quick changes in order and shows the last one', async () => {
    const first = deferred(service.addFavorite)
    const added = setFavorite(exam(7), true)
    service.removeFavorite.mockResolvedValueOnce({ data: favorites(6, 5, 4, 3, 2, 1) })
    const removed = setFavorite(exam(7), false)
    await flushPromises()
    expect(service.removeFavorite).not.toHaveBeenCalled()

    first.resolve(favorites(7, 6, 5, 4, 3, 2, 1))
    await added
    expect(isFavorite(7)).toBe(false)
    await removed
    expect(state.favorites).toEqual(favorites(6, 5, 4, 3, 2, 1))
  })

  it('does not let an older list undo a change', async () => {
    const list = deferred(service.getMyArchives)
    const loaded = loadMyArchives()
    service.addFavorite.mockResolvedValueOnce({ data: favorites(7) })
    await setFavorite(exam(7), true)
    list.resolve({ favorites: favorites(), recent: [exam(8)] })
    await loaded

    expect(state.favorites.ids).toEqual([7])
    expect(idsOf(state.recent)).toEqual([8])
  })

  it('keeps the last five previews without doubles, also when recording fails', async () => {
    for (const id of [1, 2, 3, 4, 5, 3]) {
      service.recordView.mockImplementationOnce(() => new Promise(() => {}))
      recordView(exam(id))
    }
    expect(idsOf(state.recent)).toEqual([3, 5, 4, 2, 1])

    resetMyArchives()
    service.recordView.mockReset()
    service.recordView.mockRejectedValueOnce(new Error('offline'))
    recordView(exam(1))
    await flushPromises()
    // Asked the server again instead
    expect(idsOf(state.recent)).toEqual([9])
  })

  it('never shows the lists of another user', async () => {
    const list = deferred(service.getMyArchives)
    loadMyArchives()
    const answer = deferred(service.addFavorite)
    const saved = setFavorite(exam(7), true)

    userRef.value = { id: 2 }
    const mine = deferred(service.getMyArchives)
    loadMyArchives()
    expect(state).toEqual({ favorites: { items: [], ids: [] }, recent: [] })

    list.resolve({ favorites: favorites(1), recent: [exam(1)] })
    answer.resolve(favorites(7))
    await saved
    await flushPromises()
    expect(state).toEqual({ favorites: { items: [], ids: [] }, recent: [] })

    mine.resolve({ favorites: favorites(3), recent: [] })
    await flushPromises()
    expect(state.favorites.ids).toEqual([3])
  })
})
