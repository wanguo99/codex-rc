import type { CatalogQuery } from '../../domain/environment'
import type { SessionLink, SessionRef } from '../../domain/scope'

type Navigation = {
  selected(): SessionRef | null
  archived(): boolean
  current(row: SessionRef): boolean
  reveal(row: SessionRef): void
  refreshDevices(): void
  filter(target: string): void
  open(row: SessionRef): void
}

type Candidate = SessionRef & { loaded: boolean | null }

// A notice is a location hint, never authority to read or resume a thread.
// Only the current workspace's unfiltered, authorized catalog can consume it.
export function useWorkspaceNotifications(nav: Navigation) {
  let pending: SessionLink | null = null

  function openNotification(link: SessionLink) {
    const row = nav.selected()
    if (
      row &&
      row.target === link.target &&
      row.threadId === link.threadId &&
      nav.current(row) &&
      !nav.archived()
    ) {
      pending = null
      nav.reveal(row)
      return
    }
    pending = link
    nav.refreshDevices()
  }

  function consume(target: string, query: CatalogQuery, rows: readonly Candidate[]) {
    if (pending?.target !== target || query.archived || query.search) return false
    const { threadId } = pending
    pending = null
    nav.filter(target)
    const row = rows.find(
      (entry) => entry.target === target && entry.threadId === threadId && entry.loaded === true,
    )
    if (!row || !nav.current(row)) return false
    nav.open(row)
    return true
  }

  return {
    openNotification,
    consume,
    prune(manageable: ReadonlySet<string>) {
      if (pending && !manageable.has(pending.target)) pending = null
    },
    get target() {
      return pending?.target
    },
  }
}
