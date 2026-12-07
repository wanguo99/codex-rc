import { ApiError } from './api'
export type { LifecycleAction, BatchLifecycleAction } from './domain/lifecycle'
// Only explicit server rejections may be followed by another selected operation.
// Stop after transport errors, stale identity or any uncertain operation.
export function lifecycleFailure(error: unknown): {
  state: 'rejected' | 'unknown'
  stop: boolean
  message: string
} {
  const message = error instanceof Error ? error.message : '操作失败'
  if (error instanceof ApiError) {
    if ([400, 401, 403, 404, 409, 422, 429].includes(error.status))
      return { state: 'rejected', stop: [401, 403, 429].includes(error.status), message }
  }
  return { state: 'unknown', stop: true, message }
}
