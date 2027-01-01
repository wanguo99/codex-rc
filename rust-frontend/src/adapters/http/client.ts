import { readRetryDelay } from '../../shared/requestFailure'
import { reserveRead } from './readSlots'
import { ApiError, beforeDispatch, decodeReply, sessionPath, unverified } from './reply'
export { ApiError, definitelyNotSent, isStubResponse } from './reply'

const MAX_READ_BACKOFF_MS = 5000
const LOGIN_CHANGED = '登录会话已变化。'
const MUTATION_UNAVAILABLE = '连接状态待核对，请恢复后重新操作。'
const loginChanged = () => new ApiError(LOGIN_CHANGED, 409)
let scopeGeneration = 0
// Detached views may still have mutations in flight. Block an automatic
// asset reload until all writes in this device generation have settled.
let pendingWrites = 0
export const hasPendingWrites = () => pendingWrites !== 0
function finishWrite(generation: number) {
  if (generation === scopeGeneration) pendingWrites--
}

let readLifetime = new AbortController()
// Capture at mount. A continuation must not start a new read or mutation
// after device replacement, even when the same device ID is bound again.
export function deviceLifetime(): AbortSignal {
  return readLifetime.signal
}
let sessionDevice: string | null = null
let mutationReady: (() => boolean) | null = null
export function bindMutationReadiness(handler: typeof mutationReady) {
  mutationReady = handler
}
export function bindSessionDevice(id: string | null, invalidate = false) {
  const changed = invalidate || sessionDevice !== id
  sessionDevice = id
  if (changed) {
    scopeGeneration++
    pendingWrites = 0
    const previous = readLifetime
    readLifetime = new AbortController()
    waitingForPaint = undefined
    previous.abort(loginChanged())
  }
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

// A degraded workspace can start identity verification while its regular
// reads are already waiting for paint. Reuse the existing wake-up without
// starting a new timer, taking the browser login lock or approving a write.
let waitingForPaint: { readers: number; resume: Set<() => void> } | undefined
function canAwaitPaint() {
  return (
    globalThis.document?.visibilityState === 'visible' && typeof window.requestAnimationFrame === 'function'
  )
}
// Register before announcing the interruption. A poll or an event listener
// may request identity before the first 350 ms backoff has expired.
function trackRetryPaint(signal: AbortSignal) {
  const waiting = (waitingForPaint ??= { readers: 0, resume: new Set() })
  waiting.readers++
  return () => {
    if (waitingForPaint !== waiting) return
    waiting.readers--
    // One paint covers all earlier interruptions. A revoked reader cannot
    // speak for its peers, but the last one must release the independent poll.
    if (signal.aborted && waiting.readers) return
    waitingForPaint = undefined
    for (const ready of waiting.resume) ready()
  }
}
export function waitForRetryPaint(owner: AbortSignal) {
  const waiting = waitingForPaint?.resume
  if (!waiting || !sessionDevice || !readConnectionLost || !canAwaitPaint()) return
  // Keep this device generation through both the wake-up and the lock queue.
  const signal = AbortSignal.any([owner, readLifetime.signal])
  return new Promise<AbortSignal>((resolve, reject) => {
    signal.throwIfAborted()
    const ready = () => {
      waiting.delete(ready)
      signal.removeEventListener('abort', ready)
      if (signal.aborted) reject(signal.reason)
      else resolve(signal)
    }
    waiting.add(ready)
    signal.addEventListener('abort', ready, { once: true })
  })
}

// A cancelled GET can reject while the old document is still visible. Let
// the next paint confirm it can resume. Never depend on a frame arriving.
function retryFrame(signal: AbortSignal, maxWait: number) {
  if (!canAwaitPaint()) return
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const finish = () => {
      clearTimeout(timer)
      window.cancelAnimationFrame(frame)
      signal.removeEventListener('abort', finish)
      if (signal.aborted) reject(signal.reason)
      else resolve()
    }
    const timer = window.setTimeout(finish, maxWait)
    const frame = window.requestAnimationFrame(finish)
    signal.addEventListener('abort', finish, { once: true })
  })
}

// H064 retries transport loss once. Any explicit refusal ends the read.
// The owning usage read supplies the original deadline and refresh interval.
function quotaRetry(path: string, method: string, onFirstDispatch?: () => void) {
  if (method === 'GET' && /^\/api\/v2\/targets\/[^/?]+\/limits(?:\?|$)/.test(path))
    return { retried: false, onFirstDispatch }
}

