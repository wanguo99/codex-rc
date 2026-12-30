import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  server: { middlewareMode: true, watch: null, ws: false },
  appType: 'custom',
  logLevel: 'silent',
})
test.after(() => vite.close())
const load = (name) => vite.ssrLoadModule('/src/' + name + '.ts')
const http = await load('adapters/http/client')
const { identityPort } = await load('adapters/v2/identity')
const { recoveryPort } = await load('adapters/http/recovery')
const { createSessionCoordinator } = await load('auth/sessionCoordinator')
const { useWorkspaceRuntime } = await load('application/runtime/useWorkspaceRuntime')
const { useEnvironmentRuntime } = await load('application/runtime/useEnvironmentRuntime')
const { useWorkspaceLifetime } = await load('workspace/runtime/workspaceLifetime')
const session = '/api/v2/auth/session'
const quota = '/api/v2/targets/east/limits'
const targets = '/api/v2/targets'
const blank = '/api/v2/targets/east/threads/thread/messages'

// A navigation cancels a GET at 7 s, before pagehide. The regular visible
// poll at 10 s still runs and requests a workspace refresh 250 ms later.
// Reuse the real scheduler, identity coordinator and HTTP adapter.
async function fixture(t, { deny = false, late = false } = {}) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'], now: 0 })
  t.mock.method(performance, 'now', () => Date.now())
  const frames = new Map()
  const events = []
  const locks = []
  const errors = []
  let serial = 0,
    navigating = true
  globalThis.window = Object.assign(new EventTarget(), {
    setTimeout,
    setInterval,
    clearTimeout,
    clearInterval,
    requestAnimationFrame: (cb) => {
      frames.set(++serial, cb)
      return serial
    },
    cancelAnimationFrame: (id) => frames.delete(id),
  })
  globalThis.document = { visibilityState: 'visible' }
  globalThis.history = {
    state: {},
    replaceState(next) {
      this.state = next
    },
  }
  Object.defineProperty(navigator, 'locks', {
    configurable: true,
    value: {
      async request(k, { signal }, fn) {
        assert.equal(k, 'codex-rc.browser')
        signal.throwIfAborted()
        locks.push(Date.now())
        return fn()
      },
    },
  })
  const tick = async (ms) => {
    t.mock.timers.tick(ms)
    await setImmediate()
  }
  const identities = () => events.filter((row) => row.path === session).map((x) => x.at)
  t.mock.method(globalThis, 'fetch', async (path, { method, signal }) => {
    signal.throwIfAborted()
    events.push({ path, method, at: Date.now() })
    if (path === session) {
      if (navigating && identities().length > 1) throw new TypeError('synthetic WebKit navigation refusal')
      if (deny && identities().length > 1) return Response.json({ message: 'fixture' }, { status: 403 })
      return Response.json({
        authenticated: true,
        deviceId: 'device',
        user: { id: 'user' },
        workspace: { id: 'workspace' },
      })
    }
    if (path === targets) return Response.json({ items: [] })
    assert.equal(path, quota)
    if (events.filter((x) => x.path === quota).length === 1) throw new TypeError('cancelled GET')
    navigating = false
    return Response.json({ available: true })
  })
  http.resetReadConnection()
  const auth = createSessionCoordinator(identityPort, http.bindSessionDevice)
  const { identity } = await auth.restore()
  http.bindMutationReadiness(() => auth.canWrite(identity))
  const env = useEnvironmentRuntime(
    {
      identity,
      adapter: {
        listEnvironments: async (signal) => (await http.request(targets, undefined, 'GET', signal)).items,
      },
      revalidateRecovery: auth.revalidateRecovery,
    },
    () => {},
  )
  const owner = new AbortController()
  const poll = []
  const lifetime = useWorkspaceLifetime(() => ({
    schedule: runtime.schedule,
    quotaRecovery: { value: false },
    catalog: { value: [] },
    retryMutes() {},
    transcriptSync: { poll: () => poll.push(Date.now()) },
  }))
  const runtime = useWorkspaceRuntime({
    mount: (signal) => recoveryPort.observeReads(signal, auth.degrade, () => {}),
    release() {},
    poll: lifetime.pollWorkspace,
    probing: () => false,
    begin() {},
    finish() {},
    defer() {},
    report: (error) => errors.push(error),
    read: async (signal) => !!(await env.refresh(signal, () => auth.isCurrent(identity, signal))),
  })
  t.after(() => {
    runtime.stop()
    owner.abort()
    auth.dispose()
    http.bindMutationReadiness(null)
    http.resetReadConnection()
    delete navigator.locks
    delete globalThis.window
    delete globalThis.document
    delete globalThis.history
  })
  runtime.start()
  await tick(late ? 9950 : 7000)
  assert.deepEqual(locks, [0])
  assert.equal(auth.canWrite(identity), true)
  const reading = http.request(quota, undefined, 'GET', owner.signal).catch((e) => e)
  await setImmediate()
  assert.equal(auth.canWrite(identity), false)
  if (late) {
    // At 10.25 s the identity timer fires 300 ms after the interrupted GET.
    await tick(50)
  } else {
    await tick(350)
    assert.equal(frames.size, 1)
    await tick(2650)
  }
  assert.deepEqual(poll, [10000])
  await tick(250)
  if (late) {
    assert.equal(frames.size, 0)
    assert.deepEqual(identities(), [0])
    assert.deepEqual(locks, [0])
    await tick(50)
  }
  const resume = async () => {
    release()
    for (const fn of [...frames.values()]) fn()
    await setImmediate()
  }
  assert.equal(frames.size, 1)
  assert.deepEqual(identities(), [0])
  assert.deepEqual(locks, [0])
  assert.equal(auth.canWrite(identity), false)
  const write = await http.request(blank, { operationId: 'synthetic' }, 'POST').catch((e) => e)
  assert.equal(write.status, 403)

  async function verify(at, canWrite, failures = []) {
    await tick(300)
    assert.ok(events.every((e) => e.method === 'GET'))
    assert.equal(frames.size, 0)
    assert.equal(runtime.refreshing.value, false)
    assert.deepEqual(identities(), at)
    assert.deepEqual(locks, at)
    assert.equal(auth.canWrite(identity), canWrite)
    assert.deepEqual(
      errors.map((x) => x.status),
      failures,
    )
  }
  function release() {
    navigating = false
  }
  return { auth, owner, locks, frames, reading, tick, resume, identities, release, verify }
}

