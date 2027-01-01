import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createSessionCoordinator } from '../src/auth/sessionCoordinator.ts'

const identity = (name = 'alice', device = 'device-a') => ({
  principalId: name,
  workspaceId: 'workspace-' + name,
  deviceId: device,
  generation: 0,
})
const snapshot = (context = identity(), options = {}) => ({
  authenticated: !!context,
  mustChangePassword: false,
  promptLibraryAccess: !!context,
  manageThreads: !!context,
  deleteThreads: !!context,
  identity: context,
  account: context ? { name: context.principalId, platformAdmin: true } : undefined,
  ...options,
})
function fixture() {
  const reads = []
  const bindings = []
  let invalidations = 0
  let loginError
  const auth = createSessionCoordinator(
    {
      identity(signal) {
        return new Promise((resolve, reject) => reads.push({ signal, resolve, reject }))
      },
      async login() {
        if (loginError) throw loginError
      },
    },
    (...args) => bindings.push(args),
    () => invalidations++,
  )
  async function next() {
    await Promise.resolve()
    return reads.at(-1)
  }
  async function restore(value = snapshot()) {
    const pending = auth.restore()
    ;(await next()).resolve(value)
    return pending
  }
  return {
    auth,
    reads,
    bindings,
    next,
    restore,
    invalidations: () => invalidations,
    failLogin: (e) => (loginError = e),
  }
}

test('same generation shares one read; individual cancellation does not cancel it', async () => {
  const f = fixture()
  const state = await f.restore()
  assert.ok(Object.isFrozen(state.identity))
  const a = new AbortController()
  const b = new AbortController()
  const first = f.auth.verifySensitive(state.identity, a.signal)
  const second = f.auth.verifySensitive(state.identity, b.signal)
  const read = await f.next()
  assert.equal(f.reads.length, 2)
  a.abort()
  await assert.rejects(first, { name: 'AbortError' })
  assert.equal(read.signal.aborted, false)
  read.resolve(snapshot(identity(), { account: { name: 'alice', platformAdmin: false } }))
  assert.equal(await second, true)
  assert.equal(f.auth.state.value.account.platformAdmin, false)
  assert.equal(f.auth.state.value.identity, state.identity)
})

test('revocation and late old results cannot bind a new scope', async () => {
  const f = fixture()
  const a = await f.restore()
  const first = f.auth.verifySensitive(a.identity, new AbortController().signal)
  const old = await f.next()
  f.auth.invalidate()
  const fresh = await f.restore(snapshot(identity('bob', 'device-b')))
  assert.equal(old.signal.aborted, true)
  old.resolve(snapshot())
  assert.equal(await first, false)
  assert.notEqual(fresh.identity.generation, a.identity.generation)
  assert.equal(f.auth.state.value.identity.principalId, 'bob')
  assert.deepEqual(f.bindings.at(-1), ['device-b'])
  assert.equal(await f.auth.verifySensitive(a.identity, new AbortController().signal), false)
})

test('unexpected changed cookie is not bound, including recovery after 401', async () => {
  for (const recovery of [false, true]) {
    const f = fixture()
    const a = await f.restore()
    const pending = recovery
      ? f.auth.recover()
      : f.auth.verifySensitive(a.identity, new AbortController().signal)
    ;(await f.next()).resolve(snapshot(identity('bob', 'device-b')))
    await pending
    assert.equal(f.auth.state.value.authenticated, false)
    assert.equal(f.auth.state.value.identity, null)
    assert.equal(f.auth.phase.value, 'signed-out')
    assert.ok(f.bindings.every(([device]) => device !== 'device-b'))
    assert.ok(f.invalidations() >= 1)
    const login = f.auth.login({ username: 'bob', password: 'fixture', remember: false })
    await Promise.resolve()
    ;(await f.next()).resolve(snapshot(identity('bob', 'device-b')))
    await login
    assert.equal(f.auth.state.value.identity.principalId, 'bob')
  }
})

test('transient errors preserve scope; restriction and logout invalidate it', async () => {
  const f = fixture()
  const a = await f.restore()
  const pending = f.auth.verifySensitive(a.identity, new AbortController().signal)
  ;(await f.next()).reject(new Error('fixture offline'))
  await assert.rejects(pending, /fixture offline/)
  assert.equal(f.auth.phase.value, 'degraded')
  assert.equal(f.auth.state.value.identity, a.identity)
  const restricted = f.auth.verifySensitive(a.identity, new AbortController().signal)
  ;(await f.next()).resolve(snapshot(identity(), { mustChangePassword: true }))
  assert.equal(await restricted, false)
  assert.equal(f.auth.phase.value, 'restricted')
  assert.notEqual(f.auth.state.value.identity.generation, a.identity.generation)
  f.auth.invalidate()
  await f.restore(snapshot(null))
  f.failLogin(new Error('fixture incorrect password'))
  await assert.rejects(f.auth.login({ username: 'alice', password: 'fixture', remember: false }), /incorrect/)
  assert.equal(f.auth.state.value.authenticated, false)
  assert.equal(f.auth.phase.value, 'signed-out')
})

