import type { ApiSchema } from './api'
import { opaqueId } from './api'

export type SessionTag = Required<ApiSchema<'SessionTag'>>
export type TagColor = SessionTag['color']
export interface TagData {
  tags: SessionTag[]
  tagAssignments: Record<string, string[]>
}
export const TAG_COLORS: { id: TagColor; label: string; value: string }[] = [
  { id: 'gray', label: '灰色', value: '#89949f' },
  { id: 'red', label: '红色', value: '#d85862' },
  { id: 'orange', label: '橙色', value: '#d28143' },
  { id: 'yellow', label: '黄色', value: '#b69a32' },
  { id: 'green', label: '绿色', value: '#4a9a6e' },
  { id: 'blue', label: '蓝色', value: '#527fc2' },
  { id: 'purple', label: '紫色', value: '#9374c7' },
  { id: 'pink', label: '粉色', value: '#c66e9d' },
]
const LEGACY_TAG = 'legacy-hidden'
// Built-in organization markers share the already scoped, revisioned label
// storage. They are not custom labels, nor Codex request/approval state.
const MARK_TAGS = {
  todo: { id: 'rc-system-todo-v1', label: '待办', color: 'orange', symbol: '' },
  hidden: { id: 'rc-system-hidden-v1', label: '已隐藏', color: 'gray', symbol: '' },
} as const satisfies Record<string, SessionTag>
export type SessionMark = keyof typeof MARK_TAGS
export type SessionQuickAction = SessionMark | 'pin'
export const isSystemMarkId = (id: string) => Object.values(MARK_TAGS).some((tag) => tag.id === id)
export const customTags = (data: TagData) => data.tags.filter((tag) => !isSystemMarkId(tag.id))
export function hasSessionMark(
  data: { tagAssignments?: Record<string, string[]> },
  id: string,
  mark: SessionMark,
) {
  return data.tagAssignments?.[id]?.includes(MARK_TAGS[mark].id) ?? false
}
export function toggleSessionMark(data: TagData, id: string, mark: SessionMark): TagData {
  const definition = MARK_TAGS[mark]
  const removing = hasSessionMark(data, id, mark)
  const tags = data.tags.some((tag) => tag.id === definition.id)
    ? data.tags
    : [...data.tags, { ...definition }]
  const next = batchTags({ tags, tagAssignments: data.tagAssignments }, [id], definition.id, !removing)
  if (removing && !Object.values(next.tagAssignments).some((ids) => ids.includes(definition.id)))
    next.tags = next.tags.filter((tag) => tag.id !== definition.id)
  return next
}

const validId = (id: unknown): id is string => typeof id === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(id)
const validThread = (id: unknown): id is string => typeof id === 'string' && !!id && id.length <= 128
const safeText = (value: unknown, limit: number) =>
  typeof value === 'string' && !/[\u0000-\u001f\u007f-\u009f]/u.test(value)
    ? Array.from(value.trim()).slice(0, limit).join('')
    : ''
