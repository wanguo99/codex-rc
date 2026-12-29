import { watch, type Ref } from 'vue'
import { mergeCatalogPage, type CatalogPage } from '../../domain/environment'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import type { EnvironmentScope } from '../../domain/scope'

// A new target can be empty on both initial reads. Only wait for a live
// notification while the first history page is already in flight. The page
// owns its result, including any refusal. It also ends a speculative recheck.
export function waitForInitialPending(
  { target, epoch }: EnvironmentScope,
  pending: Readonly<Ref<PendingIndexSnapshot[]>>,
  history: Promise<CatalogPage>,
  selection: AbortSignal,
) {
  const finished = new AbortController()
  const done = () => finished.abort()
  history.then(done, done)
  const signal = AbortSignal.any([finished.signal, selection])
  return new Promise<AbortSignal>((resolve) => {
    function release() {
      stop()
      signal.removeEventListener('abort', release)
      resolve(signal)
    }
    function check() {
      if (
        signal.aborted ||
        pending.value.some(
          (row) => row.target === target && row.epoch === epoch && row.complete && row.items.length,
        )
      )
        release()
    }
    const stop = watch(pending, check)
    signal.addEventListener('abort', release, { once: true })
    check()
  })
}

export async function runCatalogRefresh(
  allowed: ReadonlySet<string>,
  priority: string | undefined,
  currentRefresh: () => boolean,
  readTarget: (target: string) => Promise<void>,
) {
  const queue = [...allowed].sort((a, b) => Number(b === priority) - Number(a === priority)).values()
  const worker = async () => {
    for (const target of queue) {
      if (!currentRefresh()) return
      await readTarget(target)
    }
  }
  await Promise.all(Array.from({ length: Math.min(3, allowed.size) }, worker))
}
export async function continueCatalog(
  page: CatalogPage,
  count: number,
  read: (page: CatalogPage, cursor: string) => Promise<CatalogPage>,
  publish: (page: CatalogPage) => void,
  current: () => boolean,
) {
  for (let i = 1; i < count && page.nextCursor; i++) {
    const cursor: string = page.nextCursor
    const next = await read(page, cursor)
    if (!current()) return
    page = mergeCatalogPage(page, next)
    publish(page)
  }
}