test('recovery failure retains the expected identity until explicitly replaced', async () => {
  const f = fixture()
  await f.restore()
  const recovery = f.auth.recover()
  ;(await f.next()).reject(new Error('offline'))
  await assert.rejects(recovery, /offline/)
  assert.equal(f.auth.state.value, null)
  await f.restore(snapshot(identity('bob', 'device-b')))
  assert.equal(f.auth.state.value.authenticated, false)
  assert.ok(f.bindings.every(([device]) => device !== 'device-b'))
})

test('stable read ownership does not consult the network; one recovery read is shared', async () => {
  const f = fixture()
  const a = await f.restore()
  const signal = new AbortController().signal
  for (let i = 0; i < 10; i++) {
    assert.equal(f.auth.isCurrent(a.identity, signal), true)
    assert.equal(await f.auth.revalidateRecovery(a.identity, signal), true)
  }
  assert.equal(f.reads.length, 1)
  f.auth.degrade()
  const first = f.auth.revalidateRecovery(a.identity, signal)
  const second = f.auth.revalidateRecovery(a.identity, signal)
  const read = await f.next()
  assert.equal(f.reads.length, 2)
  read.resolve(snapshot())
  assert.deepEqual(await Promise.all([first, second]), [true, true])
  assert.equal(await f.auth.revalidateRecovery(a.identity, signal), true)
  assert.equal(f.reads.length, 2)
  const cancelled = new AbortController()
  cancelled.abort()
  assert.equal(f.auth.isCurrent(a.identity, cancelled.signal), false)
  f.auth.invalidate()
  assert.equal(f.auth.isCurrent(a.identity), false)
  assert.equal(await f.auth.revalidateRecovery(a.identity, signal), false)
  assert.equal(f.reads.length, 2)
})

test('write readiness is denied through degradation, cancellation and identity invalidation', async () => {
  const f = fixture()
  const a = await f.restore()
  assert.equal(f.auth.canWrite(a.identity), true)
  f.auth.degrade()
  assert.equal(f.auth.isCurrent(a.identity), true)
  assert.equal(f.auth.canWrite(a.identity), false)
  const recovery = f.auth.revalidateRecovery(a.identity, new AbortController().signal)
  assert.equal(f.auth.canWrite(a.identity), false)
  ;(await f.next()).resolve(snapshot())
  assert.equal(await recovery, true)
  assert.equal(f.auth.canWrite(a.identity), true)
  const cancel = new AbortController()
  cancel.abort()
  assert.equal(f.auth.canWrite(a.identity, cancel.signal), false)
  f.auth.invalidate()
  assert.equal(f.auth.canWrite(a.identity), false)
  const b = await f.restore(snapshot(identity(), { mustChangePassword: true }))
  assert.equal(f.auth.canWrite(b.identity), false)
})

test('incomplete authenticated snapshots never bind a device, even for initial password setup', async () => {
  const f = fixture()
  const result = await f.restore(snapshot(null, { authenticated: true, mustChangePassword: true }))
  assert.equal(result.authenticated, false)
  assert.equal(result.identity, null)
  assert.equal(f.auth.phase.value, 'signed-out')
  assert.equal(f.bindings.at(-1)[0], null)
})

test('disposal cancels an identity read still queued in the same tick', async () => {
  const f = fixture()
  const late = f.auth.restore()
  f.auth.dispose()
  assert.equal(await late, null)
  assert.equal(f.reads.length, 0)
  assert.equal(await f.auth.restore(), null)
})

test('a late success after the shared timeout keeps writes blocked', async (t) => {
  const f = fixture()
  const a = await f.restore()
  const timer = new AbortController()
  t.mock.method(AbortSignal, 'timeout', () => timer.signal)
  const late = f.auth.restore()
  const read = await f.next()
  timer.abort(new DOMException('timeout', 'TimeoutError'))
  read.resolve(snapshot())
  await assert.rejects(late, { name: 'TimeoutError' })
  assert.equal(f.auth.phase.value, 'degraded')
  assert.equal(f.auth.canWrite(a.identity), false)
  assert.equal(f.auth.state.value.identity, a.identity)
})

test('replacement during login cancels the old wait without a second login or restore', async () => {
  const writes = []
  const reads = []
  const auth = createSessionCoordinator(
    {
      login: (_, signal) => new Promise((resolve) => writes.push({ signal, resolve })),
      identity: async () => {
        reads.push(true)
        return snapshot(identity('bob', 'device-b'))
      },
    },
    () => {},
  )
  const input = { username: 'alice', password: 'fixture', remember: false }
  const late = auth.login(input)
  await auth.login(input)
  assert.equal(writes.length, 1)
  auth.invalidate()
  assert.equal(writes[0].signal.aborted, true)
  const replacement = await auth.restore()
  writes[0].resolve()
  await late
  assert.equal(reads.length, 1)
  assert.equal(auth.state.value, replacement)
  assert.equal(auth.canWrite(replacement.identity), true)
})
