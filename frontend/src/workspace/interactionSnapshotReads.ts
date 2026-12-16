import { sessionKey, type EnvironmentScope, type SessionRef } from '../domain/scope'
import type { RequestWindowSnapshot } from '../interactionWindows'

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
  return createSharedSnapshotReads(
    (scope) => sessionKey(scope.target, scope.epoch, scope.threadId),
    versionFor,
    load,
    15000,
  )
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
    if (version === null || !current()) throw new Error('待处理请求已变化，请重新核对。')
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
    let cancel: () => void = () => {}
    const cancelled = new Promise<never>((_, reject) => {
      cancel = () => reject(signal.reason)
      signal.addEventListener('abort', cancel, { once: true })
    })
    try {
      const snapshot = await Promise.race([entry.result, cancelled])
      signal.throwIfAborted()
      if (entry.controller.signal.aborted || versionFor(scope) !== version || !current())
        throw new Error('待处理请求已变化，请重新核对。')
      return snapshot
    } catch (error) {
      signal.throwIfAborted()
      if (entry.controller.signal.aborted || versionFor(scope) !== version || !current())
        throw new Error('待处理请求已变化，请重新核对。')
      throw error
    } finally {
      signal.removeEventListener('abort', cancel)
      if (--entry.consumers === 0 && reads.get(key) === entry) {
        reads.delete(key)
        entry.controller.abort()
      }
    }
  }

  return { read, invalidate }
}
