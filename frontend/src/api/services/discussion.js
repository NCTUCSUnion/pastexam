import { api } from './client'
import { openTicketedWebSocket } from './wsTickets'

export const discussionService = {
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
