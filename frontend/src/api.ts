import type { components } from './generated-api'
export type ApiSchema<T extends keyof components['schemas']> = components['schemas'][T]

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly operationId?: string,
  ) {
    super(operationId && [0, 409, 503].includes(status) ? `${message}（操作 ID：${operationId}）` : message)
  }
}

type Operation = { id: string; fingerprint: string }
const operations = new Map<string, Operation>()
let scope: string | null = null
let scopeGeneration = 0
export const AUTH_EXPIRED = 'codex-rc:auth-expired'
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
export function clearOperations() {
  const storageKey = key()
  if (storageKey)
    try {
      sessionStorage.removeItem(storageKey)
    } catch {}
  operations.clear()
  scope = null
  scopeGeneration++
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
  const isOperation =
    body !== undefined &&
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
    method === 'GET' || (method === 'POST' && /^\/api\/v1\/threads\/[^/]+\/history-search$/.test(path))
  let response: Response
  try {
    response = await fetch(path, {
      credentials: 'same-origin',
      method,
      ...(signal && readOnly ? { signal } : {}),
      ...(body !== undefined
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {}),
    })
  } catch (e) {
    if (signal?.aborted && readOnly) throw e
    throw new ApiError(id ? '网络异常，操作结果可能未知，请勿重复操作。' : '网络连接异常。', 0, id)
  }
  if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', 409)
  if (response.status === 401 && scope && !['/api/v1/auth/login', '/api/v1/auth/pair'].includes(path))
    window.dispatchEvent(new Event(AUTH_EXPIRED))
  let result: Record<string, unknown>
  try {
    result = await response.json()
  } catch {
    throw new ApiError('响应无效，请刷新核对。', response.status, id)
  }
  if (started !== scopeGeneration) throw new ApiError('登录会话已变化。', response.status, id)
  if (!response.ok) {
    if (id && [400, 401, 403, 404, 405, 413, 422, 429].includes(response.status)) releaseOperation(path, id)
    if (id && response.status === 409) {
      try {
        const status = await fetch(`/api/v1/operations/${encodeURIComponent(id)}`, {
          credentials: 'same-origin',
        }).then((r) => r.json())
        if (status.state === 'rejected') releaseOperation(path, id)
      } catch {
        /* never assume a failed query proves non-delivery */
      }
    }
    throw new ApiError(typeof result.detail === 'string' ? result.detail : '请求失败', response.status, id)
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
