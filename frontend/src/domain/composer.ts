import type { components } from '../generated-api-v2'
import type { ThreadSummary } from './session'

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
export const GOAL_LIMIT = 4000
export const GOAL_ATTACHMENT_LIMIT = 30000

// The editor and its final control read must agree before starting a turn.
export function goalLaunchBlock(t: ThreadSummary) {
  if (t.needsAttention || t.pendingCount || t.flags.length) return '请先处理待交互请求。'
  if (t.status !== 'idle' || t.activeTurnId) return '请等会话空闲后再开始。'
  if (!t.modeRevision) return '会话模式待核对，暂时只能创建暂停目标。'
  return ''
}

export function goalThreadIdle(thread: ThreadSummary) {
  return (
    thread.attached &&
    thread.canSend &&
    thread.status === 'idle' &&
    !thread.activeTurnId &&
    !thread.needsAttention &&
    !thread.pendingCount &&
    !thread.pendingUncertain &&
    !thread.flags.length &&
    thread.collaborationMode !== 'plan'
  )
}

// Pydantic's message validator strips Unicode White_Space. Python str.strip()
// also strips four ASCII separators in prompt templates. Neither strips a BOM.
export function composerText(value: string, kind: 'message' | 'prompt' | 'image' | 'goal' = 'message') {
  const space = kind !== 'prompt' ? /\p{White_Space}/u : /[\p{White_Space}\u001c-\u001f]/u
  const limit = kind === 'prompt' ? PROMPT_LIMIT : kind === 'goal' ? GOAL_LIMIT : limits.messageChars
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

export function goalContent(value: string, attachmentSupported = false) {
  const direct = composerText(value, 'goal')
  if (!direct.excess) return { ...direct, useAttachment: false }
  const limit = attachmentSupported === true ? GOAL_ATTACHMENT_LIMIT : GOAL_LIMIT
  const excess = Math.max(0, direct.length - limit)
  const error =
    attachmentSupported !== true
      ? `当前连接不支持保存目标附件。请精简至 ${GOAL_LIMIT} 个字符以内。`
      : excess
        ? `目标附件上限为 ${limit} 个字符，请再精简 ${excess} 个字符。`
        : ''
  return { ...direct, limit, excess, error, valid: !error, useAttachment: !error }
}

// Recheck at confirmation, before a Plan switch or a goal write. A short
// objective must keep the existing wire format even on capable targets.
export function goalFields(value: string, attachmentSupported = false) {
  const { text, error, useAttachment } = goalContent(value, attachmentSupported)
  if (error) throw new Error(error)
  return useAttachment ? { objective: text, useAttachment: true as const } : { objective: text }
}
