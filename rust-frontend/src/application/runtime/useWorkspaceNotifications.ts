import type { CatalogQuery } from '../../domain/environment'
import type { SessionRef } from '../../domain/scope'
import type { NoticeLink } from './useNoticeNavigation'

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
  let pending: NoticeLink | null = null
  // Manual navigation cancels explicitly. Automatic restoration can replace
  // the selected row without superseding a valid notice.
  const queued = () => (pending?.signal?.aborted ? null : pending)

  function openNotification(link: NoticeLink) {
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
    const link = queued()
    if (link?.target !== target || query.archived || query.search) return false
    const { threadId } = link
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
    cancel() {
      pending = null
    },
    prune(manageable: ReadonlySet<string>) {
      if (pending && (!queued() || !manageable.has(pending.target))) pending = null
    },
    get target() {
      return queued()?.target
    },
  }
}
