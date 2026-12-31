import { onBeforeUnmount } from 'vue'
import { ApiError } from '../api'
import { operationKey } from '../domain/operation'
import type { SessionLink } from '../domain/scope'

export const receiptKey = ({ target, threadId }: SessionLink, id: string) =>
  JSON.stringify([target, threadId, operationKey(id)])

const delays = [1000, 3000, 8000, 20000]

// This scheduler accepts only reads. Each original ID has one serial, bounded
// check sequence. An unavailable receipt is never evidence for another write.
export function useReceiptChecks() {
  const lifetime = new AbortController()
  const jobs = new Map<string, () => void>()
  function cancel(key: string) {
    jobs.get(key)?.()
    jobs.delete(key)
  }
  function start(
    key: string,
    eligible: () => boolean,
    read: (signal: AbortSignal) => Promise<void>,
    failure?: unknown,
  ) {
    if (jobs.has(key) || lifetime.signal.aborted) return
    let index = 0,
      timer: number | undefined
    const controller = new AbortController()
    function cancelJob() {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', visible)
    }
    function visible() {
      if (document.visibilityState !== 'visible') return
      document.removeEventListener('visibilitychange', visible)
      void check()
    }
    function plan(error?: unknown) {
      if (controller.signal.aborted) return
      const wait = error instanceof ApiError ? error.retryAfterMs : undefined
      if (
        index >= delays.length ||
        (error instanceof ApiError && [401, 403].includes(error.status)) ||
        (error instanceof ApiError && error.status === 429 && !wait) ||
        (wait && wait > 2_147_483_647)
      ) {
        cancel(key)
        return
      }
      timer = window.setTimeout(check, Math.max(delays[index++], wait ?? 0))
    }
    async function check() {
      if (controller.signal.aborted) return
      if (document.visibilityState !== 'visible') {
        document.addEventListener('visibilitychange', visible)
        return
      }
      if (!eligible()) return cancel(key)
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(12000)])
      try {
        await read(signal)
        plan()
      } catch (error) {
        plan(error)
      }
    }
    jobs.set(key, cancelJob)
    plan(failure)
  }
  onBeforeUnmount(() => {
    lifetime.abort()
    for (const key of jobs.keys()) cancel(key)
  })
  return { start, cancel }
}
