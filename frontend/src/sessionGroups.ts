import { UNGROUPED, type Group } from './preferences'
import type { ThreadSummary } from './types'

export interface GroupEntry extends Group {
  count: number
  hiddenCount: number
  pendingCount: number
}
export interface SessionSection {
  id: string
  label: string
  kind: 'folder' | 'flat'
  threads: ThreadSummary[]
}

// Group identity and display order are independent of title text and activity.
export function sessionGroupOf(id: string, groups: Group[], assignments: Record<string, string>) {
  const groupId = assignments[id]
  return groupId && groups.some((group) => group.id === groupId) ? groupId : UNGROUPED
}

export function groupDirectory(
  groups: Group[],
  assignments: Record<string, string>,
  threads: ThreadSummary[],
  hidden: string[],
): GroupEntry[] {
  const entries = [...groups, { id: UNGROUPED, label: '未分组' }].map((group) => ({
    ...group,
    count: 0,
    hiddenCount: 0,
    pendingCount: 0,
  }))
  const byId = new Map(entries.map((entry) => [entry.id, entry]))
  const hiddenIds = new Set(hidden)
  for (const thread of threads) {
    const entry = byId.get(assignments[thread.id]) ?? byId.get(UNGROUPED)!
    entry.count++
    if (hiddenIds.has(thread.id)) entry.hiddenCount++
    if (thread.needsAttention) entry.pendingCount++
  }
  return entries
}

// Every visible thread occurs exactly once. Empty folders belong in the directory,
// not in the everyday list, and non-group views do not repeat folder headings.
export function buildSessionSections(
  threads: ThreadSummary[],
  groups: Group[],
  assignments: Record<string, string>,
  grouped: boolean,
): SessionSection[] {
  if (!threads.length) return []
  if (!grouped) return [{ id: 'view', label: '', kind: 'flat', threads }]
  const folders = [...groups, { id: UNGROUPED, label: '未分组' }].map((group): SessionSection => ({
    ...group,
    kind: 'folder',
    threads: [],
  }))
  const byId = new Map(folders.map((folder) => [folder.id, folder]))
  for (const thread of threads)
    (byId.get(assignments[thread.id]) ?? byId.get(UNGROUPED)!).threads.push(thread)
  return folders.filter((folder) => folder.threads.length)
}
