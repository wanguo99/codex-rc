import { reserveRead } from './workspace/readSlots'
import type { components } from './generated-api-v2'
import { connectionText } from './connectionText'
export type ApiSchema<T extends keyof components['schemas']> = components['schemas'][T]

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly operationId?: string,
    public readonly transientRead = false,
    public readonly code?: string,
    public readonly requestId?: string,
    public readonly phase?: string,
    public readonly nextAction?: string,
    public readonly retryAfterMs?: number,
  ) {
    super(
      [
        connectionText(message),
        operationId && ([0, 409].includes(status) || status >= 500) ? `（操作 ID：${operationId}）` : '',
        requestId ? `（请求 ID：${requestId}）` : '',
      ].join(''),
    )
  }
}

// Only an authoritative interaction detail may invalidate the session during
// answer preflight. Control, journal and response errors have different scopes.
export class InteractionDenied extends ApiError {}

let scopeGeneration = 0
let sessionDevice: string | null = null
let mutationReady: (() => boolean) | null = null
export function bindMutationReadiness(handler: typeof mutationReady) {
  mutationReady = handler
}
// A status alone cannot distinguish validation from an unavailable post-write receipt.
export function definitelyNotSent(error: unknown) {
  return (
    error instanceof ApiError &&
    error.phase === 'before_dispatch' &&
    error.nextAction === 'correct' &&
    !!error.code &&
    error.code !== 'OPERATION_ID_CONFLICT'
  )
}

function retryAfter(response: Response) {
  const value = response.headers.get('Retry-After')
  if (!value) return undefined
  const ms = /^\d+$/.test(value) ? Number(value) * 1000 : Date.parse(value) - Date.now()
  return Number.isFinite(ms) && ms > 0 ? ms : undefined
}
export function bindSessionDevice(id: string | null, invalidate = false) {
  if (invalidate || sessionDevice !== id) scopeGeneration++
  sessionDevice = id
}
export const AUTH_EXPIRED = 'codex-rc:auth-expired'
export const READ_CONNECTION_LOST = 'codex-rc:read-connection-lost'
export const READ_CONNECTION_RESTORED = 'codex-rc:read-connection-restored'
let readConnectionLost = false
export const isTransientReadError = (error: unknown) => error instanceof ApiError && error.transientRead
export function temporaryTranscriptFailure(error: unknown): error is ApiError {
  return error instanceof ApiError && (error.transientRead || error.status === 429 || error.status >= 500)
}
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

// A full Web rate window also returns 429. Only read-slot contention
// carries a short, explicit retry interval.
export function readRetryDelay(error: unknown) {
  if (!(error instanceof ApiError) || error.status !== 429) return
  const wait = error.retryAfterMs
  return wait && wait <= 3000 ? wait : undefined
}

// Only the explicitly selected workspace GETs may wait for a read slot.
// Keep the original browser identity and the caller's deadline across retries.
export async function getWhenAvailable<T>(
  path: string,
  signal: AbortSignal,
  onBusy?: () => void,
  unavailable?: () => Error,
): Promise<T> {
  const generation = scopeGeneration
  for (let attempt = 0; ; attempt++) {
    if (generation !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
    try {
      return await request<T>(path, undefined, 'GET', signal, true, unavailable)
    } catch (error) {
      // A restored tab can reach preferences just before WSS starts restoring SSH.
      // Never retry an explicit stale scope, a local identity error or a write.
      const restoring =
        attempt === 0 &&
        error instanceof ApiError &&
        error.status === 409 &&
        error.requestId &&
        !error.code &&
        /^\/api\/v2\/targets\/[^/]+\/preferences$/.test(path)
      const wait = restoring ? 500 : readRetryDelay(error)
      if (signal.aborted || !wait || attempt >= 2) throw error
      onBusy?.()
      await delay(wait + Math.floor(Math.random() * 150), signal)
    }
  }
}

export function opaqueId() {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) => v.toString(16).padStart(2, '0')).join(
    '',
  )
}