export function tagColor(id: TagColor) {
  return TAG_COLORS.find((color) => color.id === id)?.value ?? TAG_COLORS[0].value
}
export function makeTag(label: string, color: TagColor, symbol: string, id = opaqueId()): SessionTag {
  const clean = safeText(label, 32)
  if (!clean) throw new Error('请输入有效的标签名称。')
  return { id, label: clean, color, symbol: safeText(symbol, 8) }
}
// Older clients wrote hidden IDs without labels. Project them into a normal,
// visible tag; the next preference write persists the conversion atomically.
export function normalizeTags(data: { tags?: unknown; tagAssignments?: unknown; hidden?: unknown }): TagData {
  const tags: SessionTag[] = []
  const ids = new Set<string>()
  if (Array.isArray(data.tags))
    for (const item of data.tags.slice(0, 64)) {
      if (!item || !validId(item.id) || ids.has(item.id) || !safeText(item.label, 32)) continue
      const color = TAG_COLORS.find((c) => c.id === item.color)?.id ?? 'gray'
      const marker = Object.values(MARK_TAGS).find((tag) => tag.id === item.id)
      tags.push(
        marker
          ? { ...marker }
          : { id: item.id, label: safeText(item.label, 32), color, symbol: safeText(item.symbol, 8) },
      )
      ids.add(item.id)
    }
  const tagAssignments: Record<string, string[]> = Object.create(null)
  if (data.tagAssignments && typeof data.tagAssignments === 'object')
    for (const [thread, value] of Object.entries(data.tagAssignments).slice(0, 2000)) {
      if (!validThread(thread) || !Array.isArray(value)) continue
      const selected = [...new Set(value.filter((id) => ids.has(id)))].slice(0, 16)
      if (selected.length) tagAssignments[thread] = selected
    }
  if (Array.isArray(data.hidden) && data.hidden.some(validThread)) {
    if (!ids.has(LEGACY_TAG) && tags.length < 64) {
      tags.push({ id: LEGACY_TAG, label: '原隐藏', color: 'gray', symbol: '' })
      ids.add(LEGACY_TAG)
    }
    if (ids.has(LEGACY_TAG))
      for (const thread of data.hidden.filter(validThread).slice(0, 1000)) {
        const prior = tagAssignments[thread] ?? []
        if (
          (prior.length || Object.keys(tagAssignments).length < 2000) &&
          !prior.includes(LEGACY_TAG) &&
          prior.length < 16
        )
          tagAssignments[thread] = [...prior, LEGACY_TAG]
      }
  }
  const used = new Set(Object.values(tagAssignments).flat())
  return { tags: tags.filter((tag) => !isSystemMarkId(tag.id) || used.has(tag.id)), tagAssignments }
}
export function normalizeTagPreferences(data: {
  tags?: unknown
  tagAssignments?: unknown
  hidden?: unknown
}) {
  const normalized = normalizeTags(data)
  const hidden = Array.isArray(data.hidden)
    ? [...new Set(data.hidden.filter(validThread))]
        .filter((id) => !normalized.tagAssignments[id]?.includes(LEGACY_TAG))
        .slice(0, 1000)
    : []
  return { ...normalized, hidden }
}
export function tagsFor(data: TagData, id: string) {
  const selected = new Set(data.tagAssignments[id] ?? [])
  return customTags(data).filter((tag) => selected.has(tag.id))
}
export function matchesTag(data: TagData, id: string, filter: string) {
  const assigned = (data.tagAssignments[id] ?? []).filter((id) => !isSystemMarkId(id))
  return (
    !filter ||
    (filter === 'untagged'
      ? !assigned.length
      : assigned.includes(filter.startsWith('tag:') ? filter.slice(4) : filter))
  )
}
export function tagFingerprint(data: TagData) {
  return JSON.stringify({ tags: data.tags, tagAssignments: data.tagAssignments })
}
export function editTags(
  data: TagData,
  tags: SessionTag[],
  thread?: string,
  selected: string[] = [],
): TagData {
  const ids = new Set(tags.map((t) => t.id))
  const tagAssignments: Record<string, string[]> = Object.create(null)
  for (const [id, list] of Object.entries(data.tagAssignments)) {
    const next = list.filter((tag) => ids.has(tag))
    if (next.length) tagAssignments[id] = next
  }
  if (thread) {
    const next = [...new Set(selected.filter((id) => ids.has(id)))]
    if (next.length > 16) throw new Error('每个会话最多 16 个标签。')
    if (next.length) tagAssignments[thread] = next
    else delete tagAssignments[thread]
  }
  if (tags.length > 64 || Object.keys(tagAssignments).length > 2000) throw new Error('标签偏好容量已满。')
  return { tags: tags.map((t) => ({ ...t })), tagAssignments }
}
export function batchTags(data: TagData, ids: string[], tagId: string, add: boolean): TagData {
  if (!data.tags.some((tag) => tag.id === tagId)) throw new Error('请选择有效标签。')
  const next = editTags(data, data.tags)
  for (const id of ids) {
    const prior = next.tagAssignments[id] ?? []
    const selected = add ? [...new Set([...prior, tagId])] : prior.filter((value) => value !== tagId)
    if (selected.length > 16) throw new Error('部分会话已达到 16 个标签上限。')
    if (selected.length) next.tagAssignments[id] = selected
    else delete next.tagAssignments[id]
  }
  if (Object.keys(next.tagAssignments).length > 2000) throw new Error('标签偏好容量已满。')
  return next
}
