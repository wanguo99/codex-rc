import { createReadingSync, type Bookmark } from '../application/queries/readingSync'
import {
  clearRetiredReading,
  retiredReadingKey,
  historyOwner,
  readingPositionsKey as positions,
  storeReadingPositions,
} from '../browserStorage'
export { clearReadingPositions } from '../browserStorage'
import type { IdentityContext, SessionRef } from '../domain/scope'
import type { ReadingPort } from '../ports/reading'
export type { ReadingMark } from '../ports/reading'

type ViewIdentity = Pick<IdentityContext, 'deviceId' | 'principalId' | 'workspaceId'>
// Only the two random formats produced by opaqueId may survive a reload.
// Legacy or malformed rows use a document-local key and never leave memory.
function randomChange(value: unknown): value is string {
  return (
    typeof value === 'string' &&
    /^(?:[a-f0-9]{32}|[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12})$/.test(value)
  )
}
let retired = new Set<string>()
try {
  const saved = JSON.parse(sessionStorage.getItem(retiredReadingKey) ?? '[]')
  if (Array.isArray(saved)) retired = new Set(saved.slice(0, 32).filter(randomChange))
} catch {
  // In-memory protection remains available when session storage is blocked.
}
function remember(next: Set<string>) {
  if (!retired.size && !next.size) return
  retired = next
  const ids = [...next].filter(randomChange)
  if (!ids.length) return clearRetiredReading()
  try {
    sessionStorage.setItem(retiredReadingKey, JSON.stringify(ids))
  } catch {
    // The next retry in this document still observes the retirement.
  }
}
// Batch only the current 32 history slots into one replacement.
function reconcile(revoke?: (entry: Bookmark) => boolean): Bookmark[] {
  const list = history.state?.[positions]
  const rows: Bookmark[] = Array.isArray(list)
    ? list.slice(0, 32).filter((entry) => entry && typeof entry.id === 'string')
    : []
  if (!retired.size && !revoke) return rows
  const deferred = new Set<string>()
  for (const [i, row] of rows.entries()) {
    if (!row.pending) continue
    const token = randomChange(row.change)
      ? row.change
      : JSON.stringify([row.id, typeof row.change === 'string' ? row.change : null])
    if (!retired.has(token) && !revoke?.(row)) continue
    rows[i] = { ...row, pending: false, version: null }
    deferred.add(token)
  }
  if (deferred.size && storeReadingPositions(rows)) deferred.clear()
  remember(deferred)
  return rows
}
function save(entry: Bookmark) {
  const list = reconcile().filter((b) => b.id !== entry.id)
  // A cleared position still needs its revision for the next scroll.
  if (entry.mark || entry.pending || entry.version === null || entry.version) list.unshift(entry)
  const saved = storeReadingPositions(list)
  if (saved && retired.size) remember(new Set())
  return saved
}

export function readingPositions(
  port: ReadingPort,
  identity: ViewIdentity,
  account: (scope: SessionRef) => string | null,
  revision: (scope: SessionRef) => number | undefined,
  readingRevision: () => number | undefined,
  ready: (scope: SessionRef) => boolean,
  settingsError = () => false,
) {
  const owner = historyOwner(identity)
  return createReadingSync(
    port,
    {
      key: (s, a) => JSON.stringify([owner, s.target, s.threadId, a]),
      entries: reconcile,
      retire: reconcile,
      save,
      restore(entry) {
        try {
          const [who, target, threadId, a] = JSON.parse(entry.id)
          if (who === owner) return [{ target, threadId, epoch: entry.epoch }, a]
        } catch {
          // Corrupt or old bookmarks are ignored.
        }
      },
    },
    account,
    revision,
    readingRevision,
    ready,
    settingsError,
  )
}
