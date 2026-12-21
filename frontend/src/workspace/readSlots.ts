// Bound ordinary target GETs before fetch. Snapshots, login, writes and receipts
// have independent server budgets and must never wait on a slow history read.
type Waiter = { target: string; background: boolean; run: () => void }
const waiting = new Set<Waiter>()
const counts = new Map<string, number>()
let active = 0

function pump() {
  for (const item of waiting) {
    if (active >= 9) return
    const count = counts.get(item.target) ?? 0
    // Leave room for an interactive read when the quota or clock is being fetched.
    if (count >= (item.background ? 2 : 3)) continue
    waiting.delete(item)
    counts.set(item.target, count + 1)
    active++
    item.run()
  }
}

export function reserveRead(path: string, signal?: AbortSignal) {
  const match = /^\/api\/v2\/targets\/([^/]+)\/(threads|limits|models|directories|account)(?:[/?]|$)/.exec(
    path,
  )
  if (!match) return
  const target = match[1]
  return new Promise<() => void>((resolve, reject) => {
    signal?.throwIfAborted()
    const abort = () => {
      waiting.delete(item)
      reject(signal?.reason)
    }
    const item = {
      target,
      background: /\/(limits|message-time)(?:\?|$)/.test(path),
      run() {
        signal?.removeEventListener('abort', abort)
        resolve(() => {
          active--
          const count = counts.get(target)! - 1
          if (count) counts.set(target, count)
          else counts.delete(target)
          pump()
        })
      },
    }
    signal?.addEventListener('abort', abort, { once: true })
    waiting.add(item)
    pump()
  })
}
