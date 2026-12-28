import { setImmediate as drain } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import test from 'node:test'
import { createServer } from 'vite'
import { createRenderer, ref } from 'vue'

const server = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => server.close())
const { useTranscriptReader } = await server.ssrLoadModule('/src/workspace/transcriptStore.ts')
export const { ApiError } = await server.ssrLoadModule('/src/adapters/http/client.ts')
export const scope = { target: 'east', epoch: 'one', threadId: 'shared' }
export const mark = { turn: 'old', item: 'old', width: 360, block: 0, fraction: 0, offset: 0, pages: 2 }
export const item = (id) => ({ id, type: 'agentMessage', text: id })
export const turn = (id) => ({ id, status: 'completed', items: [item(id)] })
export const page = (id, nextCursor = null) => ({ turns: [turn(id)], nextCursor })

// Exercise the real Vue setup/unmount hooks without a fake HTTP service, DOM or clock.
// An abandoned port may still resolve. Tests deliberately do not reject it on abort.
export function openReader(t, bookmark = async () => undefined, { account, canRebind } = {}) {
  const calls = []
  const reports = []
  const archived = ref(false)
  const visible = ref(true)
  const updating = ref(false)
  const binding = ref({ account: 'owner', revision: 1 })
  const settingsReady = ref(true)
  const positions = {
    account: account ?? (() => binding.value?.account),
    ready: () => settingsReady.value,
    read: bookmark,
    write: (...args) => reports.push(['write', ...args]),
    retry: () => {},
  }
  t.after(() => unmount())
  for (const [name, props] of Object.entries({
    window: { setTimeout, clearTimeout },
    document: { visibilityState: 'visible' },
    cancelAnimationFrame: null,
  })) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, {
      value: props ? Object.assign(new EventTarget(), props) : () => {},
      configurable: true,
    })
    t.after(() => (previous ? Object.defineProperty(globalThis, name, previous) : delete globalThis[name]))
  }
  const renderer = createRenderer({ createComment: () => ({}), insert() {}, remove() {} })
  let reader
  const app = renderer.createApp({
    setup() {
      reader = useTranscriptReader(
        {
          readTranscript(ref, query, signal) {
            const deferred = Promise.withResolvers()
            calls.push({ ref, query, signal, ...deferred })
            return deferred.promise
          },
        },
        archived,
        (signal) => !signal.aborted,
        () => reports.push(['expired']),
        (ref) => reports.push(['forbidden', ref]),
        (ref) => reports.push(['seen', ref]),
        () => updating.value,
        positions,
        () => visible.value,
        () => binding.value,
        canRebind,
      )
      return () => null
    },
  })
  app.mount({})
  let mounted = true
  function unmount() {
    if (mounted) app.unmount()
    mounted = false
  }
  return {
    reader,
    calls,
    reports,
    archived,
    visible,
    updating,
    binding,
    settingsReady,
    unmount,
    drain,
    ids: () => reader.transcript.value?.turns.map((entry) => entry.id),
    load: (kind = 'open', ref = scope) => reader.load(ref, kind),
  }
}
export const { useTranscriptSync } = await server.ssrLoadModule('/src/workspace/transcriptSync.ts')
export const { useTranscriptSubscription } = await server.ssrLoadModule(
  '/src/application/realtime/useTranscriptSubscription.ts',
)
export const { createTranscriptSubscription } = await server.ssrLoadModule(
  '/src/adapters/events/transcript.ts',
)
