import { ApiError } from '../../shared/requestFailure'
import { isStubResponse } from '../http/reply'

export function managementFailure(error: unknown) {
  const status = error instanceof ApiError ? error.status : 0
  return {
    expired: status === 401,
    missing: status === 404 && !isStubResponse(error),
    needsCredentials:
      status === 409 &&
      error instanceof ApiError &&
      !error.stub &&
      error.code === 'SAVED_SSH_CREDENTIALS_UNAVAILABLE',
    inaccessible: status === 403 || status === 404,
    message:
      isStubResponse(error) ||
      [405, 501].includes(status) ||
      (status === 404 && error instanceof Error && ['Not Found', '请求失败'].includes(error.message))
        ? '当前服务暂不支持此操作。'
        : error instanceof Error
          ? error.message
          : '连接暂不可用。',
  }
}
