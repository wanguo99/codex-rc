export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly operationId?: string,
  ) {
    super(message)
  }
}

// Keep an uncertain logical operation's ID stable until its result is known.
// No background or automatic retries; this map is memory-only and cleared on logout.
const operations = new Map<string, { id: string; body: string }>()
export function clearOperations() {
  operations.clear()
}
export async function request<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? 'GET' : 'POST',
): Promise<T> {
  const isOperation =
    body !== undefined &&
    (path === '/api/v1/threads' ||
      /\/(message|interrupt|answer|archive|unarchive|settings|queue|reorder|start)$/.test(path) ||
      (/\/api\/v1\/threads\//.test(path) && ['PATCH', 'DELETE'].includes(method)))
  let id: string | undefined
  if (isOperation) {
    const fingerprint = JSON.stringify(body)
    const previous = operations.get(path)
    if (previous && previous.body !== fingerprint)
      throw new ApiError('上次操作结果尚未确认，请刷新并在原终端核对。', 409, previous.id)
    id = previous?.id ?? crypto.randomUUID()
    operations.set(path, { id, body: fingerprint })
    body = { ...(body as object), operationId: id }
  }
  let response: Response
  try {
    response = await fetch(path, {
      credentials: 'same-origin',
      method,
      ...(body !== undefined
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {}),
    })
  } catch {
    throw new ApiError(id ? '网络异常，操作结果可能未知，请勿重复操作。' : '网络连接异常。', 0, id)
  }
  let result: Record<string, unknown>
  try {
    result = await response.json()
  } catch {
    throw new ApiError('响应无效，请刷新核对。', response.status, id)
  }
  if (!response.ok) {
    // A known validation failure may be retried as a new deliberate action; ambiguous transport results retain the ID.
    if (id && [400, 401, 403, 404, 422].includes(response.status)) operations.delete(path)
    if (id && response.status === 409) {
      try {
        const status = await fetch(`/api/v1/operations/${encodeURIComponent(id)}`, {
          credentials: 'same-origin',
        }).then((r) => r.json())
        if (status.state === 'rejected') operations.delete(path)
      } catch {
        /* never assume a failed query proves non-delivery */
      }
    }
    throw new ApiError(typeof result.detail === 'string' ? result.detail : '请求失败', response.status, id)
  }
  if (id) operations.delete(path)
  return result as T
}
