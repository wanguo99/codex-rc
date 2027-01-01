import { request, READ_CONNECTION_RESTORED } from '../http/client'
import type { PromptPort, PromptSnapshot } from '../../ports/prompts'

const endpoint = '/api/v2/prompts'
export const promptPort: PromptPort = {
  restoredEvent: READ_CONNECTION_RESTORED,
  read: (signal) => request<PromptSnapshot>(endpoint, undefined, 'GET', signal),
  save: (snapshot) => request<PromptSnapshot>(endpoint, snapshot, 'PUT'),
}
