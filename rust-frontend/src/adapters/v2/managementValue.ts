// Shared by the lazily loaded management adapters.
export function check(value: unknown): asserts value {
  if (!value) throw new Error('响应无效，请刷新核对。')
}

export const text = (value: unknown): value is string => typeof value === 'string' && !!value.trim()
