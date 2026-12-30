import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { ref } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { usePendingIndex } = await vite.ssrLoadModule('/src/application/interactions/pendingIndex.ts')
const scope = { target: 'east', epoch: 'one' }
function setup(t) {
  let n = 0
  const frames = new Map()
  const reads = []
  const hosts = ref([{ target: 'east', connection: 'online', manageable: true }])
  const versions = ref({ east: { epoch: 'one', revision: 1 } })
  const pending = ref([])
  let current = true
  const globals = {
    document: { visibilityState: 'visible' },
    window: Object.assign(new EventTarget(), { setTimeout }),
    requestAnimationFrame(callback) {
      const id = ++n
      frames.set(id, callback)
      return id
    },
    cancelAnimationFrame(id) {
      frames.delete(id)
    },
  }
  for (const [name, value] of Object.entries(globals)) {
    const prior = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, { configurable: true, value })
    t.after(() => {
      if (prior) Object.defineProperty(globalThis, name, prior)
      else delete globalThis[name]
    })
  }
  const state = usePendingIndex(
    {
      pending,
      versions,
      environmentLoaded: ref(true),
      environments: hosts,
      identityCurrent: () => current,
      isActive: () => current,
      writeReady: () => current,
      expire: assert.fail,
      denyTarget: assert.fail,
      readPendingIndex(scope, signal) {
        const p = Promise.withResolvers()
        reads.push({ scope, signal, ...p })
        return p.promise
      },
    },
    () => {},
  )
  t.after(() => state.cancelPendingReads())
  const pump = () => {
    const callbacks = [...frames.values()]
    frames.clear()
    for (const fn of callbacks) fn()
  }
  return { state, pump, reads, versions, hosts, pending, frames, expire: () => (current = false) }
}
test('live version changes read once on the next foreground frame', (t) => {
  const { state, reads, versions, pump, frames } = setup(t)
  for (let revision = 1; revision < 4; revision++) {
    versions.value.east.revision = revision
    state.queuePendingRefresh(scope, 'frame')
  }
  assert.equal(frames.size, 1)
  assert.equal(reads.length, 0)
  pump()
  assert.equal(frames.size, 0)
  assert.equal(reads.length, 1)
  state.cancelPendingReads()
  assert.equal(reads[0].signal.aborted, true)
})
test('explicit interaction still reads immediately', (t) => {
  const { state, reads, pump } = setup(t)
  state.queuePendingRefresh(scope, 'frame')
  state.queuePendingRefresh(scope)
  assert.equal(reads.length, 1)
  pump()
  assert.equal(reads.length, 1)
})
test('cancelled navigation with no pagehide delivers its original queued read', (t) => {
  const { state, reads, pump } = setup(t)
  state.queuePendingRefresh(scope, 'frame')
  const e = new Event('beforeunload', { cancelable: true })
  window.addEventListener('beforeunload', (e) => e.preventDefault(), { once: true })
  assert.equal(window.dispatchEvent(e), false)
  pump()
  assert.equal(reads.length, 1)
})
test('hidden and suspended pages need a revalidated environment on restoration', (t) => {
  const { state, reads, pump, versions } = setup(t)
  state.queuePendingRefresh(scope, 'frame')
  document.visibilityState = 'hidden'
  pump()
  assert.equal(reads.length, 0)
  state.disconnectPending(true)
  versions.value = { east: { epoch: 'two', revision: 0 } }
  document.visibilityState = 'visible'
  state.queuePendingRefresh({ ...scope, epoch: 'two' }, 'frame')
  pump()
  assert.deepEqual(
    reads.map((r) => r.scope.epoch),
    ['two'],
  )
})
for (const scenario of ['teardown', 'identity', 'epoch', 'target', 'authorization', 'catalog']) {
  test('stop obsolete frame before dispatch on ' + scenario, (t) => {
    const { state, reads, hosts, versions, frames, pump, expire, pending } = setup(t)
    state.queuePendingRefresh(scope, 'frame')
    if (scenario === 'teardown') {
      state.cancelPendingReads()
      assert.equal(frames.size, 0)
    }
    if (scenario === 'identity') expire()
    if (scenario === 'epoch') versions.value.east.epoch = 'two'
    if (scenario === 'target') {
      state.denyPendingTarget(scope.target)
      assert.equal(frames.size, 0)
    }
    if (scenario === 'authorization') hosts.value[0].manageable = false
    if (scenario === 'catalog') pending.value = [{ ...scope, revision: 2, complete: true, items: [] }]
    pump()
    assert.equal(reads.length, 0)
  })
}
