export const MESSAGE_LIMIT = 16000
export const PROMPT_LIMIT = 2000

// Pydantic's message validator strips Unicode White_Space. Python str.strip()
// also strips four ASCII separators in prompt templates. Neither strips a BOM.
export function composerText(value: string, kind: 'message' | 'prompt' = 'message') {
  const space = kind === 'message' ? /\p{White_Space}/u : /[\p{White_Space}\u001c-\u001f]/u
  const limit = kind === 'message' ? MESSAGE_LIMIT : PROMPT_LIMIT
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
    : !length
      ? '请输入非空内容。'
      : ''
  return { text, length, limit, excess, error, valid: !error }
}
