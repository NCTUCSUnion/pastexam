import { api } from './client'
import { keepWsTicket, openTicketedWebSocket } from './wsTickets'

export const aiExamService = {
  async generateMockExam(params) {
    const response = await api.post('/ai-exam/generate', {
      archive_ids: params.archive_ids,
      prompt: params.prompt || null,
      // Only send a temperature when asked; Gemini 3 works best with its default
      temperature: params.temperature ?? null,
    })
    // Opens the task's status socket without asking for a ticket
    keepWsTicket(`task:${response.data.task_id}`, response.data.ws_ticket)
    return response
  },

  // Resolves to the socket, or null
  openTaskStatusWebSocket(taskId) {
    return openTicketedWebSocket(`/ai-exam/ws/task/${taskId}`, `task:${taskId}`)
  },

  deleteTask(taskId) {
    return api.delete(`/ai-exam/task/${taskId}`)
  },

  getApiKeyStatus() {
    return api.get('/ai-exam/api-key')
  },

  updateApiKey(apiKey) {
    return api.put('/ai-exam/api-key', {
      gemini_api_key: apiKey,
    })
  },
}