let loginVersion = ''
export async function request<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? 'GET' : 'POST',
  signal?: AbortSignal,
  readPolicy: boolean | 'quota' = true,
  unavailable?: () => Error,
): Promise<T> {
  if (!path.startsWith('/api/v2/')) throw new ApiError('不支持的 API 路径。', 400)
  const started = scopeGeneration
  const publicRequest =
    (method === 'GET' && path === '/api/v2/auth/session') ||
    (method === 'POST' &&
      [
        '/api/v2/auth/login',
        '/api/v2/auth/register',
        '/api/v2/auth/recover',
        '/api/v2/auth/account-tickets/consume',
      ].includes(path))
  const expectedDevice = publicRequest ? null : sessionDevice
  // Do not let a stale component run a private request in the gap between
  // invalidation and unmount. In particular, never send it with a new cookie
  // but without its verified device binding.
  if (!publicRequest && !expectedDevice) throw new ApiError('登录会话已变化。', 409)
  const readOnly =
    method === 'GET' ||
    (method === 'POST' &&
      /^\/api\/v2\/targets\/[^/]+\/(?:directory-tree|threads\/[^/]+\/history-search)$/.test(path))
  // Transcript views own their retry and error UI. Leave room for the
  // server's 25 s deadline and its diagnostic response on a slow link.
  const transcript = method === 'GET' && /\/transcript(?:\?|$)/.test(path)
  if (transcript) readPolicy = false
  // Safe reads may be retried; every mutation still makes exactly one attempt.
  // An individual read without a cancellation owner has a bounded retry window.
  const began = Date.now()
  let retryDelay = 350
  let response: Response
  let result: Record<string, unknown>
  async function attempt(): Promise<{ response: Response; result: Record<string, unknown> }> {
    if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
    if (!readOnly && !publicRequest && path !== '/api/v2/auth/password' && !mutationReady?.())
      throw new ApiError(
        '连接状态待核对，请恢复后重新操作。',
        403,
        undefined,
        false,
        'WEB_SCOPE_NOT_READY',
        undefined,
        'before_dispatch',
        'correct',
      )
    if (signal?.aborted) {
      if (readOnly) throw signal.reason ?? new DOMException('Read cancelled', 'AbortError')
      throw new ApiError(
        '操作已取消，未发送。',
        403,
        undefined,
        false,
        'WEB_SCOPE_NOT_READY',
        undefined,
        'before_dispatch',
        'correct',
      )
    }
    // Bound each update request without timing out the separate identity prompt or retrying a POST.
    const updateRequest =
      path === '/api/v2/admin/updates' &&
      method === 'POST' &&
      ['check', 'install'].includes((body as { action?: string } | null)?.action ?? '')
    const controller = readOnly || updateRequest ? new AbortController() : undefined
    const abort = () => controller?.abort(signal?.reason)
    if (controller) signal?.addEventListener('abort', abort, { once: true })
    const timeout = controller
      ? window.setTimeout(
          () => controller.abort(),
          transcript ? 30000 : /\/(state|auth\/session)$/.test(path) ? 12000 : 25000,
        )
      : undefined
    const connectionError = (status: number) => new ApiError('网络连接异常。', status, undefined, true)
    try {
      let response: Response
      try {
        response = await fetch(path, {
          credentials: 'same-origin',
          keepalive: method === 'PATCH' && path.includes('/reading?'),
          method,
          signal: controller?.signal ?? signal,
          headers: {
            ...(expectedDevice ? { 'X-RC-Device': expectedDevice } : {}),
            ...(path === '/api/v2/auth/login' ? { 'X-RC-Login': loginVersion } : {}),
            ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
          },
          ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
        })
      } catch (e) {
        if (signal?.aborted && readOnly) throw signal.reason ?? e
        if (readOnly) throw connectionError(0)
        throw new ApiError('网络连接异常，请核对操作结果。', 0)
      }
      if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
      if (signal?.aborted && readOnly) throw signal.reason
      // Withdraw stale details at headers. A broken or stalled error body
      // must not mask a quota denial or defer the normal 401 identity check.
      if (
        readOnly &&
        ((response.status === 503 && unavailable) ||
          ([401, 403].includes(response.status) && readPolicy === 'quota'))
      ) {
        void response.body?.cancel().catch(() => {})
        if (response.status === 503 && unavailable) throw unavailable()
        return { response, result: {} }
      }
      let result: Record<string, unknown>
      try {
        result = await response.json()
      } catch (e) {
        if (signal?.aborted && readOnly) throw signal.reason ?? e
        if (readOnly && (response.ok || (response.status >= 500 && readPolicy !== 'quota')))
          throw connectionError(response.status)
        throw new ApiError('响应无效，请刷新核对。', response.status)
      }
      if (signal?.aborted && readOnly) throw signal.reason ?? new DOMException('Read cancelled', 'AbortError')
      if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
      if (response.ok && path === '/api/v2/auth/session') loginVersion = String(result.loginVersion ?? '')
      const targetReadUnavailable =
        path.startsWith('/api/v2/targets/') &&
        response.status === 503 &&
        result?.code === 'TARGET_READ_UNAVAILABLE'
      if (
        readOnly &&
        ((readPolicy === true && response.status >= 500 && !targetReadUnavailable) ||
          (response.ok && (!result || typeof result !== 'object')))
      )
        throw connectionError(response.status)
      return { response, result }
    } finally {
      clearTimeout(timeout)
      if (controller) signal?.removeEventListener('abort', abort)
    }
  }
  for (let retries = 0; ; retries++) {
    try {
      const slot = method === 'GET' ? reserveRead(path, signal) : undefined
      const release = slot && (await slot)
      try {
        ;({ response, result } = await attempt())
      } finally {
        release?.()
      }
      break
    } catch (e) {
      if (
        !readPolicy ||
        (readPolicy === 'quota' && retries >= 1) ||
        !readOnly ||
        !isTransientReadError(e) ||
        started !== scopeGeneration ||
        signal?.aborted
      )
        throw e
      if (!retries) reportReadConnectionLoss()
      // A cancelable view owns its read and stops retries when closed or
      // invalidated. Non-owned reads are retried for up to 45s only.
      if (!signal && Date.now() - began >= 45000) throw e
      await delay(retryDelay, signal)
      retryDelay = Math.min(5000, retryDelay * 2)
    }
  }
  if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
  if (signal?.aborted && readOnly) throw signal.reason
  if (!response.ok) {
    if (response.status === 401 && expectedDevice && !/^\/api\/v2\/auth\//.test(path))
      window.dispatchEvent(new Event(AUTH_EXPIRED))
    const sentId = body && typeof body === 'object' && 'operationId' in body ? body.operationId : undefined
    const reportedId = typeof sentId === 'string' ? sentId : undefined
    throw new ApiError(
      typeof result.detail === 'string' ? result.detail : '请求失败',
      response.status,
      reportedId,
      false,
      typeof result.code === 'string' ? result.code : undefined,
      typeof result.requestId === 'string' && /^[a-f0-9-]{36}$/i.test(result.requestId)
        ? result.requestId
        : undefined,
      typeof result.phase === 'string' ? result.phase : undefined,
      typeof result.nextAction === 'string' ? result.nextAction : undefined,
      retryAfter(response),
    )
  }
  return result as T
}

export async function uploadFile<T>(
  path: string,
  file: File,
  directoryVersion: string,
  signal: AbortSignal,
  progress: (sent: number) => void,
): Promise<T> {
  const started = scopeGeneration
  const expectedDevice = sessionDevice
  if (!expectedDevice || !path.startsWith('/api/v2/')) throw new ApiError('登录会话已变化。', 409)
  if (!mutationReady?.()) throw new ApiError('连接状态待核对，请恢复后重新操作。', 403)
  if (signal.aborted) throw signal.reason
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const abort = () => xhr.abort()
    const cleanup = () => signal.removeEventListener('abort', abort)
    xhr.open('POST', path)
    xhr.responseType = 'json'
    xhr.setRequestHeader('X-RC-Device', expectedDevice)
    xhr.setRequestHeader('X-RC-File-Name', encodeURIComponent(file.name))
    xhr.setRequestHeader('X-RC-Project-Directory-Version', directoryVersion)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.upload.onprogress = (event) => {
      if (started === scopeGeneration && !signal.aborted) progress(event.loaded)
    }
    xhr.onload = () => {
      cleanup()
      if (started !== scopeGeneration) {
        reject(new ApiError('登录会话已变化。', 409))
        return
      }
      const result = xhr.response as Record<string, unknown> | null
      if (xhr.status === 201 && result && typeof result === 'object') {
        resolve(result as T)
        return
      }
      if (xhr.status === 401) window.dispatchEvent(new Event(AUTH_EXPIRED))
      reject(
        new ApiError(
          typeof result?.detail === 'string' ? result.detail : '上传未确认，请核对目标目录后重试。',
          xhr.status,
          undefined,
          false,
          typeof result?.code === 'string' ? result.code : undefined,
          typeof result?.requestId === 'string' && /^[a-f0-9-]{36}$/i.test(result.requestId)
            ? result.requestId
            : undefined,
        ),
      )
    }
    xhr.onerror = () => {
      cleanup()
      reject(new ApiError('上传连接异常，请核对目标目录后重试。', 0))
    }
    xhr.onabort = () => {
      cleanup()
      reject(signal.reason ?? new DOMException('Upload cancelled', 'AbortError'))
    }
    signal.addEventListener('abort', abort, { once: true })
    try {
      xhr.send(file)
    } catch (error) {
      cleanup()
      reject(error)
    }
  })
}