// Only the explicitly selected workspace GETs may wait for a read slot.
// Keep the original browser identity and the caller's deadline across retries.
export async function getWhenAvailable<T>(
  path: string,
  signal: AbortSignal,
  onBusy?: () => void,
  onFirstDispatch?: () => void,
): Promise<T> {
  const generation = scopeGeneration
  const quotaRead = quotaRetry(path, 'GET', onFirstDispatch)
  signal = AbortSignal.any([signal, readLifetime.signal])
  for (let attempt = 0; ; attempt++) {
    if (generation !== scopeGeneration) throw loginChanged()
    try {
      return await request<T>(path, undefined, 'GET', signal, true, quotaRead)
    } catch (error) {
      // A restored tab can reach preferences just before WSS starts restoring SSH.
      // Never retry an explicit stale scope, a local identity error or a write.
      const restoring =
        attempt === 0 &&
        error instanceof ApiError &&
        error.status === 409 &&
        !error.stub &&
        error.requestId &&
        !error.code &&
        /^\/api\/v2\/targets\/[^/]+\/preferences$/.test(path)
      const wait = restoring ? 500 : readRetryDelay(error)
      if (signal.aborted || !wait || attempt >= 2 || quotaRead) throw error
      onBusy?.()
      await delay(wait + Math.floor(Math.random() * 150), signal)
    }
  }
}

