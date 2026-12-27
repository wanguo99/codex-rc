import { connectionText } from '../../connectionText'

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
    public readonly stub = false,
  ) {
    super(
      [
        connectionText(message),
        operationId && ([0, 409].includes(status) || status >= 500) ? '（操作 ID：' + operationId + '）' : '',
        requestId ? '（请求 ID：' + requestId + '）' : '',
      ].join(''),
    )
  }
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

export function beforeDispatch(message: string, operationId?: string, status = 403) {
  return new ApiError(
    message,
    status,
    operationId,
    false,
    'WEB_SCOPE_NOT_READY',
    undefined,
    'before_dispatch',
    'correct',
  )
}

export function unverified(message: string, status: number, operationId?: string) {
  return new ApiError(message, status, operationId, false, undefined, undefined, 'unverified', 'reconcile')
}

function retryAfter(value: string | null) {
  if (!value) return
  // Date.parse also accepts bare fractions and signed numbers as calendar dates.
  const ms = /^\d+$/.test(value)
    ? Number(value) * 1000
    : value.endsWith(' GMT')
      ? Date.parse(value) - Date.now()
      : NaN
  return Number.isSafeInteger(ms) && ms > 0 ? ms : undefined
}

const requestId = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i
export const sessionPath = '/api/v2/auth/session'
const stub = Symbol('X-RC-Stub')
export function isStubResponse(value: unknown) {
  return value instanceof ApiError ? value.stub : !!value && typeof value === 'object' && stub in value
}

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

// Keep scope, operation and per-domain validation in the typed v2 adapters.
// Guard envelope fields used before a caller can safely inspect a result.
function valid(path: string, method: string, value: unknown, file?: File) {
  if (path === '/api/v2/session-order') return Array.isArray(value) && value.every(record)
  if (!record(value)) return false
  if (file) return value.name === file.name && value.size === file.size
  if (path === sessionPath)
    return (
      typeof value.authenticated === 'boolean' &&
      (value.loginVersion == null || typeof value.loginVersion === 'string')
    )
  if (path === '/api/v2/auth/login' || path === '/api/v2/auth/password') return value.authenticated === true
  if (path === '/api/v2/appearance')
    return Number.isSafeInteger(value.revision) && (value.settings === null || record(value.settings))
  if (path === '/api/v2/targets' && method === 'GET') return Array.isArray(value.items)
  return true
}

type Reply = {
  path: string
  method: string
  status: number
  value: unknown
  header: (name: string) => string | null
  operationId?: string
  file?: File
  readOnly?: boolean
  retryReads?: boolean
}

export function decodeReply<T>({
  path,
  method,
  status,
  value,
  header,
  operationId,
  file,
  readOnly,
  retryReads,
}: Reply): T {
  const marked = header('X-RC-Stub') === 'true'
  const body = record(value) ? value : undefined
  if (status < 200 || status >= 300) {
    const code = typeof body?.code === 'string' ? body.code : undefined
    const transient = !!(
      readOnly &&
      retryReads &&
      status >= 500 &&
      !marked &&
      !(path.startsWith('/api/v2/targets/') && status === 503 && code === 'TARGET_READ_UNAVAILABLE')
    )
    throw new ApiError(
      transient
        ? '网络连接异常。'
        : typeof body?.detail === 'string'
          ? body.detail
          : file
            ? '上传未确认，请核对目标目录后重试。'
            : '请求失败',
      status,
      operationId,
      transient,
      code,
      typeof body?.requestId === 'string' && requestId.test(body.requestId) ? body.requestId : undefined,
      typeof body?.phase === 'string' ? body.phase : undefined,
      typeof body?.nextAction === 'string' ? body.nextAction : undefined,
      retryAfter(header('Retry-After')),
      marked,
    )
  }
  if (marked) {
    // These optional lists are joined with enrollment policy and user access
    // reads. Never publish an entry supplied by a placeholder or mask a write.
    if (
      method === 'GET' &&
      [
        '/api/v2/environment-requests',
        '/api/v2/admin/account-tickets',
        '/api/v2/admin/open-invitations',
      ].includes(path) &&
      Array.isArray(body?.items) &&
      !body.items.length
    )
      return { items: [], [stub]: true } as T
    throw new ApiError(
      '当前服务暂不支持此操作。',
      status,
      operationId,
      false,
      'NOT_IMPLEMENTED',
      undefined,
      readOnly ? undefined : 'unverified',
      readOnly ? undefined : 'reconcile',
      undefined,
      true,
    )
  }
  // An interrupted upstream read can return JSON null or a primitive. Preserve
  // the reader's bounded backoff, including the transcript's own retry policy.
  if (readOnly && (!value || typeof value !== 'object'))
    throw new ApiError('网络连接异常。', status, undefined, true)
  if ((file && status !== 201) || !valid(path, method, value, file)) {
    const message = !file
      ? '响应无效，请刷新核对。'
      : status === 201 && body
        ? '上传回执不匹配，请核对目标目录。'
        : '上传未确认，请核对目标目录后重试。'
    throw readOnly ? new ApiError(message, status) : unverified(message, status, operationId)
  }
  return value as T
}
