import { api } from './client'
import { courseService } from './courses'

export const getCourses = () => {
  return api.get('/courses/admin/courses')
}

// Course changes also change the course menu cached for the archive page
export const createCourse = async (courseData) => {
  const response = await api.post('/courses/admin/courses', courseData)
  courseService.forgetCourses()
  return response
}

export const updateCourse = async (courseId, courseData) => {
  const response = await api.put(`/courses/admin/courses/${courseId}`, courseData)
  courseService.forgetCourses()
  return response
}

export const deleteCourse = async (courseId) => {
  const response = await api.delete(`/courses/admin/courses/${courseId}`)
  courseService.forgetCourses()
  courseService.forgetCourseArchives(courseId)
  return response
}
export const getUsers = (params) => {
  return api.get('/users/admin/users', { params })
}

export const createUser = (userData) => {
  return api.post('/users/admin/users', userData)
}

export const updateUser = (userId, userData) => {
  return api.put(`/users/admin/users/${userId}`, userData)
}

export const deleteUser = (userId) => {
  return api.delete(`/users/admin/users/${userId}`)
}

export const restoreUser = (userId) => {
  return api.post(`/users/admin/users/${userId}/restore`)
}

export const getOperationLogs = (params) => {
  return api.get('/operation-logs', { params })
}

export const getSystemStatus = () => {
  return api.get('/system-status')
}

// Checks everything now; answers like getSystemStatus
export const checkSystem = () => {
  return api.post('/system-status/check')
}
