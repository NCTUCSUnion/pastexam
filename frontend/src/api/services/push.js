import { api } from './client'

const BASE_PATH = '/push'

// `endpoint` is the address of this browser at its push service. It works like a
// password, so it is never part of a URL, which would end up in access logs.
export const pushService = {
  getState(endpoint) {
    return api.post(`${BASE_PATH}/state`, { endpoint })
  },
  saveDevice({ endpoint, keys }, preferences) {
    return api.put(`${BASE_PATH}/device`, { endpoint, keys, preferences })
  },
  removeDevice(endpoint) {
    return api.post(`${BASE_PATH}/device/remove`, { endpoint })
  },
  subscribeCourse(courseId) {
    return api.put(`${BASE_PATH}/courses/${courseId}`)
  },
  unsubscribeCourse(courseId) {
    return api.delete(`${BASE_PATH}/courses/${courseId}`)
  },
}
