import { api } from './client'

export const courseService = {
  listCourses() {
    return api.get('/courses')
  },

  getCourseArchives(courseId) {
    return api.get(`/courses/${courseId}/archives`)
  },
}
