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

test('INT-031: a failed identity read blocks polling without losing the expected binding', async () => {
  const f = fixture()
  const a = await f.restore()
  const signal = new AbortController().signal
  const foreground = f.auth.restore()
  ;(await f.next()).reject(new Error('unverified identity'))
  await assert.rejects(foreground, /unverified/)
  for (let i = 0; i < 2; i++) {
    f.auth.degrade()
    assert.equal(f.auth.offlineCheck.value, true)
    assert.equal(f.auth.canWrite(a.identity), false)
    assert.equal(await f.auth.revalidateRecovery(a.identity, signal), false)
  }
  assert.equal(f.reads.length, 2)
  await f.restore()
  assert.equal(f.auth.offlineCheck.value, false)
  assert.equal(f.auth.canWrite(a.identity), true)
  f.auth.degrade()
  const recovery = f.auth.revalidateRecovery(a.identity, signal)
  ;(await f.next()).reject(new Error('failed background check'))
  await assert.rejects(recovery, /background/)
  assert.equal(f.auth.offlineCheck.value, true)
  assert.equal(await f.auth.revalidateRecovery(a.identity, signal), false)
  assert.equal(f.reads.length, 4)
  const changed = await f.restore(snapshot(identity('bob', 'device-b')))
  assert.equal(changed.authenticated, false)
  assert.equal(f.auth.offlineCheck.value, false)
  assert.equal(f.auth.isCurrent(a.identity), false)
  assert.ok(f.bindings.every(([device]) => device !== 'device-b'))
})

test('BASE-11: a disconnected directory read may probe availability but cannot authorize a write or reveal a new user', async () => {
  const f = fixture()
  const a = await f.restore()
  const signal = new AbortController().signal
  const probe = () => f.auth.revalidateRecovery(a.identity, signal, 'disconnected-environments')
  f.auth.degrade()
  assert.equal(await probe(), true)
  assert.equal(f.reads.length, 1)
  assert.equal(f.auth.canWrite(a.identity), false)
  const first = f.auth.revalidateRecovery(a.identity, signal)
  const second = f.auth.revalidateRecovery(a.identity, signal)
  ;(await f.next()).reject(new Error('network down'))
  await Promise.all([assert.rejects(first, /network down/), assert.rejects(second, /network down/)])
  assert.equal(f.reads.length, 2)
  assert.equal(await probe(), false)
  assert.equal(f.auth.offlineCheck.value, true)
  assert.equal(f.auth.canWrite(a.identity), false)
  const changed = await f.restore(snapshot(identity('bob', 'device-b')))
  assert.equal(changed.authenticated, false)
  assert.equal(await probe(), false)
  assert.ok(f.bindings.every(([device]) => device !== 'device-b'))
})