for (const deny of [false, true]) {
  test('the resumed workspace checks identity before writes, HTTP ' + (deny ? 403 : 200), async (t) => {
    const { reading, tick, resume, verify } = await fixture(t, { deny })
    await tick(750)
    await resume()
    assert.equal((await reading).available, true)
    await verify([0, 11000], !deny, deny ? [403] : [])
  })
}

test('the original five-second wake-up bounds both reads without another paint', async (t) => {
  const { frames, reading, tick, release, verify } = await fixture(t)
  await tick(1749)
  assert.equal(frames.size, 1)
  release()
  await tick(1)
  assert.equal((await reading).available, true)
  await verify([0, 12000], true)
})

test('closing the last waiting view releases the independent identity check', async (t) => {
  const { owner, reading, verify, release } = await fixture(t)
  release()
  owner.abort()
  assert.equal((await reading).name, 'AbortError')
  await setImmediate()
  await verify([0, 10250], true)
})

test('invalidating the device drops the pending identity check before the lock', async (t) => {
  const { auth, reading, verify } = await fixture(t)
  auth.invalidate()
  assert.equal((await reading).status, 409)
  await verify([0], false)
})

test('the identity deadline is observed while waiting outside the browser lock', async (t) => {
  const { locks, reading, identities, tick, resume } = await fixture(t)
  const deadline = new AbortController()
  const timeout = new DOMException('synthetic timeout', 'TimeoutError')
  const result = identityPort.identity(deadline.signal).catch((e) => e)
  deadline.abort(timeout)
  await setImmediate()
  assert.equal(await result, timeout)
  assert.deepEqual(locks, [0])
  await tick(750)
  await resume()
  assert.equal((await reading).available, true)
  assert.deepEqual(identities(), [0, 11000])
})

test('a poll during initial backoff waits outside the login lock for paint', async (t) => {
  const { reading, tick, resume, verify } = await fixture(t, { late: true })
  await tick(600)
  await resume()
  assert.equal((await reading).available, true)
  await verify([0, 10900], true)
})
