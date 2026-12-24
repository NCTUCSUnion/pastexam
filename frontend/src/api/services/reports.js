import { api } from './client'

export const reportService = {
  createReport(report) {
    return api.post('/reports', report)
  },

  getMyReports() {
    return api.get('/reports/mine')
  },

  // Admin only from here on. `params`: state, type, page, page_size
  getReviewItems(params) {
    return api.get('/reports/admin/items', { params })
  },

  getPendingCount() {
    return api.get('/reports/admin/pending-count')
  },

  handleReviewItem(id, result) {
    return api.post(`/reports/admin/items/${id}/handle`, { result })
  },

  // `turns`: quarter turns clockwise by page number
  turnPages(id, turns) {
    return api.post(`/reports/admin/items/${id}/turn`, { turns })
  },

  processAgain(id) {
    return api.post(`/reports/admin/items/${id}/reprocess`)
  },
}
