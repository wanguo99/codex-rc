import { ApiError, readRetryDelay } from './requestFailure'

export function workspaceReadReason(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 429) return error.retryAfterMs ? '设备读取繁忙，正在重试' : '请求频率过高，稍后重试'
    if (error.status === 409) return '设备连接已变化'
    if (error.status >= 500) return '设备暂时无响应'
  }
  if (error instanceof DOMException && error.name === 'TimeoutError') return '读取超时，正在重试'
  return '读取失败，正在重试'
}

export function catalogFailure(cause: unknown) {
  if (cause instanceof ApiError) {
    const { status } = cause
    if (status === 401) return 'expired'
    if (status === 403 || status === 404) return 'denied'
    if (status === 405 || cause.stub) return 'unsupported'
    if (status === 409) return 'conflict'
    if (status === 0 || status === 429 || status >= 500) return 'transient'
  }
  if (cause instanceof DOMException && cause.name === 'TimeoutError') return 'transient'
}

// A zero delay asks the catalog to use its ordinary bounded backoff.
export function messageTimeRetryDelay(error: unknown) {
  const wait = readRetryDelay(error)
  if (wait) return wait
  if (
    (error instanceof ApiError &&
      !error.stub &&
      (error.transientRead || [502, 503, 504].includes(error.status))) ||
    error instanceof TypeError ||
    (error instanceof DOMException && error.name === 'TimeoutError')
  )
    return 0
}
