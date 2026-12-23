import { api } from './client'
import { courseService } from './courses'
import { keepWsTicket } from './wsTickets'

// The answer names the course the archive is in now; drop the cached lists it changed
function forgetChangedCourses(response, ...courseIds) {
  const course = response?.data?.course
  if (response?.data?.course_created) courseService.forgetCourses()
  courseService.forgetCourseArchives(...courseIds, ...(course ? [course.id] : []))
}

export const archiveService = {
  async uploadArchive(formData, onProgress) {
    const response = await api.post('/archives/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress: ({ progress }) => onProgress?.(Math.round((progress ?? 0) * 100)),
    })
    forgetChangedCourses(response)
    return response
  },

  getProcessingStatus(archiveId) {
    return api.get(`/archives/${archiveId}/processing`)
  },

  async getArchivePreviewUrl(courseId, archiveId) {
    const response = await api.get(`/courses/${courseId}/archives/${archiveId}/preview`)
    // Opens the preview's discussion socket without asking for a ticket
    keepWsTicket(`discussion:${archiveId}`, response.data.ws_ticket)
    return response
  },

  getArchiveDownloadUrl(courseId, archiveId) {
    return api.get(`/courses/${courseId}/archives/${archiveId}/download`)
  },

  // Counts a download of each; answers with [{ id, url }] of those that still exist
  getArchiveDownloadLinks(courseId, archiveIds) {
    return api.post(`/courses/${courseId}/archives/download-links`, { archive_ids: archiveIds })
  },

  // Answers with the new attachment, { id, name, size }
  async addAttachment(courseId, archiveId, file, onProgress) {
    const formData = new FormData()
    formData.append('file', file)
    const response = await api.post(
      `/courses/${courseId}/archives/${archiveId}/attachments`,
      formData,
      {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: ({ progress }) => onProgress?.(Math.round((progress ?? 0) * 100)),
      }
    )
    courseService.forgetCourseArchives(courseId)
    return response
  },

  getAttachmentDownloadUrl(courseId, archiveId, attachmentId) {
    return api.get(
      `/courses/${courseId}/archives/${archiveId}/attachments/${attachmentId}/download`
    )
  },

  async deleteAttachment(courseId, archiveId, attachmentId) {
    const response = await api.delete(
      `/courses/${courseId}/archives/${archiveId}/attachments/${attachmentId}`
    )
    courseService.forgetCourseArchives(courseId)
    return response
  },

  async deleteArchive(courseId, archiveId) {
    const response = await api.delete(`/courses/${courseId}/archives/${archiveId}`)
    courseService.forgetCourseArchives(courseId)
    return response
  },

  // `data` may include target_course_id, or target_course_name with
  // target_course_category, to also move the archive in the same request
  async updateArchive(courseId, archiveId, data) {
    const formData = new FormData()
    Object.entries(data).forEach(([key, value]) => {
      // FormData would send a missing value as the text "null"
      if (value !== null && value !== undefined) formData.append(key, value)
    })
    const response = await api.patch(`/courses/${courseId}/archives/${archiveId}`, formData)
    forgetChangedCourses(response, courseId)
    return response
  },
}
