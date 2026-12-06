import type { components } from './generated-api'
import { tabApiPath } from './tabSessions'
export type ApiSchema<T extends keyof components['schemas']> = components['schemas'][T]

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly operationId?: string,
    public readonly transientRead = false,
    public readonly code?: string,
    public readonly requestId?: string,
  ) {
    super(
      [
        message,
        operationId && ([0, 409].includes(status) || status >= 500) ? `（操作 ID：${operationId}）` : '',
        requestId ? `（请求 ID：${requestId}）` : '',
      ].join(''),
    )
  }
}

type Operation = { id: string; fingerprint: string }
const operations = new Map<string, Operation>()
let scope: string | null = null
let scopeGeneration = 0
let centralDevice: string | null = null
let linkedLocalDevice: string | null = null
let confirmRecent: ((path: string, method: string) => Promise<boolean>) | null = null
export function bindRecentConfirmation(handler: typeof confirmRecent) {
  confirmRecent = handler
}
export class IdentityConfirmationCancelled extends Error {
  constructor() {
    super('已取消身份确认，本次操作未执行。')
  }
}
export function bindCentralDevice(id: string | null) {
  if (centralDevice !== id) scopeGeneration++
  centralDevice = id
}
export function bindLinkedLocalDevice(id: string | null) {
  if (linkedLocalDevice !== id) scopeGeneration++
  linkedLocalDevice = id
  bindCentralDevice(id?.replace(/^central:/, '') ?? null)
}
export const AUTH_EXPIRED = 'codex-rc:auth-expired'
export const READ_CONNECTION_LOST = 'codex-rc:read-connection-lost'
export const READ_CONNECTION_RESTORED = 'codex-rc:read-connection-restored'
let readConnectionLost = false
export const isTransientReadError = (error: unknown) => error instanceof ApiError && error.transientRead
export function reportReadConnectionLoss() {
  if (readConnectionLost) return
  readConnectionLost = true
  window.dispatchEvent(new Event(READ_CONNECTION_LOST))
}
// Called by the application only after a fresh, authorized state/identity read.
export function confirmReadConnection() {
  if (!readConnectionLost) return
  readConnectionLost = false
  window.dispatchEvent(new Event(READ_CONNECTION_RESTORED))
}
export function resetReadConnection() {
  readConnectionLost = false
}
function delay(ms: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason)
      return
    }
    const done = () => {
      signal?.removeEventListener('abort', abort)
      resolve()
    }
    const abort = () => {
      clearTimeout(timer)
      reject(signal?.reason)
    }
    const timer = window.setTimeout(done, ms)
    signal?.addEventListener('abort', abort, { once: true })
  })
}
function canonicalPath(path: string) {
  return path
    .replace(/^\/api\/saved-threads\/([^/]+)\/resume$/, '/api/v1/threads/$1/resume')
    .replace(/^\/api\/threads\/([^/]+)\/message$/, '/api/v1/threads/$1/messages')
    .replace(
      /^\/api\/threads\/([^/]+)\/requests\/([^/]+)\/answer$/,
      '/api/v1/threads/$1/interactions/$2/responses',
    )
    .replace(/^\/api\/threads\/([^/]+)\/interrupt$/, '/api/v1/threads/$1/interrupt')
}
const key = () => (scope ? `codex-rc.operations.v1.${scope}` : null)
function persist() {
  const storageKey = key()
  if (!storageKey) return
  try {
    sessionStorage.setItem(
      storageKey,
      JSON.stringify([...operations].map(([path, record]) => [path, { id: record.id }])),
    )
  } catch {
    /* memory fallback */
  }
}
export function setOperationScope(deviceId?: string) {
  if (scope === deviceId) return
  scope = deviceId ?? null
  scopeGeneration++
  operations.clear()
  const storageKey = key()
  if (!storageKey) return
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || '[]')
    for (const entry of saved.slice(0, 100))
      if (Array.isArray(entry) && typeof entry[0] === 'string' && typeof entry[1]?.id === 'string')
        operations.set(canonicalPath(entry[0]), { id: entry[1].id, fingerprint: '' })
  } catch {
    /* malformed storage is ignored */
  }
}
export function outstandingOperations() {
  return [...operations].map(([path, record]) => ({ path, id: record.id }))
}
export function releaseOperation(path: string, id: string) {
  if (operations.get(path)?.id === id) {
    operations.delete(path)
    persist()
  }
}
export function opaqueId() {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) => v.toString(16).padStart(2, '0')).join(
    '',
  )
}

