import { shallowReactive, watchEffect } from 'vue'
import { request, ApiError, opaqueId, type ApiSchema } from '../api'
import { historyOwner as owner } from '../browserStorage'
import type { IdentityContext, SessionRef } from '../domain/scope'

type ViewIdentity = Pick<IdentityContext, 'deviceId' | 'principalId' | 'workspaceId'>
export type ReadingMark = ApiSchema<'ReadingMark'>
type Bookmark = {
  id: string
  epoch: string
  account: string | null
  revision?: number
  mark: ReadingMark | null
  // null requires a fresh revision before a new scroll can be sent.
  version?: number | null
  change?: string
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
    return true
  } catch {
    // A browser may temporarily rate-limit replaceState. Never loop over
    // a stale pending entry when the receipt cannot be recorded.
    return false
  }
}
export function clearReadingPositions() {
  if (history.state?.[positions]) store([])
}

export function readingPositions(
  identity: ViewIdentity,
  account: (scope: SessionRef) => string | null,
  revision: (scope: SessionRef) => number | undefined,
  readingRevision: () => number | undefined,
  ready: (scope: SessionRef) => boolean,
  settingsError = () => false,
) {
  // A reading request can only pause the settings revision under which it
  // started. It must never edit an appearance snapshot or a later PUT.
  let paused: number | undefined
  function enabled() {
    const current = readingRevision()
    return current !== undefined && current !== paused
  }
  const key = (s: SessionRef, a: boolean) => JSON.stringify([owner(identity), s.target, s.threadId, a])
  const url = (s: SessionRef, a: boolean, user: string) =>
    `/api/v2/targets/${encodeURIComponent(s.target)}/threads/${encodeURIComponent(s.threadId)}/reading?` +
    new URLSearchParams({ epoch: s.epoch, scope: user, archived: String(a) })
  // Only a scroll made under newer settings while this request was in flight
  // can survive a disabled response. Never replay the rejected position itself.
  const active = new Map<string, { settings: number | undefined; newerChange?: string }>()
  function resumeAfterRejection(error: unknown, path: string, latest: Bookmark | undefined) {
    const attempt = active.get(path)
    if (!attempt || !(error instanceof ApiError) || error.status !== 409) return false
    if (error.code === 'READING_SYNC_DISABLED') {
      if (readingRevision() === attempt.settings) paused = attempt.settings
      if (latest?.pending && latest.change && latest.change === attempt.newerChange && enabled()) return true
    }
    if (latest?.pending) save({ ...latest, pending: false })
    return false
  }
  // Only scrolls made by this mounted workspace may acquire an account when
  // preferences arrive. Never bind an old, anonymous History entry on reload.
  const waiting = shallowReactive(new Map<string, { s: SessionRef; a: boolean; change: string }>())
  watchEffect(() => {
    for (const [id, { s, a, change }] of waiting) {
      const entry = bookmarks().find((b) => b.id === id && b.change === change)
      if (entry && !ready(s)) continue
      waiting.delete(id)
      const user = account(s)
      if (!entry || !user || (entry.account && entry.account !== user)) continue
      if (save({ ...entry, account: user, revision: revision(s), pending: enabled() })) void sync(s, a)
    }
  })
  function cached(s: SessionRef, a: boolean, restore = false) {
    const e = bookmarks().find((b) => b.id === key(s, a))
    if (
      e &&
      e.account === account(s) &&
      (e.epoch === s.epoch ||
        (restore && e.account && e.revision !== undefined && e.revision === revision(s)))
    )
      return e
  }
  function save(e: Bookmark) {
    const list = bookmarks().filter((b) => b.id !== e.id)
    // A cleared position still needs its revision for the next scroll.
    if (e.mark || e.pending || e.version === null || e.version) list.unshift(e)
    return store(list)
  }
  const fetchPosition = (path: string, signal: AbortSignal) =>
    request<ApiSchema<'ReadingView'>>(path, undefined, 'GET', signal, false)
  async function sync(s: SessionRef, a: boolean) {
    const user = account(s)
    if (!user || !enabled()) return
    const path = url(s, a, user)
    if (active.has(path)) return
    let resume = false
    try {
      while (enabled() && account(s) === user) {
        const e = cached(s, a)
        if (!e?.pending) return
        active.set(path, { settings: readingRevision() })
        if (e.version === null) {
          // A failed refresh must leave the newer change waiting for a GET,
          // including when this tab is reloaded before the network returns.
          const data = await fetchPosition(path, AbortSignal.timeout(1800))
          const latest = cached(s, a)
          if (!latest?.pending || !enabled() || account(s) !== user) return
          if (!save({ ...latest, version: data.revision })) return
          continue
        }
        try {
          const result = await request<ApiSchema<'ReadingView'>>(
            path,
            { revision: e.version ?? 0, mark: e.mark },
            'PATCH',
          )
          if (account(s) !== user) return
          const latest = cached(s, a)
          if (!latest?.pending) return
          if (!save({ ...latest, pending: latest.change !== e.change, version: result.revision })) return
        } catch (error) {
          if (!(error instanceof ApiError) || error.code !== 'READING_POSITION_CHANGED') throw error
          const latest = cached(s, a)
          if (!latest?.pending || account(s) !== user) return
          // Only a genuinely newer scroll may be rebased on the other device.
          if (!save({ ...latest, pending: latest.change !== e.change, version: null })) return
        }
      }
    } catch (error) {
      if (account(s) === user) resume = resumeAfterRejection(error, path, cached(s, a))
    } finally {
      active.delete(path)
      if (resume) void sync(s, a)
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
    account,
    // A failed first settings read can still restore a tab-local bookmark.
    // Otherwise wait for a confirmed preference before consuming the opening.
    ready: (s: SessionRef, a: boolean) => ready(s) && (!settingsError() || !!cached(s, a, true)?.mark),
    async read(s: SessionRef, a: boolean, signal: AbortSignal) {
      const deadline = AbortSignal.any([signal, AbortSignal.timeout(1800)])
      const local = cached(s, a, true)
      const user = account(s)
      if (deadline.aborted || !ready(s) || !enabled() || !user) return local?.mark
      const path = url(s, a, user)
      if (active.has(path)) return local?.mark
      active.set(path, { settings: readingRevision() })
      let resume = false
      try {
        const data = await fetchPosition(path, deadline)
        if (signal.aborted || account(s) !== user || !enabled()) return local?.mark
        const latest = cached(s, a, true)
        // A new scroll may have arrived during the GET. Only an opening read
        // may carry pending work into a reverified connection generation.
        if (latest?.pending && (latest.version === null || data.revision === (latest.version ?? 0))) {
          resume = save({ ...latest, epoch: s.epoch, version: data.revision })
          return latest.mark
        }
        if (latest?.change !== local?.change) return latest?.mark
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
      } catch (error) {
        const latest = cached(s, a, true)
        if (signal.aborted) resume = !!latest?.pending && latest.change !== local?.change
        else if (account(s) === user) resume = resumeAfterRejection(error, path, cached(s, a))
        return latest?.mark
      } finally {
        active.delete(path)
        if (resume && account(s) === user) void sync(s, a)
      }
    },
    write(s: SessionRef, a: boolean, mark: ReadingMark | null) {
      const user = account(s)
      const delayed = !ready(s)
      const id = key(s, a)
      const change = opaqueId()
      // When a previous PATCH is in flight, it may commit even if its response
      // never arrives. Only a receipt or a fresh GET can settle that revision.
      const current = cached(s, a)
      const attempt = user ? active.get(url(s, a, user)) : undefined
      const version = delayed || current?.pending || attempt ? null : current?.version
      const pending = !delayed && !!user && enabled()
      const saved = save({
        id,
        epoch: s.epoch,
        account: user,
        revision: revision(s),
        change,
        mark,
        pending,
        version,
      })
      if (!saved) return
      if (pending && attempt && readingRevision() !== attempt.settings) attempt.newerChange = change
      if (delayed) waiting.set(id, { s, a, change })
      else void sync(s, a)
    },
  }
}
