import { shallowReactive, watchEffect } from 'vue'
import type { EnvironmentRef, SessionRef } from '../../domain/scope'
import type { ReadingMark, ReadingPort } from '../../ports/reading'

export type Bookmark = {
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
type Storage = {
  key(s: SessionRef, archived: boolean): string
  entries(): Bookmark[]
  retire(matches: (entry: Bookmark) => boolean): void
  save(entry: Bookmark): boolean
  restore(entry: Bookmark): [SessionRef, boolean] | undefined
}

export function createReadingSync(
  port: ReadingPort,
  storage: Storage,
  account: (scope: SessionRef) => string | null,
  revision: (scope: SessionRef) => number | undefined,
  readingRevision: () => number | undefined,
  ready: (scope: SessionRef) => boolean,
  settingsError = () => false,
) {
  const { key, entries, save } = storage
  const lifetime = port.deviceLifetime()
  type Attempt = {
    session: SessionRef
    settings: number | undefined
    newerChange?: string
    revoked?: boolean
  }
  const active = new Map<string, Attempt>()
  const requestKey = (s: SessionRef, a: boolean, user: string) =>
    JSON.stringify([s.target, s.threadId, s.epoch, a, user])
  function task(s: SessionRef, a: boolean, user: string) {
    const config = revision(s)
    const target = { session: s, archived: a, account: user }
    const attempt: Attempt = { session: s, settings: readingRevision() }
    const current = () =>
      !attempt.revoked && !lifetime.aborted && account(s) === user && revision(s) === config
    const path = requestKey(s, a, user)
    function finish(resume: boolean) {
      active.delete(path)
      if ((resume && current()) || (attempt.revoked && attempt.newerChange)) void sync(s, a)
    }
    return { target, current, attempt, path, finish }
  }
  // A rejected reading request can pause only its own settings revision.
  let paused: number | undefined
  function enabled() {
    const current = readingRevision()
    return !lifetime.aborted && current !== undefined && current !== paused
  }
  function rejected(error: unknown, path: string, latest: Bookmark | undefined) {
    const reason = port.failure(error)
    const attempt = active.get(path)
    if (attempt && reason === 'disabled') {
      if (readingRevision() === attempt.settings) paused = attempt.settings
      // Only a scroll made under newer settings can survive this rejection.
      if (latest?.pending && latest.change && latest.change === attempt.newerChange && enabled()) return true
    }
    if (latest?.pending && (reason === 'disabled' || reason === 'rejected'))
      storage.retire((entry) => entry.id === latest.id && entry.change === latest.change)
    return false
  }
  // Only scrolls made by this mounted workspace may acquire an account when
  // preferences arrive. Never bind an old, anonymous History entry on reload.
  const waiting = shallowReactive(new Map<string, { s: SessionRef; a: boolean; change: string }>())
  watchEffect(() => {
    if (lifetime.aborted) return
    for (const [id, { s, a, change }] of waiting) {
      const entry = entries().find((b) => b.id === id && b.change === change)
      if (entry && !ready(s)) continue
      waiting.delete(id)
      const user = account(s)
      if (!entry || !user || (entry.account && entry.account !== user)) continue
      if (save({ ...entry, account: user, revision: revision(s), pending: enabled() })) void sync(s, a)
    }
  })
  // An opening GET can adopt a pending position across a connection change.
  // A denial during that same handoff must retire it under the same binding.
  function transferable(e: Bookmark, s: SessionRef) {
    return !!e.account && e.account === account(s) && e.revision !== undefined && e.revision === revision(s)
  }
  // A denial can arrive while preferences, an opening GET, or a PATCH
  // receipt is pending. Retire that change without releasing the path's
  // serial lock until an already dispatched operation settles.
  function revoke(scope: SessionRef | EnvironmentRef) {
    const matches = (s: SessionRef, stored?: Bookmark) =>
      s.target === scope.target &&
      (!('threadId' in scope) ||
        (s.threadId === scope.threadId &&
          (s.epoch === scope.epoch || (!!stored && transferable(stored, scope)))))
    for (const [id, { s }] of waiting) if (matches(s)) waiting.delete(id)
    for (const attempt of active.values()) {
      if (!matches(attempt.session)) continue
      attempt.revoked = true
      attempt.newerChange = undefined
    }
    storage.retire((entry) => {
      const saved = storage.restore(entry)
      return !!saved && matches(saved[0], entry)
    })
  }
  function cached(s: SessionRef, a: boolean, restore = false) {
    const id = key(s, a)
    const e = entries().find((b) => b.id === id)
    if (e && (e.epoch === s.epoch ? e.account === account(s) : restore && transferable(e, s))) return e
  }
  async function sync(s: SessionRef, a: boolean) {
    const user = account(s)
    if (!user || !enabled()) return
    const { target, current, attempt, path, finish } = task(s, a, user)
    if (active.has(path)) return
    let resume = false
    try {
      while (enabled() && current()) {
        const e = cached(s, a)
        if (!e?.pending) return
        attempt.settings = readingRevision()
        attempt.newerChange = undefined
        active.set(path, attempt)
        if (e.version === null) {
          // A failed refresh leaves the newer change waiting for a GET, even on reload.
          const data = await port.read(target, AbortSignal.any([lifetime, AbortSignal.timeout(1800)]))
          const latest = cached(s, a)
          if (!latest?.pending || !enabled() || !current()) return
          if (!save({ ...latest, version: data.revision })) return
          continue
        }
        // Persist the dispatch boundary before PATCH. A lost receipt, a reload or
        // a throttled History API must not cause the same change to be sent again.
        if (!save({ ...e, pending: false, version: null })) return
        let version: number
        try {
          version = await port.save(target, { revision: e.version ?? 0, mark: e.mark })
        } catch (error) {
          if (!current()) return
          const reason = port.failure(error)
          const latest = cached(s, a)
          if (reason === 'undispatched' && latest?.change === e.change) save(e)
          if (reason === 'conflict') continue
          throw error
        }
        if (!current()) return
        const latest = cached(s, a)
        if (!latest || (!latest.pending && latest.change !== e.change)) return
        if (!save({ ...latest, version })) return
      }
    } catch (error) {
      if (current()) resume = rejected(error, path, cached(s, a))
    } finally {
      finish(resume)
    }
  }
  function retry() {
    if (lifetime.aborted) return
    for (const e of entries()) {
      if (!e.pending) continue
      const scope = storage.restore(e)
      if (scope) void sync(...scope)
    }
  }
  return {
    retry,
    revoke,
    account,
    ready: (s: SessionRef, a: boolean) =>
      !lifetime.aborted && ready(s) && (!settingsError() || !!cached(s, a, true)?.mark),
    async read(s: SessionRef, a: boolean, signal: AbortSignal) {
      if (lifetime.aborted) return
      const deadline = AbortSignal.any([lifetime, signal, AbortSignal.timeout(1800)])
      const local = cached(s, a, true)
      const user = account(s)
      if (deadline.aborted || !ready(s) || !enabled() || !user) return local?.mark
      const { target, current, attempt, path, finish } = task(s, a, user)
      if (active.has(path)) return local?.mark
      active.set(path, attempt)
      let resume = false
      try {
        const data = await port.read(target, deadline)
        if (!current()) return
        if (deadline.aborted || !enabled()) return local?.mark
        const latest = cached(s, a, true)
        // Only an opening read can carry pending work into a verified new epoch.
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
        if (!current()) return
        const latest = cached(s, a, true)
        if (signal.aborted) resume = !!latest?.pending && latest.change !== local?.change
        else resume = rejected(error, path, latest?.change === local?.change ? latest : cached(s, a))
        return latest?.mark
      } finally {
        finish(resume)
      }
    },
    write(s: SessionRef, a: boolean, mark: ReadingMark | null) {
      if (lifetime.aborted) return
      const user = account(s)
      const delayed = !ready(s)
      const id = key(s, a)
      const change = port.changeId()
      const current = cached(s, a)
      const attempt = user ? active.get(requestKey(s, a, user)) : undefined
      const version = delayed || current?.pending || attempt ? null : current?.version
      const pending = !delayed && !!user && enabled()
      if (!save({ id, epoch: s.epoch, account: user, revision: revision(s), change, mark, pending, version }))
        return
      if (pending && attempt && (attempt.revoked || readingRevision() !== attempt.settings))
        attempt.newerChange = change
      if (delayed) waiting.set(id, { s, a, change })
      else void sync(s, a)
    },
  }
}
