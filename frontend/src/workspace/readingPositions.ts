import { createReadingSync, type Bookmark } from '../application/queries/readingSync'
import { historyOwner } from '../browserStorage'
import type { IdentityContext, SessionRef } from '../domain/scope'
import type { ReadingPort } from '../ports/reading'
export type { ReadingMark } from '../ports/reading'

type ViewIdentity = Pick<IdentityContext, 'deviceId' | 'principalId' | 'workspaceId'>
const positions = 'codexRcReadingPositions'
function entries(): Bookmark[] {
  const list = history.state?.[positions]
  return Array.isArray(list) ? list.slice(0, 32).filter((entry) => entry && typeof entry.id === 'string') : []
}
function store(list: Bookmark[]) {
  try {
    history.replaceState({ ...history.state, [positions]: list.slice(0, 32) }, '')
    return true
  } catch {
    // A browser may temporarily rate-limit replaceState.
    return false
  }
}
export function clearReadingPositions() {
  if (history.state?.[positions]) store([])
}
function save(entry: Bookmark) {
  const list = entries().filter((b) => b.id !== entry.id)
  // A cleared position still needs its revision for the next scroll.
  if (entry.mark || entry.pending || entry.version === null || entry.version) list.unshift(entry)
  return store(list)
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
      entries,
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
