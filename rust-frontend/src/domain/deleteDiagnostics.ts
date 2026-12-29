import type { DeleteDiagnostics } from './lifecycle'

// null blocks confirmation, [] permits just the selected thread. The Python
// service returns a nonempty set only for a blocker or an explicit side-chat
// dependency. A contradictory zero count is insufficient to authorize a write.
export function deleteRange(data: DeleteDiagnostics | undefined, threadId: string): string[] | null {
  if (!data || data.activeReferenceCount !== 0 || data.truncated !== false) return null
  const { items, reason } = data
  if (reason === null && !items.length) return []
  if (reason !== 'attached_dependency' || !items.length || items.length > 20) return null
  const ids = new Set<string>()
  for (const item of items) {
    const id = item.threadId
    if (
      item.relation !== 'attached' ||
      item.status !== 'notLoaded' ||
      item.persistent !== true ||
      item.canInclude !== true ||
      typeof id !== 'string' ||
      !id.trim() ||
      Array.from(id).length > 128 ||
      id === threadId ||
      ids.has(id)
    )
      return null
    ids.add(id)
  }
  return [...ids]
}
