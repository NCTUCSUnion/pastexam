import { api } from './client'
import { openTicketedWebSocket } from './wsTickets'

export const discussionService = {
  listArchiveMessages(courseId, archiveId, { limit = 50, beforeId } = {}) {
    return api.get(`/courses/${courseId}/archives/${archiveId}/discussion/messages`, {
      params: {
        limit,
        before_id: beforeId,
      },
    })
  },

  deleteArchiveMessage(courseId, archiveId, messageId) {
    return api.delete(`/courses/${courseId}/archives/${archiveId}/discussion/${messageId}`)
  },

  // Resolves to the socket, or null
  openArchiveDiscussionWebSocket(courseId, archiveId) {
    return openTicketedWebSocket(
      `/courses/${courseId}/archives/${archiveId}/discussion/ws`,
      `discussion:${archiveId}`
    )
  },
}
