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
}
