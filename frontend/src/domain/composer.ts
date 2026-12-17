import type { components } from '../generated-central-api'

export const limits: components['schemas']['MessageLimits'] = {
  messageChars: 64000,
  imageCount: 10,
  imageSourceBytes: 20_000_000,
  fileCount: 10,
  textFileBytes: 1024 ** 2,
  projectFileBytes: 1024 ** 3,
}
export function configureLimits(value: unknown) {
  if (!value || typeof value !== 'object') return
  for (const key of Object.keys(limits) as (keyof typeof limits)[]) {
    const n = (value as Record<string, unknown>)[key]
    if (typeof n === 'number' && Number.isInteger(n) && n > 0 && n <= limits[key]) limits[key] = n
  }
}
export const PROMPT_LIMIT = 2000

// Pydantic's message validator strips Unicode White_Space. Python str.strip()
// also strips four ASCII separators in prompt templates. Neither strips a BOM.
export function composerText(value: string, kind: 'message' | 'prompt' | 'image' = 'message') {
  const space = kind !== 'prompt' ? /\p{White_Space}/u : /[\p{White_Space}\u001c-\u001f]/u
  const limit = kind === 'prompt' ? PROMPT_LIMIT : limits.messageChars
  let start = 0,
    end = value.length
  while (start < end && space.test(value[start])) start++
  while (end > start && space.test(value[end - 1])) end--
  const text = value.slice(start, end)
  let length = 0
  for (const _point of text) length++
  const excess = Math.max(0, length - limit)
  const error = excess
    ? '上限 ' + limit + ' 字，已超出 ' + excess + ' 字。'
    : !length && kind !== 'image'
      ? '请输入非空内容。'
      : ''
  return { text, length, limit, excess, error, valid: !error }
}
