import { deviceLifetime, request } from '../http/client'
import { ApiError } from '../../shared/requestFailure'
import type { ApiSchema } from './schema'
import type { UpdatePort } from '../../ports/updates'
import { readReceipt, writeReceipt } from '../storage/installReceipt'

export const updatesPort: UpdatePort = {
  deviceLifetime,
  readReceipt,
  writeReceipt,
  failure(error) {
    return error instanceof ApiError && error.status >= 400 && error.status < 500 ? 'rejected' : 'unknown'
  },
  async exchange(command, signal) {
    const body: ApiSchema<'UpdateRequest'> | undefined = command
    const view = await request<ApiSchema<'UpdateStatus'>>(
      '/api/v2/admin/updates',
      body,
      body ? 'POST' : 'GET',
      signal,
      false,
    )
    const sent = command?.settings
    // Some progress-only snapshots omit policy and install controls. They
    // remain useful for polling, but cannot grant a missing capability.
    const policy = sent || view?.configurable

    // The install ID may refer to an earlier job when saving preferences.
    // Validate the returned preferences themselves before acknowledging a save.
    if (
      !view ||
      ((policy || view.period !== undefined) &&
        !['daily', 'weekly', 'monthly', 'off'].includes(view.period)) ||
      ((policy || view.strategy !== undefined) && !['ignore', 'notify', 'auto'].includes(view.strategy)) ||
      !['preview', 'stable'].includes(view.channel) ||
      ![
        'idle',
        'queued',
        'checking',
        'downloading',
        'verifying',
        'switching',
        'completed',
        'failed',
        'rolledBack',
        'interrupted',
      ].includes(view.state) ||
      typeof view.managed !== 'boolean' ||
      (view.configurable !== undefined && typeof view.configurable !== 'boolean') ||
      (view.installable !== undefined && typeof view.installable !== 'boolean') ||
      (view.source !== undefined && view.source !== 'github' && view.source !== 'local') ||
      (view.localCommit != null && typeof view.localCommit !== 'string') ||
      (view.currentCommit != null && typeof view.currentCommit !== 'string') ||
      (view.latest != null && typeof view.latest !== 'string') ||
      (view.revision != null && typeof view.revision !== 'string') ||
      (view.operationId != null && typeof view.operationId !== 'string') ||
      (command?.action === 'check' && view.operationId !== command.operationId) ||
      (sent &&
        (view.period !== sent.period ||
          view.strategy !== sent.strategy ||
          view.channel !== sent.channel ||
          ((sent.revision != null || view.revision != null) && view.revision !== command.operationId)))
    )
      throw new Error('未核对到本次更新，请确认版本')
    return {
      ...view,
      configurable: view.configurable === true,
      // Local installations bind the full release-manifest commit, never its display prefix.
      installable:
        view.installable === true &&
        (view.source === 'github' ||
          (view.source === 'local' && /^[0-9a-f]{40}$/.test(view.localCommit ?? ''))),
      period: view.period ?? 'daily',
      strategy: view.strategy ?? 'notify',
    }
  },
}