let loginVersion = ''
export async function request<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? 'GET' : 'POST',
  signal?: AbortSignal,
  retryReads = true,
  quotaRead = quotaRetry(path, method),
): Promise<T> {
  if (!path.startsWith('/api/v2/')) throw new ApiError('不支持的 API 路径。', 400)
  const started = scopeGeneration
  const operationId =
    body && typeof body === 'object' && 'operationId' in body && typeof body.operationId === 'string'
      ? body.operationId
      : undefined
  const publicRequest =
    (method === 'GET' && path === sessionPath) ||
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
  const readOnly =
    method === 'GET' ||
    (method === 'POST' &&
      /^\/api\/v2\/targets\/[^/]+\/(?:directory-tree|threads\/[^/]+\/history-search)$/.test(path))
  if (!publicRequest && !expectedDevice) throw beforeDispatch(LOGIN_CHANGED, operationId, 409)
  // Losing the device after dispatch invalidates the result, not the write.
  function checkReplyScope() {
    if (started === scopeGeneration) return
    if (readOnly) throw loginChanged()
    throw unverified(LOGIN_CHANGED, 409, operationId)
  }
  const owned = !!signal
  if (readOnly) signal = signal ? AbortSignal.any([signal, readLifetime.signal]) : readLifetime.signal
  // Transcript views own their retry and error UI. Leave room for the
  // server's 25 s deadline and its diagnostic response on a slow link.
  const transcript = method === 'GET' && /\/transcript(?:\?|$)/.test(path)
  const shortRead =
    method === 'GET' && (path === sessionPath || /^\/api\/v2\/targets\/[^/?]+\/status(?:\?|$)/.test(path))
  if (transcript) retryReads = false
  // Safe reads may be retried; every mutation still makes exactly one attempt.
  // An individual read without a cancellation owner has a bounded retry window.
  const retryUntil = owned ? Infinity : Date.now() + 45000
  let interruptedBody: ApiError | undefined
  let retryDelay = 350
  let reported = false
  async function attempt(): Promise<T> {
    if (started !== scopeGeneration) throw loginChanged()
    if (!readOnly && !publicRequest && path !== '/api/v2/auth/password' && !mutationReady?.())
      throw beforeDispatch(MUTATION_UNAVAILABLE, operationId)
    if (signal?.aborted) {
      if (readOnly) throw signal.reason ?? new DOMException('Read cancelled', 'AbortError')
      throw beforeDispatch('操作已取消，未发送。', operationId)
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
      ? window.setTimeout(() => controller.abort(), transcript ? 30000 : shortRead ? 12000 : 25000)
      : undefined
    const connectionError = (status: number) => new ApiError('网络连接异常。', status, undefined, true)
    if (!readOnly) pendingWrites++
    try {
      let response: Response
      if (quotaRead && !quotaRead.retried) quotaRead.onFirstDispatch?.()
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
        throw unverified('网络连接异常，请核对操作结果。', 0, operationId)
      }
      checkReplyScope()
      if (signal?.aborted && readOnly) throw signal.reason
      // A current H064 denial invalidates the displayed quota even if its
      // body is interrupted. Never wait for JSON to recheck this login.
      if (quotaRead && (response.status === 401 || response.status === 403)) {
        void response.body?.cancel().catch(() => {})
        if (response.status === 403) throw new ApiError('无法读取目标额度。', 403)
        window.dispatchEvent(new Event(AUTH_EXPIRED))
        throw new ApiError(LOGIN_CHANGED, 401)
      }
      // A 503 already invalidates H091. Do not wait for a stalled body
      // or let transport retries keep a stale approval on screen.
      if (method === 'GET' && response.status === 503 && path.endsWith('/interactions')) {
        void response.body?.cancel().catch(() => {})
        throw new ApiError('暂时无法核验待处理请求。', 503)
      }
      let value: unknown
      try {
        value = await response.json()
      } catch (e) {
        if (signal?.aborted && readOnly) throw signal.reason ?? e
        if (response.headers.get('X-RC-Stub') !== 'true') {
          if (readOnly && (response.ok || (!quotaRead && response.status >= 500))) {
            const failure = connectionError(response.status)
            // A successful status only confirms the headers. Navigation may
            // still interrupt the body. Keep the original status for callers.
            if (
              response.ok &&
              (e instanceof TypeError || (e instanceof DOMException && e.name === 'AbortError'))
            )
              interruptedBody = failure
            throw failure
          }
          const message = '响应无效，请刷新核对。'
          throw readOnly
            ? new ApiError(message, response.status)
            : unverified(message, response.status, operationId)
        }
      }
      if (signal?.aborted && readOnly) throw signal.reason
      checkReplyScope()
      if (response.status === 401 && expectedDevice && !/^\/api\/v2\/auth\//.test(path))
        window.dispatchEvent(new Event(AUTH_EXPIRED))
      const result = decodeReply<T>({
        path,
        method,
        value,
        status: response.status,
        header: (name) => response.headers.get(name),
        operationId,
        readOnly,
        retryReads: retryReads && !quotaRead,
      })
      if (path === sessionPath) loginVersion = (value as { loginVersion?: string }).loginVersion ?? ''
      return result
    } finally {
      if (!readOnly) finishWrite(started)
      clearTimeout(timeout)
      if (controller) signal?.removeEventListener('abort', abort)
    }
  }
  for (;;) {
    try {
      const slot = method === 'GET' ? reserveRead(path, signal) : undefined
      const release = slot && (await slot)
      try {
        const result = await attempt()
        checkReplyScope()
        if (readOnly) signal?.throwIfAborted()
        return result
      } finally {
        release?.()
      }
    } catch (e) {
      if (
        !retryReads ||
        !readOnly ||
        !isTransientReadError(e) ||
        started !== scopeGeneration ||
        signal?.aborted
      )
        throw e
      // A cancelable view owns its read and stops retries when closed or
      // invalidated. Non-owned reads are retried for up to 45s only.
      const networkRead =
        method === 'GET' && e instanceof ApiError && (e.status === 0 || e === interruptedBody)
      const failedAt = Date.now()
      const remaining = retryUntil - failedAt
      const budget = Math.min(MAX_READ_BACKOFF_MS, remaining)
      const releasePaint = networkRead && signal && retryDelay < budget ? trackRetryPaint(signal) : undefined
      try {
        if (!reported) {
          reportReadConnectionLoss()
          reported = true
        }
        if (remaining <= 0 || quotaRead?.retried) throw e
        if (quotaRead) quotaRead.retried = true
        await delay(networkRead ? Math.min(retryDelay, remaining) : retryDelay, signal)
        if (networkRead && signal) {
          // Paint may use only the unused part of this backoff interval.
          const maxWait = failedAt + budget - Date.now()
          if (maxWait > 0) await retryFrame(signal, maxWait)
          if (Date.now() >= retryUntil) throw e
        }
      } finally {
        releasePaint?.()
      }
      retryDelay = Math.min(MAX_READ_BACKOFF_MS, retryDelay * 2)
    }
  }
}

export async function uploadFile<T>(
  path: string,
  file: File,
  version: string,
  signal: AbortSignal,
  progress: (sent: number) => void,
): Promise<T> {
  const started = scopeGeneration
  const expectedDevice = sessionDevice
  if (!expectedDevice || !path.startsWith('/api/v2/')) throw loginChanged()
  if (!mutationReady?.()) throw new ApiError(MUTATION_UNAVAILABLE, 403)
  signal.throwIfAborted()
  pendingWrites++
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const abort = () => xhr.abort()
    const cleanup = () => signal.removeEventListener('abort', abort)
    xhr.open('POST', path)
    xhr.responseType = 'json'
    xhr.setRequestHeader('X-RC-Device', expectedDevice)
    xhr.setRequestHeader('X-RC-File-Name', encodeURIComponent(file.name))
    xhr.setRequestHeader('X-RC-Project-Directory-Version', version)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.upload.onprogress = (event) => {
      if (started === scopeGeneration && !signal.aborted) progress(event.loaded)
    }
    xhr.onload = () => {
      cleanup()
      if (started !== scopeGeneration) {
        reject(loginChanged())
        return
      }
      if (xhr.status === 401) window.dispatchEvent(new Event(AUTH_EXPIRED))
      try {
        resolve(
          decodeReply<T>({
            path,
            method: 'POST',
            status: xhr.status,
            value: xhr.response,
            header: (name) => xhr.getResponseHeader?.(name) ?? null,
            file,
            version,
          }),
        )
      } catch (error) {
        reject(error)
      }
    }
    xhr.onerror = () => {
      cleanup()
      reject(unverified('上传连接异常，请核对目标目录后重试。', 0))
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
  }).finally(() => finishWrite(started))
}