export async function request<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? 'GET' : 'POST',
  signal?: AbortSignal,
  onOperationId?: (id: string) => void,
): Promise<T> {
  path = canonicalPath(path)
  const started = scopeGeneration
  const expectedDevice =
    path.startsWith('/api/v2/') && !['/api/v2/auth/session', '/api/v2/auth/login'].includes(path)
      ? centralDevice
      : path.startsWith('/api/v1/') && path !== '/api/v1/auth/session'
        ? (linkedLocalDevice ?? scope)
        : null
  const isOperation =
    body !== undefined &&
    !path.startsWith('/api/v2/') &&
    (path === '/api/v1/threads' ||
      /\/(message|messages|interrupt|answer|responses|archive|unarchive|settings|queue|reorder|start|resume|fork|compact)$/.test(
        path,
      ) ||
      (/\/api\/v1\/threads\//.test(path) && ['PATCH', 'DELETE'].includes(method)))
  let id: string | undefined
  if (isOperation) {
    const fingerprint = JSON.stringify({ method, body })
    const previous = operations.get(path)
    if (previous?.fingerprint && previous.fingerprint !== fingerprint)
      throw new ApiError('上次操作结果尚未确认，请在操作记录中核对。', 409, previous.id)
    if (!previous && operations.size >= 100) throw new ApiError('待核对操作过多，请先核对。', 409)
    id = previous?.id ?? opaqueId()
    operations.set(path, { id, fingerprint })
    persist()
    onOperationId?.(id)
    body = { ...(body as object), operationId: id }
  }
  const readOnly =
    method === 'GET' ||
    (method === 'POST' && /^\/api\/(?:v1|v2\/targets\/[^/]+)\/threads\/[^/]+\/history-search$/.test(path))
  // Safe reads may be retried; every mutation still makes exactly one attempt.
  // An individual read without a cancellation owner has a bounded retry window.
  const began = Date.now()
  let retryDelay = 350
  let reported = false
  let response: Response
  let result: Record<string, unknown>
  async function attempt(): Promise<{ response: Response; result: Record<string, unknown> }> {
    if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
    if (signal?.aborted && readOnly) throw signal.reason ?? new DOMException('Read cancelled', 'AbortError')
    const controller = readOnly ? new AbortController() : undefined
    const abort = () => controller?.abort(signal?.reason)
    if (controller) signal?.addEventListener('abort', abort, { once: true })
    const timeout = controller
      ? window.setTimeout(() => controller.abort(), /\/(state|auth\/session)$/.test(path) ? 12000 : 25000)
      : undefined
    const connectionError = (status: number) => new ApiError('网络连接异常。', status, undefined, true)
    try {
      let response: Response
      try {
        response = await fetch(tabApiPath(path), {
          credentials: 'same-origin',
          method,
          ...(controller ? { signal: controller.signal } : {}),
          headers: {
            ...(expectedDevice ? { 'X-RC-Device': expectedDevice } : {}),
            ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
          },
          ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
        })
      } catch (e) {
        if (signal?.aborted && readOnly) throw signal.reason ?? e
        if (readOnly) throw connectionError(0)
        throw new ApiError(
          id ? '网络异常，操作结果可能未知，请勿重复操作。' : '网络连接异常，请核对操作结果。',
          0,
          id,
        )
      }
      if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
      if (response.status === 401 && (scope || expectedDevice) && !/^\/api\/v[12]\/auth\//.test(path))
        window.dispatchEvent(new Event(AUTH_EXPIRED))
      let result: Record<string, unknown>
      try {
        result = await response.json()
      } catch (e) {
        if (signal?.aborted && readOnly) throw signal.reason ?? e
        if (readOnly && (response.ok || response.status >= 500)) throw connectionError(response.status)
        throw new ApiError('响应无效，请刷新核对。', response.status, id)
      }
      if (signal?.aborted && readOnly) throw signal.reason ?? new DOMException('Read cancelled', 'AbortError')
      if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
      const targetReadUnavailable =
        path.startsWith('/api/v2/targets/') &&
        response.status === 503 &&
        result?.code === 'TARGET_READ_UNAVAILABLE'
      if (
        readOnly &&
        ((response.status >= 500 && !targetReadUnavailable) ||
          (response.ok && (!result || typeof result !== 'object')))
      )
        throw connectionError(response.status)
      return { response, result }
    } finally {
      clearTimeout(timeout)
      if (controller) signal?.removeEventListener('abort', abort)
    }
  }
  for (;;) {
    try {
      ;({ response, result } = await attempt())
      break
    } catch (e) {
      if (!readOnly || !isTransientReadError(e) || started !== scopeGeneration || signal?.aborted) throw e
      if (!reported) {
        reportReadConnectionLoss()
        reported = true
      }
      // A cancelable view owns its read and stops retries when closed or
      // invalidated. Non-owned reads are retried for up to 45s only.
      if (!signal && Date.now() - began >= 45000) throw e
      await delay(retryDelay, signal)
      retryDelay = Math.min(5000, retryDelay * 2)
    }
  }
  // Only this machine-readable, pre-operation rejection proves the mutation
  // did not execute. Never retry an unknown result, a generic 403 or a failed
  // confirmation; the user must explicitly choose "验证并继续".
  if (
    response.status === 403 &&
    result.code === 'RECENT_AUTH_REQUIRED' &&
    path.startsWith('/api/v2/') &&
    path !== '/api/v2/auth/confirm' &&
    !readOnly &&
    confirmRecent &&
    expectedDevice &&
    started === scopeGeneration
  ) {
    if (!(await confirmRecent(path, method))) throw new IdentityConfirmationCancelled()
    if (started !== scopeGeneration) throw new IdentityConfirmationCancelled()
    ;({ response, result } = await attempt())
  }
  if (!response.ok) {
    if (id && [400, 401, 403, 404, 405, 413, 422, 429].includes(response.status)) releaseOperation(path, id)
    if (id && response.status === 409) {
      try {
        const status = await fetch(`/api/v1/operations/${encodeURIComponent(id)}`, {
          credentials: 'same-origin',
          ...(expectedDevice ? { headers: { 'X-RC-Device': expectedDevice } } : {}),
        }).then((r) => r.json())
        if (started === scopeGeneration && status.state === 'rejected') releaseOperation(path, id)
      } catch {
        /* never assume a failed query proves non-delivery */
      }
    }
    const sentId = body && typeof body === 'object' && 'operationId' in body ? body.operationId : undefined
    const reportedId = id ?? (typeof sentId === 'string' ? sentId : undefined)
    throw new ApiError(
      typeof result.detail === 'string' ? result.detail : '请求失败',
      response.status,
      reportedId,
      false,
      typeof result.code === 'string' ? result.code : undefined,
      typeof result.requestId === 'string' && /^[a-f0-9-]{36}$/i.test(result.requestId)
        ? result.requestId
        : undefined,
    )
  }
  if (id) {
    if (
      result.operationId !== id ||
      result.accepted !== true ||
      !(
        result.state === 'confirmed' ||
        (result.state === 'awaiting_confirmation' && /\/(responses|compact)$/.test(path))
      )
    )
      throw new ApiError('操作确认响应不完整，请核对操作记录。', 503, id)
    if (
      (path === '/api/v1/threads' || /\/(resume|fork)$/.test(path)) &&
      typeof result.resourceId !== 'string'
    )
      throw new ApiError('会话创建或恢复结果缺少标识，请核对操作记录。', 503, id)
    releaseOperation(path, id)
  }
  return result as T
}
