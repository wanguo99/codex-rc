// INT-100. Mount the actual expired-event listener and session coordinator with synthetic GETs only.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { createRenderer, h, onBeforeUnmount } from 'vue'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const { AUTH_EXPIRED } = await vite.ssrLoadModule('/src/adapters/http/client.ts')
const { identityPort } = await vite.ssrLoadModule('/src/adapters/v2/identity.ts')
const { useWebSession } = await vite.ssrLoadModule('/src/auth/useWebSession.ts')
const { useWorkspaceLifetime } = await vite.ssrLoadModule('/src/workspace/runtime/workspaceLifetime.ts')
const { ApiV2Adapter } = await vite.ssrLoadModule('/src/adapters/v2/workspace.ts')
const { workspaceAccess } = await vite.ssrLoadModule('/src/application/queries/workspaceAccess.ts')
const { useUsage } = await vite.ssrLoadModule('/src/features/usage/useUsage.ts')
const renderer = createRenderer({
  createComment: () => ({}), insert() {}, remove() {}, parentNode: () => ({}), nextSibling: () => null,
})
const scopes = ['east', 'west'].map((target) => ({ target, epoch: 'one' }))
const quota = (updatedAt) => ({ available: true, items: [{ windows: [{ usedPercent: 12 }] }], updatedAt })
const authenticated = (id) => ({
  authenticated: true, user: { id, username: id }, workspace: { id: 'space' }, deviceId: id,
})
const noop = () => {}

function browser() {
  globalThis.window = Object.assign(new EventTarget(), { setTimeout })
  globalThis.location = new URL('https://sample.invalid/')
  globalThis.history = {
    state: {},
    replaceState(state, _, url) { this.state = state; if (url) location.href = url.href },
  }
  globalThis.document = Object.assign(new EventTarget(), {
    documentElement: { dataset: {} }, getElementById: () => null, querySelector: () => null,
  })
  globalThis.getComputedStyle = () => ({ getPropertyValue: () => '' })
  globalThis.sessionStorage = { getItem: () => null }
  Object.defineProperty(navigator, 'locks', {
    configurable: true, value: { request: async (_, { signal }, fn) => { signal.throwIfAborted(); return fn() } },
  })
}

function hold(status) {
  let stream
  const response = new Response(new ReadableStream({ start(c) { stream = c } }), { status })
  return {
    response,
    finish(data) {
      stream.enqueue(new TextEncoder().encode(JSON.stringify(data)))
      stream.close()
    },
  }
}

for (const name of ['two-responses', 'duplicate-event', 'new-account']) {
  test('INT-100 ' + name, async (t) => {
    t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: 1000 })
    browser()
    const row = { name, h064: [], h070: [], identity: [], expired: [], releases: 0, clears: 0,
      unexpected: 0, cancelled: false, oldCleared: false, newPreserved: null, signedOut: false }
    const now = () => Date.now() - 31000
    const renew = name === 'new-account'
    const duplicate = name === 'duplicate-event'
    const current = hold(200)
    const requests = []
    let session, active
    t.mock.method(globalThis, 'fetch', async (path, options) => {
      if (options.method !== 'GET' || options.signal.aborted) row.unexpected++
      if (path === '/api/v2/auth/session') {
        row.identity.push(now())
        if (row.identity.length === 2) return current.response
        return Response.json(authenticated(row.identity.length === 1 ? 'first' : 'next'))
      }
      const match = path.match(/^\/api\/v2\/targets\/(east|west)\/(limits|pending)$/)
      const next = row.identity.length > 2
      if (!match || options.headers['X-RC-Device'] !== (next ? 'next' : 'first')) row.unexpected++
      if (match?.[2] === 'pending') {
        row.h070.push(now())
        return Response.json({ targetId: match[1], epoch: 'one', revision: 1, complete: true, items: [] })
      }
      row.h064.push(now())
      if (now() < 0 || next) return Response.json(quota(next ? 2 : 1))
      const pending = hold(401)
      requests.push({ ...pending, signal: options.signal })
      return pending.response
    })
    const child = {
      setup() {
        const { identity } = session.auth.value
        const access = workspaceAccess(new ApiV2Adapter(), {
          identityCurrent: (signal) => session.authSession.isCurrent(identity, signal),
          currentRowScope: () => true,
        })
        const usage = active = useUsage(access.readLimits)
        const lifetime = useWorkspaceLifetime(() => ({
          usage, cancelPendingReads: noop, cancelPagination: noop, reader: { reset: noop }, realtime: { stop: noop },
        }))
        onBeforeUnmount(() => { lifetime.releaseWorkspace(); row.releases++ })
        return () => null
      },
    }
    const app = renderer.createApp({
      setup() {
        session = useWebSession(identityPort, { clearScope() { row.clears++ }, clearNavigation: noop })
        return () => session.auth.value?.identity ? h(child, { key: session.auth.value.identity.generation }) : null
      },
    })
    window.addEventListener(AUTH_EXPIRED, () => row.expired.push(now()))
    t.after(() => {
      t.diagnostic('DISABLED ' + JSON.stringify(row))
      app.unmount()
      delete navigator.locks
      for (const key of ['window', 'history', 'document', 'getComputedStyle', 'location', 'sessionStorage'])
        delete globalThis[key]
    })
    app.mount({})
    await session.loadIdentity()
    await setImmediate()
    const old = active
    for (const s of scopes) {
      await old.pull(s)
      assert.deepEqual(old.value(s).limits, quota(1))
    }
    t.mock.timers.tick(30000)
    const reads = scopes.map((s) => old.pull(s))
    await setImmediate()
    assert.equal(requests.length, 2)
    assert.ok(requests.every((r) => r.response.bodyUsed && !r.signal.aborted))
    const reject = (n) => requests[n].finish({ code: 'AUTH_REQUIRED', requestId: randomUUID(), detail: 'synthetic' })
    t.mock.timers.tick(100)
    reject(0)
    await setImmediate()
    row.cancelled = requests[1].signal.aborted
    row.oldCleared = scopes.every((s) => old.value(s).limits === null)
    assert.ok(current.response.bodyUsed)
    t.mock.timers.tick(100)
    if (duplicate) window.dispatchEvent(new Event(AUTH_EXPIRED))
    if (!renew) reject(1)
    await setImmediate()
    t.mock.timers.tick(100)
    current.finish({ authenticated: false })
    await setImmediate()
    row.signedOut = session.auth.value?.authenticated === false
    if (renew) {
      t.mock.timers.tick(100)
      await session.loadIdentity()
      await setImmediate()
      assert.notEqual(old, active)
      await active.pull(scopes[1])
      t.mock.timers.tick(100)
      reject(1)
    }
    await Promise.all(reads)
    await setImmediate()
    if (renew) row.newPreserved = session.auth.value?.identity?.principalId === 'next' &&
      active.value(scopes[1]).limits?.updatedAt === 2 && !active.value(scopes[1]).stale
    assert.equal(row.unexpected, 0)
    assert.ok(row.cancelled && row.oldCleared && row.signedOut)
    if (renew) assert.equal(row.newPreserved, true)
    assert.equal(row.releases, 1)
    assert.equal(row.clears, 1)
    assert.deepEqual(row.identity, renew ? [-30000, 100, 400] : [-30000, 100])
    assert.deepEqual(row.expired, duplicate ? [100, 200] : [100])
    assert.deepEqual(row.h064, renew ? [-30000, -30000, 0, 0, 400] : [-30000, -30000, 0, 0])
    assert.deepEqual(row.h070, renew ? [-30000, -30000, 400] : [-30000, -30000])
  })
}
