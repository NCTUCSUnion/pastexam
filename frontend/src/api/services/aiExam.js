import { api, bindUnauthorizedWebSocket, buildWebSocketUrl } from './client'
import { getToken } from '../../utils/auth'

export const aiExamService = {
  generateMockExam(params) {
    return api.post('/ai-exam/generate', {
      archive_ids: params.archive_ids,
      prompt: params.prompt || null,
      // Only send a temperature when asked; Gemini 3 works best with its default
      temperature: params.temperature ?? null,
    })
  },

  openTaskStatusWebSocket(taskId, { token } = {}) {
    const authToken = token ?? getToken()
    const url = buildWebSocketUrl(`/ai-exam/ws/task/${taskId}`, {
      queryParams: authToken ? { token: authToken } : {},
    })
    if (!url) return null
    return bindUnauthorizedWebSocket(new WebSocket(url))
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
