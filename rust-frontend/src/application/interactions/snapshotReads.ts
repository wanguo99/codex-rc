import { sessionRefKey, type EnvironmentScope, type SessionRef } from '../../domain/scope'
import type { RequestWindowSnapshot } from '../../domain/interactionWindows'

export const staleInteraction = () => new Error('待处理请求已变化，请重新核对。')

type ReadSnapshot<S, T> = (scope: S, signal: AbortSignal, current: () => boolean) => Promise<T>
type SharedRead<S, T> = {
  scope: S
  version: string
  controller: AbortController
  consumers: number
  result: Promise<T>
}

export function createInteractionSnapshotReads(
  versionFor: (scope: SessionRef) => string | null,
  load: ReadSnapshot<SessionRef, RequestWindowSnapshot>,
) {
  return createSharedSnapshotReads(sessionRefKey, versionFor, load, 15000)
}

// Each caller owns its wait. The shared GET is abandoned only when the last
// caller leaves, the verified scope is invalidated, or its deadline expires.
export function createSharedSnapshotReads<S extends EnvironmentScope, T>(
  keyFor: (scope: S) => string,
  versionFor: (scope: S) => string | null,
  load: ReadSnapshot<S, T>,
  timeoutMs: number,
) {
  const reads = new Map<string, SharedRead<S, T>>()

  function invalidate(target?: string) {
    for (const [key, read] of reads) {
      if (target !== undefined && read.scope.target !== target) continue
      reads.delete(key)
      read.controller.abort()
    }
  }

  async function read(scope: S, signal: AbortSignal, current: () => boolean) {
    signal.throwIfAborted()
    const version = versionFor(scope)
    if (version === null || !current()) throw staleInteraction()
    const key = keyFor(scope)
    let shared = reads.get(key)
    if (!shared || shared.version !== version) {
      shared?.controller.abort()
      const controller = new AbortController()
      const sharedSignal = AbortSignal.any([controller.signal, AbortSignal.timeout(timeoutMs)])
      const verified = () => !sharedSignal.aborted && versionFor(scope) === version
      const next: SharedRead<S, T> = {
        scope,
        version,
        controller,
        consumers: 0,
        result: load(scope, sharedSignal, verified).finally(() => {
          if (reads.get(key) === next) reads.delete(key)
        }),
      }
      reads.set(key, next)
      shared = next
    }
    const entry = shared
    entry.consumers++
    // The transport may finish long after invalidation. Release each waiter
    // immediately so that it cannot block the replacement scope.
    const stop = AbortSignal.any([signal, entry.controller.signal])
    let cancel: () => void = () => {}
    const cancelled = new Promise<never>((_, reject) => {
      cancel = () => reject(stop.reason)
      if (stop.aborted) cancel()
      else stop.addEventListener('abort', cancel, { once: true })
    })
    try {
      const snapshot = await Promise.race([entry.result, cancelled])
      signal.throwIfAborted()
      if (entry.controller.signal.aborted || versionFor(scope) !== version || !current())
        throw staleInteraction()
      return snapshot
    } catch (error) {
      signal.throwIfAborted()
      if (entry.controller.signal.aborted || versionFor(scope) !== version || !current())
        throw staleInteraction()
      throw error
    } finally {
      stop.removeEventListener('abort', cancel)
      if (--entry.consumers === 0 && reads.get(key) === entry) {
        reads.delete(key)
        entry.controller.abort()
      }
    }
  }

  return { read, invalidate }
}
