import assert from 'node:assert/strict'
import test from 'node:test'
import { setImmediate } from 'node:timers/promises'
import { useWorkspaceNotifications } from '../src/application/runtime/useWorkspaceNotifications.ts'
import { useWorkspaceRuntime } from '../src/application/runtime/useWorkspaceRuntime.ts'
import { useEnvironmentRuntime } from '../src/application/runtime/useEnvironmentRuntime.ts'

function fixture(t, hooks = {}) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval', 'Date'], now: 1 })
  t.mock.method(performance, 'now', () => Date.now())
  globalThis.window = globalThis
  globalThis.document = { visibilityState: 'visible' }
  t.after(() => {
    delete globalThis.window
    delete globalThis.document
  })
  const history = []
  const reads = []
  const runtime = useWorkspaceRuntime({
    mount(signal) {
      history.push('mount')
      signal.addEventListener('abort', () => history.push('detached'))
    },
    release: () => history.push('release'),
    poll: () => history.push('poll'),
    probing: () => false,
    begin: () => history.push('begin'),
    read: (signal) => new Promise((resolve, reject) => reads.push({ signal, resolve, reject })),
    finish: (result) => history.push(result),
    report: (error) => history.push(error),
    defer: () => history.push('hidden'),
    ...hooks,
  })
  return { runtime, history, reads, tick: (ms) => t.mock.timers.tick(ms) }
}

test('mount and revoke exactly once, including a read which ignores cancellation', async (t) => {
  const { runtime, history, reads, tick } = fixture(t)
  runtime.start()
  runtime.start()
  runtime.schedule()
  assert.equal(runtime.refreshing.value, true)
  runtime.stop()
  assert.equal(reads[0].signal.aborted, true)
  reads[0].resolve(true)
  await setImmediate()
  runtime.start()
  runtime.stop()
  await runtime.refresh()
  runtime.scheduleLive(2)
  tick(30000)
  assert.equal(runtime.active, false)
  assert.equal(reads.length, 1)
  assert.deepEqual(history, ['mount', 'begin', 'detached', 'release'])
})

test('mount failure and cancellation both release the partially created resources', (t) => {
  const { runtime, history, tick } = fixture(t, {
    mount(signal) {
      signal.addEventListener('abort', () => history.push('detached'))
      throw new Error('fixture mount')
    },
  })
  assert.throws(runtime.start, /fixture mount/)
  runtime.stop()
  tick(10000)
  assert.deepEqual(history, ['detached', 'release'])
})

test('concurrent refresh coalesces, superseded pages cannot commit or report a late error', async (t) => {
  const { runtime, reads, history, tick } = fixture(t)
  runtime.start()
  await Promise.all([runtime.refresh(), runtime.refresh()])
  runtime.cancel()
  reads[0].reject(new Error('ignored after cancel'))
  await setImmediate()
  assert.equal(reads.length, 1)
  assert.equal(runtime.refreshing.value, false)
  assert.equal(runtime.loading.value, false)
  tick(249)
  assert.equal(reads.length, 1)
  tick(1)
  reads[1].resolve(true)
  await setImmediate()
  assert.deepEqual(history, ['mount', 'begin', false, 'begin', true])
  runtime.stop()
})

test('live changes keep the per-target delay, explicit refresh wins, hidden work waits for foreground', async (t) => {
  let probing = false
  const { runtime, reads, history, tick } = fixture(t, { probing: () => probing })
  runtime.start()
  reads[0].resolve(true)
  await setImmediate()
  runtime.scheduleLive(6)
  tick(8999)
  assert.equal(reads.length, 1)
  tick(1)
  reads[1].resolve(true)
  await setImmediate()
  runtime.scheduleLive(1)
  runtime.schedule()
  runtime.scheduleLive(2)
  globalThis.document.visibilityState = 'hidden'
  tick(1000)
  assert.equal(reads.length, 2)
  assert.equal(history.at(-1), 'hidden')
  globalThis.document.visibilityState = 'visible'
  probing = true
  tick(10000)
  assert.equal(history.at(-1), 'hidden')
  probing = false
  tick(10000)
  assert.equal(history.at(-1), 'poll')
  runtime.stop()
})

function environments() {
  const discarded = []
  let current = true
  let checks = 0
  let rows = []
  const east = { target: 'east', epoch: 'e' }
  const west = { target: 'west', epoch: 'w' }
  const runtime = useEnvironmentRuntime(
    {
      identity: { deviceId: 'fixture' },
      adapter: { listEnvironments: async () => rows },
      revalidateRecovery: async () => {
        checks++
        return current
      },
    },
    (target) => discarded.push(target),
  )
  const env = (scope, overrides = {}) => ({
    target: scope.target,
    label: scope.target,
    manageable: true,
    configRevision: 1,
    connection: 'online',
    ...overrides,
  })
  const refresh = (next) => {
    rows = next
    return runtime.refresh(new AbortController().signal, () => current)
  }
  return {
    runtime,
    discarded,
    east,
    west,
    refresh,
    env,
    revoke: () => {
      current = false
    },
    checks: () => checks,
  }
}

