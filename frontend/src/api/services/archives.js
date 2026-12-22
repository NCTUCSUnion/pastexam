import { api } from './client'

export const archiveService = {
  uploadArchive(formData) {
    return api.post('/archives/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
  },

  getArchivePreviewUrl(courseId, archiveId) {
    return api.get(`/courses/${courseId}/archives/${archiveId}/preview`)
  },

  getArchiveDownloadUrl(courseId, archiveId) {
    return api.get(`/courses/${courseId}/archives/${archiveId}/download`)
  },

  deleteArchive(courseId, archiveId) {
    return api.delete(`/courses/${courseId}/archives/${archiveId}`)
  },

  // `data` may include target_course_id, or target_course_name with
  // target_course_category, to also move the archive in the same request
  updateArchive(courseId, archiveId, data) {
    const formData = new FormData()
    Object.entries(data).forEach(([key, value]) => {
      // FormData would send a missing value as the text "null"
      if (value !== null && value !== undefined) formData.append(key, value)
    })
    return api.patch(`/courses/${courseId}/archives/${archiveId}`, formData)
  },
}
