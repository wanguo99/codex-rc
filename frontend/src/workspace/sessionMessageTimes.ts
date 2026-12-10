import type { SessionRef } from '../domain/scope'
import type { ThreadSummary } from '../domain/session'

type ClockRow = SessionRef & { thread: ThreadSummary }
type Request = {
  row: ClockRow
  archived: boolean
  key: string
  owner: string
  signal: AbortSignal
  resolve: (time: number | null) => void
  reject: (error: unknown) => void
}

/** A bounded, identity-scoped visible-row lookup. Never send a history-body request. */
export function createSessionMessageTimes(
  read: (ref: SessionRef, archived: boolean, signal: AbortSignal) => Promise<number | null>,
  current: (row: ClockRow, archived: boolean, signal: AbortSignal) => boolean,
  // Pure in-memory identity key from the already verified workspace; never an auth API.
  currentIdentityKey: () => string,
) {
  const cache = new Map<string, number | null>()
  const pending: Request[] = []
  const targets = new Set<string>()
  const valid = (r: Request) =>
    !r.signal.aborted && r.owner === currentIdentityKey() && current(r.row, r.archived, r.signal)
  const finish = (r: Request) => r.signal.removeEventListener('abort', pump)
  function pump() {
    for (let i = pending.length - 1; i >= 0; i--) {
      const r = pending[i]
      if (valid(r)) continue
      pending.splice(i, 1)
      finish(r)
      r.resolve(null)
    }
    while (targets.size < 2) {
      const index = pending.findIndex((r) => !targets.has(r.row.target))
      if (index < 0) break
      const [r] = pending.splice(index, 1)
      if (cache.has(r.key)) {
        finish(r)
        r.resolve(cache.get(r.key) ?? null)
        continue
      }
      targets.add(r.row.target)
      // At most one extra read for a target, leaving the regular catalog,
      // pending index and conversation channels their existing read budget.
      void Promise.resolve()
        .then(async () => {
          if (!valid(r)) return r.resolve(null)
          const time = await read(r.row, r.archived, AbortSignal.any([r.signal, AbortSignal.timeout(15000)]))
          if (!valid(r)) return r.resolve(null)
          const value = typeof time === 'number' && Number.isFinite(time) && time >= 0 ? time : null
          cache.set(r.key, value)
          if (cache.size > 500) cache.delete(cache.keys().next().value!)
          r.resolve(value)
        })
        .catch((error) => (valid(r) ? r.reject(error) : r.resolve(null)))
        .finally(() => {
          finish(r)
          targets.delete(r.row.target)
          pump()
        })
    }
  }
  return (row: ClockRow, archived: boolean, signal: AbortSignal): Promise<number | null> => {
    if (signal.aborted || !current(row, archived, signal)) return Promise.resolve(null)
    const owner = currentIdentityKey()
    const key = JSON.stringify([
      owner,
      row.target,
      row.epoch,
      row.threadId,
      archived,
      row.thread.updatedAt,
      row.thread.recencyAt,
      row.thread.status,
    ])
    if (cache.has(key)) return Promise.resolve(cache.get(key) ?? null)
    return new Promise((resolve, reject) => {
      pending.push({ row, archived, signal, key, owner, resolve, reject })
      signal.addEventListener('abort', pump, { once: true })
      pump()
    })
  }
}
