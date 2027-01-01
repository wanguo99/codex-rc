import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRenderer, ref } from 'vue'
import { createServer } from 'vite'
import { useAssetRefresh } from '../src/application/runtime/useAssetRefresh.ts'
import { useWorkspaceRecovery } from '../src/application/runtime/useWorkspaceRecovery.ts'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { recoveryPort: entryPort } = await vite.ssrLoadModule('/src/adapters/http/recovery.ts')
const { reportReadConnectionLoss } = await vite.ssrLoadModule('/src/adapters/http/client.ts')

test('an expired public entry probe cannot queue a reload, even if a late response ignores abort', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const pending = []
  let reloads = 0
  let writing = false
  const browser = {
    window: globalThis,
    document: {
      hidden: false,
      querySelector: (selector) =>
        selector.startsWith('script') ? { getAttribute: () => '/assets/index-old.js' } : null,
    },
    location: { pathname: '/', reload: () => reloads++ },
    fetch: (_, { signal }) => new Promise((resolve) => pending.push({ resolve, signal })),
  }
  for (const [name, value] of Object.entries(browser)) {
    const descriptor = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { configurable: true, value })
    t.after(() => {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor)
      else delete globalThis[name]
    })
  }
  let check,
    blocked = false
  const renderer = createRenderer({
    createComment: () => ({}),
    insert() {},
    remove() {},
    parentNode() {},
    nextSibling() {},
  })
  const app = renderer.createApp({
    setup() {
      check = useAssetRefresh(() => blocked, { ...entryPort, hasPendingWrites: () => writing })
      return () => null
    },
  })
  app.mount({})
  const complete = (n) =>
    pending[n].resolve(
      new Response(
        '<html data-codex-startup><script type="module" src="/assets/index-next.js"></script></html>',
        { headers: { 'content-type': 'text/html' } },
      ),
    )
  const expired = check()
  t.mock.timers.tick(8000)
  assert.ok(pending[0].signal.aborted)
  complete(0)
  await expired
  t.mock.timers.tick(3000)
  assert.equal(reloads, 0)
  blocked = true
  const valid = check()
  complete(1)
  await valid
  t.mock.timers.tick(2500)
  assert.equal(reloads, 0)
  blocked = false
  writing = true
  t.mock.timers.tick(2000)
  assert.equal(reloads, 0)
  writing = false
  t.mock.timers.tick(2000)
  assert.equal(reloads, 1)
  const unmounted = check()
  app.unmount()
  assert.ok(pending[2].signal.aborted)
  complete(2)
  await unmounted
  t.mock.timers.tick(10000)
  assert.equal(reloads, 1)
})

test('read restoration and socket recovery are independent and do not reissue a command', (t) => {
  globalThis.window = new EventTarget()
  globalThis.document = { visibilityState: 'visible' }
  t.after(() => {
    delete globalThis.window
    delete globalThis.document
  })
  const controller = new AbortController()
  const effects = []
  const effect =
    (name) =>
    (...args) =>
      effects.push([name, ...args])
  const current = { target: 'east', epoch: 'live', threadId: 'shared' }
  const versions = ref({ east: { epoch: 'live', revision: 1 }, west: { epoch: 'live', revision: 2 } })
  const recovery = useWorkspaceRecovery(entryPort, {
    versions,
    runtime: { cancel: effect('cancel'), schedule: effect('refresh'), scheduleLive: effect('scheduleLive') },
    selected: () => current,
    writeReady: () => false,
    degraded: effect('degraded'),
    invalidateControl: effect('invalidate'),
    refreshControl: effect('readControl'),
    disconnectPending: effect('disconnectPending'),
    refreshPending: effect('readPending'),
    interrupted: effect('interrupted'),
    reconnected: effect('reconnected'),
    connected: effect('connected'),
  })
  const { events, streamIssue, recovering, probing } = recovery
  let retries = 0
  recovery.observe(controller.signal, () => retries++)
  reportReadConnectionLoss()
  reportReadConnectionLoss()
  assert.equal(recovering.value, true)
  assert.deepEqual(effects.splice(0), [['degraded']])
  window.dispatchEvent(new Event('online'))
  assert.equal(retries, 1)
  events.connected()
  assert.equal(retries, 1)
  assert.equal(recovering.value, true)
  assert.deepEqual(effects.splice(0), [['connected']])
  events.disconnected('update')
  events.disconnected('network')
  entryPort.confirmReadConnection()
  entryPort.confirmReadConnection()
  assert.equal(retries, 2)
  assert.equal(recovering.value, false)
  assert.equal(streamIssue.value, 'update')
  assert.deepEqual(effects.splice(0), [
    ['interrupted', true],
    ['disconnectPending', false],
    ['degraded'],
    ['interrupted', false],
    ['disconnectPending', false],
    ['degraded'],
  ])
  document.visibilityState = 'hidden'
  events.schedule(true)
  events.schedule(false)
  events.responsive()
  assert.ok(probing.value)
  assert.deepEqual(effects, [])
  document.visibilityState = 'visible'
  versions.value.east.epoch = 'new'
  events.connected()
  events.responsive()
  assert.equal(probing.value, false)
  assert.equal(streamIssue.value, null)
  assert.deepEqual(effects.splice(0), [
    ['disconnectPending', true],
    ['invalidate'],
    ['refresh'],
    ['readPending', { target: 'east', epoch: 'new' }],
    ['readPending', { target: 'west', epoch: 'live' }],
    ['cancel'],
    ['reconnected'],
    ['connected'],
  ])
  controller.abort()
  reportReadConnectionLoss()
  assert.equal(recovering.value, false)
  entryPort.confirmReadConnection()
  window.dispatchEvent(new Event('online'))
  assert.equal(retries, 2)
  assert.deepEqual(effects, [])
})
