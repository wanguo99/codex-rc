import { request, ApiError, type ApiSchema } from '../api'
import type { DeploymentMode, SessionRef } from '../domain/scope'

type ViewIdentity = {
  mode: DeploymentMode
  deviceId: string
  principalId?: string | null
  workspaceId?: string | null
}
type Layout = { account: string | null; revision?: number; fullscreen: boolean }
type OpenSession = SessionRef & Layout & { archived: boolean }

const key = 'codexRcOpenSession'
const owner = (identity: ViewIdentity) =>
  JSON.stringify([identity.mode, identity.deviceId, identity.principalId, identity.workspaceId])

export function readOpenSession(identity: ViewIdentity): OpenSession | null {
  const saved = history.state?.[key]
  if (!saved) return null
  if (
    saved?.owner !== owner(identity) ||
    typeof saved.target !== 'string' ||
    !saved.target ||
    saved.target.length > 128 ||
    typeof saved.epoch !== 'string' ||
    !saved.epoch ||
    saved.epoch.length > 128 ||
    typeof saved.threadId !== 'string' ||
    !saved.threadId ||
    saved.threadId.length > 128 ||
    typeof saved.archived !== 'boolean'
  ) {
    clearOpenSession()
    return null
  }
  return {
    target: saved.target,
    epoch: saved.epoch,
    threadId: saved.threadId,
    archived: saved.archived,
    account: typeof saved.account === 'string' ? saved.account : null,
    revision: saved.revision,
    fullscreen: saved.fullscreen === true,
  }
}

export function saveOpenSession(
  identity: ViewIdentity,
  scope: SessionRef,
  archived: boolean,
  layout: Layout,
) {
  replace({
    ...layout,
    owner: owner(identity),
    target: scope.target,
    epoch: scope.epoch,
    threadId: scope.threadId,
    archived,
  })
}

export function clearOpenSession() {
  if (history.state?.[key]) replace(null)
}

function replace(value: (OpenSession & { owner: string }) | null) {
  try {
    history.replaceState({ ...history.state, [key]: value }, '')
  } catch {
    // Opening a chat still works when the browser restricts history updates.
  }
}

export type ReadingMark = ApiSchema<'ReadingMark'>
type Bookmark = {
  id: string
  epoch: string
  account: string | null
  revision?: number
  mark: ReadingMark | null
  version?: number
  pending: boolean
}
const positions = 'codexRcReadingPositions'
function bookmarks(): Bookmark[] {
  const list = history.state?.[positions]
  return Array.isArray(list) ? list.slice(0, 32).filter((entry) => entry && typeof entry.id === 'string') : []
}
function store(list: Bookmark[]) {
  try {
    history.replaceState({ ...history.state, [positions]: list.slice(0, 32) }, '')
  } catch {
    /* Browser storage is optional. */
  }
}
export function clearReadingPositions() {
  if (history.state?.[positions]) store([])
}

export function readingPositions(
  identity: ViewIdentity,
  account: (scope: SessionRef) => string | null,
  revision: (scope: SessionRef) => number | undefined,
  enabled: () => boolean,
) {
  const key = (s: SessionRef, a: boolean) => JSON.stringify([owner(identity), s.target, s.threadId, a])
  const url = (s: SessionRef, a: boolean, user: string) =>
    `/api/v2/targets/${encodeURIComponent(s.target)}/threads/${encodeURIComponent(s.threadId)}/reading?` +
    new URLSearchParams({ epoch: s.epoch, scope: user, archived: String(a) })
  const versions = new Map<string, number>()
  const active = new Set<string>()
  function cached(s: SessionRef, a: boolean) {
    const e = bookmarks().find((b) => b.id === key(s, a))
    if (
      e &&
      e.account === account(s) &&
      (e.epoch === s.epoch || (e.account && e.revision !== undefined && e.revision === revision(s)))
    )
      return e
  }
  function save(e: Bookmark) {
    const list = bookmarks().filter((b) => b.id !== e.id)
    if (e.mark || e.pending) list.unshift(e)
    store(list)
  }
  async function sync(s: SessionRef, a: boolean) {
    const id = key(s, a)
    if (active.has(id)) return
    active.add(id)
    try {
      while (enabled()) {
        const e = cached(s, a)
        if (!e?.pending || !e.account) return
        const path = url(s, a, e.account)
        const version = versions.get(path) ?? e.version ?? 0
        const result = await request<ApiSchema<'ReadingView'>>(
          path,
          { revision: version, mark: e.mark },
          'PATCH',
        )
        versions.set(path, result.revision)
        const latest = cached(s, a)
        if (!latest?.pending) return
        if (JSON.stringify(latest.mark) === JSON.stringify(e.mark)) {
          save({ ...latest, pending: false, version: result.revision })
          return
        }
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        const e = cached(s, a)
        if (e?.pending && e.account) {
          const path = url(s, a, e.account)
          save({ ...e, pending: false })
          versions.delete(path)
          try {
            const current = await request<ApiSchema<'ReadingView'>>(path)
            versions.set(path, current.revision)
          } catch {
            /* Reconcile on next open. */
          }
        }
      }
    } finally {
      active.delete(id)
    }
  }
  function retry() {
    for (const e of bookmarks()) {
      if (!e.pending) continue
      try {
        const [who, target, threadId, a] = JSON.parse(e.id)
        if (who === owner(identity)) void sync({ target, threadId, epoch: e.epoch }, a)
      } catch {
        continue
      }
    }
  }
  return {
    retry,
    async read(s: SessionRef, a: boolean, signal: AbortSignal) {
      const local = cached(s, a)
      const user = account(s)
      if (!enabled() || !user) return local?.mark
      if (local?.pending && active.has(local.id)) return local.mark
      const path = url(s, a, user)
      try {
        const data = await request<ApiSchema<'ReadingView'>>(
          path,
          undefined,
          'GET',
          AbortSignal.any([signal, AbortSignal.timeout(1800)]),
          false,
        )
        if (signal.aborted || account(s) !== user || !enabled()) return local?.mark
        versions.set(path, data.revision)
        // A keepalive write may have committed while the page was unloading.
        if (local?.pending && data.revision === (local.version ?? 0)) {
          void sync(s, a)
          return local.mark
        }
        save({
          id: key(s, a),
          mark: data.mark,
          version: data.revision,
          account: user,
          epoch: s.epoch,
          revision: revision(s),
          pending: false,
        })
        return data.mark
      } catch {
        return local?.mark
      }
    },
    write(s: SessionRef, a: boolean, mark: ReadingMark | null) {
      const user = account(s)
      const version = user ? (versions.get(url(s, a, user)) ?? cached(s, a)?.version) : undefined
      save({
        id: key(s, a),
        epoch: s.epoch,
        account: user,
        revision: revision(s),
        mark,
        pending: !!user && enabled(),
        version,
      })
      void sync(s, a)
    },
  }
}
