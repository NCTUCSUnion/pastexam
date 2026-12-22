import { api } from './client'
import { courseService } from './courses'

// The answer names the course the archive is in now; drop the cached lists it changed
function forgetChangedCourses(response, ...courseIds) {
  const course = response?.data?.course
  if (response?.data?.course_created) courseService.forgetCourses()
  courseService.forgetCourseArchives(...courseIds, ...(course ? [course.id] : []))
}

export const archiveService = {
  async uploadArchive(formData) {
    const response = await api.post('/archives/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    forgetChangedCourses(response)
    return response
  },

  getArchivePreviewUrl(courseId, archiveId) {
    return api.get(`/courses/${courseId}/archives/${archiveId}/preview`)
  },

  getArchiveDownloadUrl(courseId, archiveId) {
    return api.get(`/courses/${courseId}/archives/${archiveId}/download`)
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
