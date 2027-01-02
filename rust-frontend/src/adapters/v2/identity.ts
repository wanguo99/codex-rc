import { detectReplacement, notifyLoginChange, rememberDevice } from '../../browserLogin'
import {
  request,
  waitForRetryPaint,
  AUTH_EXPIRED,
  bindSessionDevice,
  bindMutationReadiness,
  resetReadConnection,
} from '../http/client'
import type { ApiSchema as Schema } from './schema'
import type { IdentityPort, AuthState, LoginInput, LogoutResult } from '../../ports/identity'

// This exchange must still be possible after dropping the in-memory device
// binding. Only an explicit logout uses the device recorded by the lock.
async function exchange(device: string, write: boolean, lifetime: AbortSignal): Promise<LogoutResult> {
  const endpoint = '/api/v2/auth/' + (write ? 'logout' : 'session')
  const signal = AbortSignal.any([lifetime, AbortSignal.timeout(8000)])
  const response = await fetch(endpoint, {
    method: write ? 'POST' : 'GET',
    credentials: 'same-origin',
    cache: 'no-store',
    signal,
    ...(write ? { headers: { 'X-RC-Device': device, 'Content-Type': 'application/json' }, body: '{}' } : {}),
  })
  if (!response.ok || response.headers.get('X-RC-Stub') === 'true') throw new Error('unconfirmed')
  const state = await response.json()
  signal.throwIfAborted()
  if (state.authenticated === false) return 'ended'
  if (!write && state.authenticated === true && typeof state.deviceId === 'string' && state.deviceId) {
    return state.deviceId === device ? 'active' : 'replaced'
  }
  throw new Error('unconfirmed')
}

export const identityPort: IdentityPort = {
  bindSessionDevice,
  bindMutationReadiness,
  resetReadConnection,
  expiredEvent: AUTH_EXPIRED,
  logout: exchange,
  async identity(signal: AbortSignal): Promise<AuthState> {
    const pending = waitForRetryPaint(signal)
    if (pending) {
      // A device can be rebound between the frame callback and this continuation.
      signal = await pending
      signal.throwIfAborted()
    }
    // Serialize the initial Set-Cookie across same-origin pages. All later
    // login decisions are independently serialized in the database.
    // The session coordinator owns recovery. A failed foreground check must
    // release the lock and expose manual reconnection without a GET backoff.
    const read = () => request<Schema<'SessionView'>>('/api/v2/auth/session', undefined, 'GET', signal, false)
    const value = await navigator.locks.request('codex-rc.browser', { signal }, read)
    signal.throwIfAborted()
    if (typeof value?.authenticated !== 'boolean') throw new Error('暂时无法核验登录')
    detectReplacement(value.authenticated ? (value.deviceId ?? undefined) : undefined)
    const identity =
      value.authenticated === true &&
      typeof value.user?.id === 'string' &&
      !!value.user.id &&
      typeof value.workspace?.id === 'string' &&
      !!value.workspace.id &&
      typeof value.deviceId === 'string' &&
      !!value.deviceId
        ? {
            principalId: value.user.id,
            workspaceId: value.workspace.id,
            deviceId: value.deviceId,
            generation: 0,
          }
        : null
    return {
      authenticated: value.authenticated,
      mustChangePassword: !!value.mustChangePassword,
      promptLibraryAccess: !!identity,
      manageThreads: !!identity && !value.mustChangePassword,
      deleteThreads: !!identity && !value.mustChangePassword,
      accountTickets: value.accountTickets === true,
      accountRecovery: value.accountRecovery === true,
      publicRegistration: value.publicRegistration === true,
      manageUpdates: value.manageUpdates === true,
      canOffboard: value.canOffboard === true,
      rememberDays: value.rememberDays ?? 30,
      randomInitialPassword: value.initialPasswordPolicy === 'random',
      identity,
      account:
        identity && value.user
          ? {
              name: value.user.username,
              roleLabel: value.user.platformRole === 'admin' ? '平台管理员' : '普通用户',
              workspace: value.workspace?.label,
              canChangePassword: true,
              platformAdmin: value.user.platformRole === 'admin',
            }
          : undefined,
    }
  },
  async login(input: LoginInput, signal: AbortSignal) {
    await request('/api/v2/auth/login', input, 'POST', signal)
    signal.throwIfAborted()
    rememberDevice(null)
    notifyLoginChange()
  },
}