test('management, connection, account and epoch changes invalidate only the affected target', async () => {
  const { runtime, discarded, east, west, refresh, env } = environments()
  runtime.versions.value = { east: { epoch: 'e', revision: 2 }, west: { epoch: 'w', revision: 3 } }
  const first = await refresh([env(east), env(west)])
  assert.equal(first.missed, false)
  runtime.observeAccount(east, 'one')
  runtime.observeAccount(west, 'two')
  const offline = await refresh([env(east, { connection: 'offline' }), env(west)])
  assert.deepEqual([...offline.allowed], ['west'])
  assert.deepEqual([...offline.manageable], ['east', 'west'])
  assert.deepEqual(discarded, [])
  const online = await refresh([env(east), env(west)])
  runtime.versions.value.east = { epoch: 'changed', revision: 4 }
  assert.equal(online.scopeValid(east), false)
  assert.equal(online.scopeValid(west), true)
  assert.equal(online.authorizedVersions([east, west]).east.epoch, 'changed')
  runtime.observeAccount({ ...east, epoch: 'changed' }, 'one')
  assert.deepEqual(discarded, [])
  runtime.observeAccount({ ...east, epoch: 'changed' }, 'different')
  assert.deepEqual(discarded, ['east'])
  await refresh([env(east, { configRevision: 2 }), env(west)])
  assert.equal(runtime.targetRevision(east), 2)
  const revoked = await refresh([env(west)])
  assert.deepEqual(discarded, ['east', 'east', 'east'])
  assert.deepEqual([...revoked.manageable], ['west'])
  assert.equal(revoked.scopeValid(east), false)
  assert.equal(revoked.scopeValid(west), true)
  runtime.observeAccount(west, 'two')
  assert.equal(discarded.includes('west'), false)
})

test('a late environment list cannot replace authorized state or start recovery after revocation', async () => {
  const { runtime, discarded, east, west, refresh, env, revoke, checks } = environments()
  runtime.versions.value = { east: { epoch: 'e', revision: 2 }, west: { epoch: 'w', revision: 3 } }
  assert.equal((await refresh([env(east)])).missed, true)
  const late = refresh([env(west)])
  await Promise.resolve()
  revoke()
  assert.equal(await late, undefined)
  assert.equal(checks(), 3)
  assert.deepEqual(
    runtime.environments.value.map((e) => e.target),
    ['east'],
  )
  assert.deepEqual(discarded, [])
})

function notices(row = null, archived = false) {
  const calls = []
  const navigation = useWorkspaceNotifications({
    selected: () => row,
    archived: () => archived,
    current: (entry) => entry.epoch === 'live',
    reveal: (entry) => calls.push(['show', entry]),
    refreshDevices: () => calls.push('refresh'),
    filter: (target) => calls.push(['filter', target]),
    open: (entry) => calls.push(['open', entry]),
  })
  return { calls, navigation }
}

const west = { target: 'west', threadId: 'a', loaded: true, epoch: 'live' }
const east = { ...west, target: 'east' }
const all = { search: '', archived: false }

test('opening a notice for the current draft reveals the chat and supersedes a pending target', () => {
  const { calls, navigation } = notices(west)
  navigation.openNotification(east)
  assert.equal(navigation.target, 'east')
  navigation.openNotification(west)
  assert.equal(navigation.target, undefined)
  assert.equal(navigation.consume('east', all, [east]), false)
  assert.deepEqual(calls, ['refresh', ['show', west]])
  for (const row of [notices(west, true), notices({ ...west, epoch: 'stale' })]) {
    row.navigation.openNotification(west)
    assert.deepEqual(row.calls, ['refresh'])
  }
})

test('only a current loaded row in the destination page can consume the latest notice once', () => {
  const { calls, navigation } = notices()
  navigation.openNotification(east)
  navigation.openNotification(west)
  assert.equal(navigation.consume('east', all, [east]), false)
  assert.equal(navigation.consume('west', { ...all, archived: true }, [west]), false)
  assert.equal(navigation.consume('west', { ...all, search: 'a' }, [west]), false)
  navigation.prune(new Set(['west']))
  assert.equal(navigation.target, 'west')
  assert.equal(navigation.consume('west', all, [east, west]), true)
  assert.equal(navigation.consume('west', all, [west]), false)
  assert.deepEqual(calls, ['refresh', 'refresh', ['filter', 'west'], ['open', west]])
})

test('notices for revoked targets are forgotten and never wake unverified history', () => {
  const { navigation, calls } = notices()
  navigation.openNotification(west)
  navigation.prune(new Set(['east']))
  assert.equal(navigation.consume('west', all, [west]), false)
  assert.deepEqual(calls, ['refresh'])
  for (const row of [
    east,
    { ...west, loaded: false },
    { ...west, loaded: null },
    { ...west, epoch: 'old' },
    { ...west, threadId: 'b' },
  ]) {
    const attempt = notices()
    attempt.navigation.openNotification(west)
    assert.equal(attempt.navigation.consume('west', all, [row]), false)
    assert.equal(attempt.navigation.consume('west', all, [west]), false)
    assert.deepEqual(attempt.calls, ['refresh', ['filter', 'west']])
  }
})
